//! Keeps one core process alive: spawn it with the secrets in env, restart it with backoff
//! or at once after ph secrets set or rm, stop it cleanly.

use std::io;
use std::path::Path;
use std::process::{Child, Command, ExitStatus, Stdio};
use std::sync::atomic::Ordering;
use std::thread::{self, sleep};
use std::time::{Duration, Instant};

use crate::{RESTART, STOP, core_python, log, open_log, os, secrets, version};

const FIRST: Duration = Duration::from_secs(1);
const MAX: Duration = Duration::from_secs(60);
const HEALTHY: Duration = Duration::from_secs(600);
const GRACE: Duration = Duration::from_secs(10);
const TICK: Duration = Duration::from_millis(200);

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
    let out = open_log(data)?;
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
}
