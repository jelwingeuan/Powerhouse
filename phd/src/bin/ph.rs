//! ph, the Powerhouse command line: set the MODE, show status, manage secrets and exceptions,
//! and install.

use std::fs;
use std::io::{self, ErrorKind, IsTerminal, Write};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use phd::install::{Install, System, WAIT, default_bundle};

use phd::secrets::{request, valid_name};

const USAGE: &str =
    "usage: ph mode <RUN|FULL_STOP|PAUSE_ALERTS|PAUSE_LLM|PAUSE_ALERTS+PAUSE_LLM> --reason <text>
         [--data-dir DIR]
       ph stop [--data-dir DIR]
       ph status [--data-dir DIR]
       ph secrets set NAME | list | rm NAME [--data-dir DIR]
       ph exception grant NAME | revoke NAME | list [--data-dir DIR]
         (both: sudo on Mac, a terminal opened with Run as administrator on Windows)
       ph install [--bundle DIR]
         (likewise; DIR defaults to the bundle inside the app this ph came in)";

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let data = phd::data_dir(&args);
    let done = match args.first().map(String::as_str) {
        Some("mode") => match (args.get(1), phd::flag(&args, "--reason")) {
            (Some(mode), Some(reason)) => phd::set_mode(&data, mode, reason),
            _ => Err(USAGE.into()),
        },
        Some("stop") => phd::set_mode(&data, "FULL_STOP", "ph stop"),
        Some("status") => status(&data),
        Some("secrets") => secrets(&data, &args[1..]),
        Some("exception") => exception(&data, &args[1..]),
        Some("install") => install(&args),
        _ => Err(USAGE.into()),
    };
    match done {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("ph: {e}");
            ExitCode::FAILURE
        }
    }
}

/// The MODE (a missing file means RUN) and how long ago the core last heartbeat.
fn status(data: &Path) -> Result<(), String> {
    let mode = match fs::read_to_string(data.join("MODE")) {
        Ok(m) => m.trim().to_string(),
        Err(e) if e.kind() == ErrorKind::NotFound => "RUN".into(),
        Err(e) => return Err(format!("cannot read MODE: {e}")),
    };
    println!("mode {mode}");
    match phd::heartbeat(data) {
        Some(t) => println!(
            "core heartbeat {} s ago",
            t.elapsed().map_or(0, |d| d.as_secs())
        ),
        None => println!("core heartbeat none"),
    }
    Ok(())
}

/// Installs the phd and ph beside this ph, with the bundle the app ships unless --bundle
/// names one. Always the default data dir: the service and the setup scripts know only it.
fn install(args: &[String]) -> Result<(), String> {
    let exe = std::env::current_exe().map_err(|e| format!("cannot find this ph: {e}"))?;
    let bins = exe
        .parent()
        .ok_or("cannot find this ph's folder")?
        .to_path_buf();
    let bundle = phd::flag(args, "--bundle")
        .map(PathBuf::from)
        .unwrap_or_else(|| default_bundle(&bins));
    let job = Install {
        data: phd::default_data_dir(),
        bundle,
        bins,
        admin: phd::os::elevated(),
        wait: WAIT,
    };
    let done = phd::install::install(&job, &System)?;
    let _ = writeln!(io::stdout(), "{done}"); // installed: a closed stdout changes nothing
    Ok(())
}

/// set reads the value without echo (or one line of piped stdin) and phd stores it.
fn secrets(data: &Path, args: &[String]) -> Result<(), String> {
    let name = |i: usize| match args.get(i) {
        Some(n) if valid_name(n) => Ok(n.as_bytes()),
        Some(n) => Err(format!(
            "invalid name {n:?}: use A-Z, 0-9 and _, starting with a letter, 2 to 64 long"
        )),
        None => Err(USAGE.to_string()),
    };
    let reply = match args.first().map(String::as_str) {
        Some("set") => {
            let n = name(1)?;
            request(data, &[b"set", n, read_value(args[1].as_str())?.as_bytes()])
        }
        Some("rm") => request(data, &[b"rm", name(1)?]),
        Some("list") => request(data, &[b"list"]),
        _ => Err(USAGE.into()),
    }?;
    if !reply.is_empty() {
        println!("{reply}");
    }
    Ok(())
}

/// grant and revoke name a feed; phd refuses one that needs no exception.
fn exception(data: &Path, args: &[String]) -> Result<(), String> {
    let reply = match (args.first().map(String::as_str), args.get(1)) {
        (Some(op @ ("grant" | "revoke")), Some(n)) => request(data, &[op.as_bytes(), n.as_bytes()]),
        (Some("list"), _) => request(data, &[b"exceptions"]),
        _ => Err(USAGE.into()),
    }?;
    if !reply.is_empty() {
        println!("{reply}");
    }
    Ok(())
}

fn read_value(name: &str) -> Result<String, String> {
    let value = if io::stdin().is_terminal() {
        rpassword::prompt_password(format!("{name} (typing stays hidden): "))
    } else {
        let mut line = String::new();
        io::stdin().read_line(&mut line).map(|_| line)
    }
    .map_err(|e| format!("cannot read the value: {e}"))?;
    match value.trim() {
        "" => Err("empty value, nothing saved".into()),
        v => Ok(v.to_string()),
    }
}
