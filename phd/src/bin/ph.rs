//! ph, the Powerhouse command line: set the MODE and show status.

use std::fs;
use std::io::ErrorKind;
use std::path::Path;
use std::process::ExitCode;

const USAGE: &str =
    "usage: ph mode <RUN|PAUSE_ALERTS|PAUSE_LLM|FULL_STOP> --reason <text> [--data-dir DIR]
       ph stop [--data-dir DIR]
       ph status [--data-dir DIR]";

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
