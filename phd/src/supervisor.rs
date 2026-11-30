//! Keeps one core process alive: spawn it, restart it with backoff, stop it cleanly.

use std::fs::OpenOptions;
use std::io;
use std::path::Path;
use std::process::{Child, Command, ExitStatus, Stdio};
use std::sync::atomic::Ordering;
use std::thread::sleep;
use std::time::{Duration, Instant};

use crate::{STOP, core_python, log, os, version};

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
    let mut backoff = Backoff(FIRST);
    while !stopping() {
        let started = Instant::now();
        match spawn(data) {
            Ok(mut child) => {
                say(format!("core started, pid {}", child.id()));
                match wait(&mut child) {
                    Some(status) => say(format!(
                        "core exited ({status}) after {} s",
                        started.elapsed().as_secs()
                    )),
                    None => {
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

/// The core per the shared contract; its output goes to phd.log, its stdin is the stop signal.
fn spawn(data: &Path) -> io::Result<Child> {
    let out = OpenOptions::new()
        .create(true)
        .append(true)
        .open(data.join("logs").join("phd.log"))?;
    Command::new(core_python(data))
        .args(["-m", "powerhouse", "run"])
        .env("PH_DATA_DIR", data)
        .env("PYTHONUTF8", "1")
        .stdin(Stdio::piped())
        .stdout(out.try_clone()?)
        .stderr(out)
        .spawn()
}

/// Some(status) when the core exits, None as soon as STOP is set.
fn wait(child: &mut Child) -> Option<ExitStatus> {
    loop {
        if let Ok(Some(status)) = child.try_wait() {
            return Some(status);
        }
        if stopping() {
            return None;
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
