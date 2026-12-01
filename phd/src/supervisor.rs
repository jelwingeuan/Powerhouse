//! Keeps one core process alive: spawn it with the secrets in env, restart it with backoff
//! or at once after ph secrets set or rm, stop it cleanly. A crash loop raises ENGINE DOWN.

use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, ExitStatus, Stdio};
use std::sync::atomic::Ordering;
use std::thread::{self, sleep};
use std::time::{Duration, Instant};

use crate::{RESTART, STOP, core_python, log, open_log, os, secrets, stamped, version};

const FIRST: Duration = Duration::from_secs(1);
const MAX: Duration = Duration::from_secs(60);
const HEALTHY: Duration = Duration::from_secs(600);
const GRACE: Duration = Duration::from_secs(10);
const TICK: Duration = Duration::from_millis(200);
const LOOP_WINDOW: Duration = Duration::from_secs(600);
const LOOP_EXITS: usize = 5;
const ALERT_GAP: Duration = Duration::from_secs(3600);
const ENGINE_DOWN: &str = "ENGINE DOWN: core restarted 5 times in 10 min";
const PUSHOVER: &str = "https://api.pushover.net/1/messages.json";

/// Restart delays: 1 s doubling to 60 s, back to 1 s after a run of 10 min or more.
struct Backoff(Duration);

impl Backoff {
    fn next(&mut self, ran: Duration) -> Duration {
        if ran >= HEALTHY {
            self.0 = FIRST;
        }
        let delay = self.0;
        self.0 = (delay * 2).min(MAX);
        delay
    }
}

/// Core exits within the last 10 min. The fifth is a crash loop: ENGINE DOWN, once an hour.
#[derive(Default)]
struct CrashLoop {
    exits: Vec<Instant>,
    alerted: Option<Instant>,
}

impl CrashLoop {
    fn exited(&mut self, now: Instant) -> bool {
        self.exits.retain(|t| now.duration_since(*t) < LOOP_WINDOW);
        self.exits.push(now);
        let due = self.exits.len() >= LOOP_EXITS
            && self
                .alerted
                .is_none_or(|t| now.duration_since(t) >= ALERT_GAP);
        if due {
            self.alerted = Some(now);
        }
        due
    }
}

/// Runs the core until STOP is set (SIGTERM on Mac, an SCM stop on Windows).
pub fn run(data: &Path) {
    let say = |msg: String| {
        let _ = log(data, &msg);
    };
    say(format!(
        "phd {} started, data dir {}",
        version(),
        data.display()
    ));
    if let Err(e) = os::prepare() {
        say(format!("keep-awake or child setup failed: {e}"));
    }
    let socket_data = data.to_path_buf();
    thread::spawn(move || secrets::serve(socket_data));
    let mut backoff = Backoff(FIRST);
    let mut crashes = CrashLoop::default();
    while !stopping() {
        let started = Instant::now();
        // Cleared before the read, so a secret saved from now on restarts this core.
        RESTART.store(false, Ordering::SeqCst);
        let env = secrets::load_all(data);
        let names = env
            .iter()
            .map(|(n, _)| n.as_str())
            .collect::<Vec<_>>()
            .join(",");
        match spawn(data, &env, &names) {
            Ok(mut child) => {
                say(format!(
                    "core started, pid {}, secrets [{names}]",
                    child.id()
                ));
                match wait(&mut child) {
                    Exit::Exited(status) => say(format!(
                        "core exited ({status}) after {} s",
                        started.elapsed().as_secs()
                    )),
                    Exit::Restart => {
                        say(stop(&mut child));
                        continue;
                    }
                    Exit::Stop => {
                        say(stop(&mut child));
                        break;
                    }
                }
            }
            Err(e) => say(format!("cannot start core: {e}")),
        }
        if crashes.exited(Instant::now()) {
            // Its own thread, so a slow network never holds up the restart or a stop.
            let data = data.to_path_buf();
            thread::spawn(move || {
                let _ = log(&data, &engine_down(&data, &env));
            });
        }
        let delay = backoff.next(started.elapsed());
        say(format!("restarting core in {} s", delay.as_secs()));
        pause(delay);
    }
    say("phd stopped".into());
}

