//! ph, the Powerhouse command line: set the MODE, show status and manage secrets.

use std::fs;
use std::io::{self, ErrorKind, IsTerminal};
use std::path::Path;
use std::process::ExitCode;

use phd::secrets::{request, valid_name};

const USAGE: &str =
    "usage: ph mode <RUN|FULL_STOP|PAUSE_ALERTS|PAUSE_LLM|PAUSE_ALERTS+PAUSE_LLM> --reason <text>
         [--data-dir DIR]
       ph stop [--data-dir DIR]
       ph status [--data-dir DIR]
       ph secrets set NAME | list | rm NAME [--data-dir DIR]
         (sudo on Mac, a terminal opened with Run as administrator on Windows)";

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
    let beat = data.join("state").join("core.heartbeat");
    match fs::metadata(beat).and_then(|m| m.modified()) {
        Ok(t) => println!(
            "core heartbeat {} s ago",
            t.elapsed().map_or(0, |d| d.as_secs())
        ),
        Err(_) => println!("core heartbeat none"),
    }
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
