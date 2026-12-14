//! Shared code for the phd supervisor and the ph CLI: paths, the MODE file, phd.log, secrets,
//! exceptions.

use std::fs::{self, File, OpenOptions};
use std::io::{self, Write};
#[cfg(unix)]
use std::os::unix::fs::OpenOptionsExt;
use std::path::{Path, PathBuf};
use std::sync::atomic::AtomicBool;
use std::time::{SystemTime, UNIX_EPOCH};

pub mod exceptions;
pub mod install;
pub mod secrets;
pub mod supervisor;

#[cfg_attr(windows, path = "os/windows.rs")]
#[cfg_attr(not(windows), path = "os/macos.rs")]
pub mod os;

/// Set by SIGTERM (Mac) or an SCM stop (Windows); the supervisor polls it.
pub static STOP: AtomicBool = AtomicBool::new(false);
/// Set after ph secrets set or rm (or ph exception grant or revoke), so the supervisor restarts the core with the new env.
pub static RESTART: AtomicBool = AtomicBool::new(false);

/// Pauses stack in MODE, joined by "+" in this order: "PAUSE_ALERTS+PAUSE_LLM".
pub const PAUSES: [&str; 2] = ["PAUSE_ALERTS", "PAUSE_LLM"];

pub fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

/// /Library/Application Support/Powerhouse on Mac, %ProgramData%\Powerhouse on Windows.
pub fn default_data_dir() -> PathBuf {
    #[cfg(windows)]
    let base =
        PathBuf::from(std::env::var_os("ProgramData").unwrap_or_else(|| r"C:\ProgramData".into()));
    #[cfg(not(windows))]
    let base = PathBuf::from("/Library/Application Support");
    base.join("Powerhouse")
}

/// The venv interpreter the install scripts build under the data dir.
pub fn core_python(data: &Path) -> PathBuf {
    if cfg!(windows) {
        data.join(r"venv\Scripts\python.exe")
    } else {
        data.join("venv/bin/python")
    }
}

/// When the core last wrote <data>/state/core.heartbeat: what ph status shows and ph install
/// waits for.
pub fn heartbeat(data: &Path) -> Option<SystemTime> {
    fs::metadata(data.join("state").join("core.heartbeat"))
        .and_then(|m| m.modified())
        .ok()
}

/// The value after `name` in `args`, e.g. `--data-dir DIR`.
pub fn flag<'a>(args: &'a [String], name: &str) -> Option<&'a str> {
    let i = args.iter().position(|a| a == name)?;
    args.get(i + 1).map(String::as_str)
}

pub fn data_dir(args: &[String]) -> PathBuf {
    flag(args, "--data-dir")
        .map(PathBuf::from)
        .unwrap_or_else(default_data_dir)
}

/// The canonical MODE text for RUN, FULL_STOP or a "+"-joined set of pauses, in any case.
pub fn parse_mode(text: &str) -> Option<String> {
    let text = text.to_ascii_uppercase();
    if text == "RUN" || text == "FULL_STOP" {
        return Some(text);
    }
    let words: Vec<&str> = text.split('+').collect();
    if !words.iter().all(|w| PAUSES.contains(w)) {
        return None;
    }
    let pauses: Vec<&str> = PAUSES.into_iter().filter(|p| words.contains(p)).collect();
    Some(pauses.join("+"))
}

/// Writes <data>/MODE in place and logs the change with its reason. In place, because on Mac
/// admins may write MODE (group admin, 0664) but not the root-owned data dir.
pub fn set_mode(data: &Path, mode: &str, reason: &str) -> Result<(), String> {
    let mode = parse_mode(mode).ok_or_else(|| {
        format!("unknown mode {mode:?}: use RUN, FULL_STOP or pauses joined by + (PAUSE_ALERTS, PAUSE_LLM)")
    })?;
    if reason.trim().is_empty() {
        return Err("a reason is required".into());
    }
    fs::write(data.join("MODE"), &mode)
        .map_err(|e| format!("cannot write {}: {e}", data.join("MODE").display()))?;
    log(data, &format!("mode {mode} set by ph, reason {reason:?}"))
        .map_err(|e| format!("MODE written but phd.log failed: {e}"))
}

/// <data>/logs/<file>, opened to append. Never through a symlink: on Mac root opens it in
/// a folder the core can write to.
pub fn open_log(data: &Path, file: &str) -> io::Result<File> {
    let mut opts = OpenOptions::new();
    opts.create(true).append(true);
    #[cfg(unix)]
    opts.custom_flags(libc::O_NOFOLLOW);
    opts.open(data.join("logs").join(file))
}

