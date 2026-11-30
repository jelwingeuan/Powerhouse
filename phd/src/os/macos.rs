//! Mac: launchd's SIGTERM sets STOP, and caffeinate keeps the system awake while phd runs.
//! The core stays in phd's process group, so launchd kills it if phd dies.

use std::io;
use std::process::Command;
use std::sync::atomic::Ordering;

use crate::STOP;

extern "C" fn on_sigterm(_: libc::c_int) {
    STOP.store(true, Ordering::SeqCst);
}

/// Routes SIGTERM to STOP and starts `caffeinate -s -w <phd pid>`, which exits with phd.
pub fn prepare() -> io::Result<()> {
    let handler = on_sigterm as extern "C" fn(libc::c_int) as libc::sighandler_t;
    unsafe { libc::signal(libc::SIGTERM, handler) };
    Command::new("/usr/bin/caffeinate")
        .args(["-s", "-w", &std::process::id().to_string()])
        .spawn()?;
    Ok(())
}