fn stopping() -> bool {
    STOP.load(Ordering::SeqCst)
}

/// The core per the shared contract: the secrets and PH_SECRET_NAMES (names only, for its
/// redactor) in env, its output to phd.log, its stdin the stop signal, and on Mac the
/// _powerhouse user. The fixed vars come last, so a secret can't override them.
fn spawn(data: &Path, env: &[(String, String)], names: &str) -> io::Result<Child> {
    let out = open_log(data, "phd.log")?;
    for d in ["work", "brain"] {
        std::fs::create_dir_all(data.join(d))?; // ph install creates and chowns these; dev runs don't
    }
    let mut core = Command::new(core_python(data));
    core.args(["-m", "powerhouse", "run"])
        .envs(env.iter().map(|(n, v)| (n, v)))
        .env("PH_SECRET_NAMES", names)
        .env("PH_DATA_DIR", data)
        .env("PYTHONUTF8", "1")
        // Service accounts can't write launchd's "/" or System32, nor root's home.
        .env("HOME", data.join("brain"))
        .env("USERPROFILE", data.join("brain"))
        .current_dir(data.join("work"))
        .stdin(Stdio::piped())
        .stdout(out.try_clone()?)
        .stderr(out);
    os::as_service_user(&mut core)?;
    core.spawn()
}

enum Exit {
    Exited(ExitStatus),
    Restart,
    Stop,
}

/// Polls until the core exits, STOP is set or a secret changed.
fn wait(child: &mut Child) -> Exit {
    loop {
        if let Ok(Some(status)) = child.try_wait() {
            return Exit::Exited(status);
        }
        if stopping() {
            return Exit::Stop;
        }
        if RESTART.load(Ordering::SeqCst) {
            return Exit::Restart;
        }
        sleep(TICK);
    }
}

/// Closes the core's stdin, waits up to 10 s for it to exit, then kills it.
fn stop(child: &mut Child) -> String {
    drop(child.stdin.take());
    let deadline = Instant::now() + GRACE;
    while Instant::now() < deadline {
        if let Ok(Some(status)) = child.try_wait() {
            return format!("core stopped ({status})");
        }
        sleep(TICK);
    }
    let _ = child.kill();
    let _ = child.wait();
    "core did not stop within 10 s, killed it".into()
}

/// ENGINE DOWN as a Pushover emergency when both Pushover secrets are stored, else as a
/// DRY-RUN line in logs/alerts.log. Returns the line for phd.log.
fn engine_down(data: &Path, env: &[(String, String)]) -> String {
    let get = |name: &str| env.iter().find(|(n, _)| n == name).map(|(_, v)| v.as_str());
    match (get("PUSHOVER_APP_TOKEN"), get("PUSHOVER_USER_KEY")) {
        (Some(app), Some(user)) => match pushover(app, user, ENGINE_DOWN) {
            Ok(()) => format!("{ENGINE_DOWN}, pushed to Pushover"),
            Err(e) => format!("{ENGINE_DOWN}, Pushover failed: {e}"),
        },
        _ => match dry_run(data, ENGINE_DOWN) {
            Ok(()) => format!("{ENGINE_DOWN}, no Pushover secrets: DRY-RUN in alerts.log"),
            Err(e) => format!("{ENGINE_DOWN}, alerts.log failed: {e}"),
        },
    }
}

/// Appends "DRY-RUN pushover: <text>" to logs/alerts.log, which the core writes too. On Mac
/// phd is root and the core is not, so a hard link the core planted there is refused.
fn dry_run(data: &Path, text: &str) -> io::Result<()> {
    let mut f = open_log(data, "alerts.log")?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::{MetadataExt, PermissionsExt};
        if f.metadata()?.nlink() != 1 {
            return Err(io::Error::other("alerts.log has a second hard link"));
        }
        // New files take the group of logs/ (the core's), so the core can append too.
        f.set_permissions(std::fs::Permissions::from_mode(0o664))?;
    }
    f.write_all(stamped(&format!("DRY-RUN pushover: {text}")).as_bytes())
}