/// Appends one UTC-stamped line to <data>/logs/phd.log.
pub fn log(data: &Path, msg: &str) -> io::Result<()> {
    fs::create_dir_all(data.join("logs"))?;
    open_log(data, "phd.log")?.write_all(stamped(msg).as_bytes())
}

/// `msg` as one log line, after the UTC time now.
pub fn stamped(msg: &str) -> String {
    format!("{} {msg}\n", utc_now())
}

/// The UTC time now, as 2025-11-30T00:00:00Z.
pub fn utc_now() -> String {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |d| d.as_secs());
    utc_stamp(secs)
}

/// Unix seconds as 2025-11-30T00:00:00Z (days-to-civil from Howard Hinnant).
fn utc_stamp(secs: u64) -> String {
    let (days, rem) = ((secs / 86_400) as i64, secs % 86_400);
    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let y = yoe + era * 400 + i64::from(m <= 2);
    let (h, mi, s) = (rem / 3600, rem % 3600 / 60, rem % 60);
    format!("{y:04}-{m:02}-{d:02}T{h:02}:{mi:02}:{s:02}Z")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn version_matches_manifest() {
        assert_eq!(version(), "1.2.0");
    }

    #[test]
    fn default_data_dir_per_os() {
        #[cfg(windows)]
        assert_eq!(default_data_dir(), Path::new(r"C:\ProgramData\Powerhouse"));
        #[cfg(not(windows))]
        assert_eq!(
            default_data_dir(),
            Path::new("/Library/Application Support/Powerhouse")
        );
    }

    #[test]
    fn core_python_is_the_venv_interpreter() {
        let data = default_data_dir();
        #[cfg(windows)]
        assert_eq!(
            core_python(&data),
            data.join("venv").join("Scripts").join("python.exe")
        );
        #[cfg(not(windows))]
        assert_eq!(
            core_python(&data),
            data.join("venv").join("bin").join("python")
        );
        let args: Vec<String> = ["status", "--data-dir", "elsewhere"]
            .map(String::from)
            .into();
        assert_eq!(data_dir(&args), Path::new("elsewhere"));
    }

    #[test]
    fn mode_is_validated_and_written() {
        let data = std::env::temp_dir().join(format!("phd-mode-test-{}", std::process::id()));
        fs::create_dir_all(&data).unwrap();
        let mode = || fs::read_to_string(data.join("MODE")).unwrap();

        set_mode(&data, "full_stop", "going away").unwrap();
        assert_eq!(mode(), "FULL_STOP");
        for junk in [
            "SLEEP",
            "",
            "PAUSE_ALERTS+",
            "RUN+PAUSE_LLM",
            "FULL_STOP+PAUSE_LLM",
        ] {
            assert!(set_mode(&data, junk, "typo").is_err(), "{junk:?}");
        }
        assert!(set_mode(&data, "RUN", " ").is_err());
        assert_eq!(mode(), "FULL_STOP");
        set_mode(&data, "pause_llm+PAUSE_ALERTS", "pauses stack").unwrap();
        assert_eq!(mode(), "PAUSE_ALERTS+PAUSE_LLM");
        set_mode(&data, "RUN", "back").unwrap();
        assert_eq!(mode(), "RUN");

        let log = fs::read_to_string(data.join("logs").join("phd.log")).unwrap();
        assert_eq!(log.lines().count(), 3);
        assert!(log.contains("mode FULL_STOP set by ph, reason \"going away\""));
        fs::remove_dir_all(&data).unwrap();
    }

    #[cfg(unix)]
    #[test]
    fn phd_log_is_never_opened_through_a_symlink() {
        let data = std::env::temp_dir().join(format!("phd-log-link-test-{}", std::process::id()));
        fs::create_dir_all(data.join("logs")).unwrap();
        let target = data.join("elsewhere");
        fs::write(&target, "").unwrap();
        std::os::unix::fs::symlink(&target, data.join("logs").join("phd.log")).unwrap();
        assert!(log(&data, "swapped").is_err());
        assert_eq!(fs::read_to_string(&target).unwrap(), "");
        fs::remove_dir_all(&data).unwrap();
    }

    #[test]
    fn utc_stamp_formats_civil_time() {
        assert_eq!(utc_stamp(0), "1970-01-01T00:00:00Z");
        assert_eq!(utc_stamp(951_782_400), "2000-02-29T00:00:00Z");
        assert_eq!(utc_stamp(1_764_460_800), "2025-11-30T00:00:00Z");
        assert_eq!(utc_stamp(4_102_444_799), "2099-12-31T23:59:59Z");
    }
}
