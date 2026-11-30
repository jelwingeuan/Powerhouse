//! phd, the Powerhouse supervisor. `phd run` keeps the core alive in the foreground (the Mac
//! LaunchDaemon runs this); `phd service` is the Windows Service entry.

use std::process::ExitCode;

const USAGE: &str = "usage: phd run [--data-dir DIR]\n       phd service   (Windows Service entry)";

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        Some("run") => phd::supervisor::run(&phd::data_dir(&args)),
        #[cfg(windows)]
        Some("service") => {
            if let Err(e) = phd::os::service() {
                eprintln!("phd service: {e} (the SCM starts this; use phd run in a console)");
                return ExitCode::FAILURE;
            }
        }
        _ => {
            eprintln!("phd {}\n{USAGE}", phd::version());
            return ExitCode::from(2);
        }
    }
    ExitCode::SUCCESS
}