/// One Pushover emergency (priority 2, repeats every 120 s for an hour) through the OS's
/// curl, so phd needs no TLS stack. The keys go on curl's stdin, never its command line.
fn pushover(app: &str, user: &str, text: &str) -> Result<(), String> {
    let curl = if cfg!(windows) {
        let root = std::env::var_os("SystemRoot").unwrap_or_else(|| r"C:\Windows".into());
        PathBuf::from(root).join(r"System32\curl.exe")
    } else {
        PathBuf::from("/usr/bin/curl")
    };
    let form = [
        ("token", app),
        ("user", user),
        ("message", text),
        ("priority", "2"),
        ("retry", "120"),
        ("expire", "3600"),
    ];
    let body = form.map(|(k, v)| format!("{k}={}", encode(v))).join("&");
    let mut child = Command::new(curl)
        .args(["--silent", "--show-error", "--fail", "--max-time", "30"])
        .args(["--data-binary", "@-", PUSHOVER])
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("cannot run curl: {e}"))?;
    if let Some(mut stdin) = child.stdin.take() {
        stdin
            .write_all(body.as_bytes())
            .map_err(|e| e.to_string())?;
    } // dropped here: curl sees the end of the body
    let out = child.wait_with_output().map_err(|e| e.to_string())?;
    if out.status.success() {
        Ok(())
    } else {
        Err(String::from_utf8_lossy(&out.stderr).trim().to_string())
    }
}

/// Form encoding: unreserved bytes as they are, every other byte as %XX.
fn encode(s: &str) -> String {
    s.bytes()
        .map(|b| match b {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'.' | b'_' | b'~' => {
                (b as char).to_string()
            }
            _ => format!("%{b:02X}"),
        })
        .collect()
}

fn pause(delay: Duration) {
    let end = Instant::now() + delay;
    while !stopping() && Instant::now() < end {
        sleep(TICK);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn backoff_doubles_to_a_minute_and_resets_after_a_healthy_run() {
        let mut b = Backoff(FIRST);
        let crash = Duration::from_secs(3);
        let delays: Vec<u64> = (0..9).map(|_| b.next(crash).as_secs()).collect();
        assert_eq!(delays, [1, 2, 4, 8, 16, 32, 60, 60, 60]);
        assert_eq!(b.next(HEALTHY).as_secs(), 1);
        assert_eq!(b.next(crash).as_secs(), 2);
    }

    #[test]
    fn five_exits_in_ten_minutes_alert_once_an_hour() {
        let t0 = Instant::now();
        let at = |s: u64| t0 + Duration::from_secs(s);
        let mut c = CrashLoop::default();
        // Spread out, exits never loop: 4 in any 10 min.
        assert!((0..8).all(|i| !c.exited(at(i * 151))));
        let mut c = CrashLoop::default();
        let fired: Vec<bool> = [0, 1, 3, 7, 15, 31, 60].map(|s| c.exited(at(s))).into();
        assert_eq!(fired, [false, false, false, false, true, false, false]);
        // Still looping an hour on: silent until an hour after the first alert.
        assert!((3600..3605).all(|s| !c.exited(at(s))));
        assert!(c.exited(at(3615)));
    }

    #[test]
    fn engine_down_without_pushover_keys_is_a_dry_run_line() {
        let data = std::env::temp_dir().join(format!("phd-down-test-{}", std::process::id()));
        std::fs::create_dir_all(data.join("logs")).unwrap();
        let only_app = [("PUSHOVER_APP_TOKEN".to_string(), "x".to_string())];
        let said = engine_down(&data, &only_app);
        assert!(
            said.ends_with("no Pushover secrets: DRY-RUN in alerts.log"),
            "{said}"
        );
        let alerts = std::fs::read_to_string(data.join("logs").join("alerts.log")).unwrap();
        assert!(
            alerts.ends_with(&format!(" DRY-RUN pushover: {ENGINE_DOWN}\n")),
            "{alerts}"
        );
        #[cfg(unix)]
        {
            let elsewhere = data.join("elsewhere");
            std::fs::hard_link(data.join("logs").join("alerts.log"), &elsewhere).unwrap();
            assert!(dry_run(&data, ENGINE_DOWN).is_err());
        }
        assert_eq!(encode("a b:c/é"), "a%20b%3Ac%2F%C3%A9");
        std::fs::remove_dir_all(&data).unwrap();
    }
}
