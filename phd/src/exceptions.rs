//! ph exception grant, revoke and list. <data>/exceptions.yaml holds one line per granted
//! feed, `moomoo: {granted: "2026-12-14T09:30:00Z"}`. Only phd writes it (as root, mode 644);
//! the core reads it and runs a feed that needs an exception only while it is granted.

use std::fs;
use std::io::ErrorKind;
#[cfg(unix)]
use std::os::unix::fs::PermissionsExt;
use std::path::Path;

/// The feeds that need an exception: the feeds.yaml entries with `exception: true`.
pub const NEEDS_EXCEPTION: [&str; 1] = ["moomoo"];

const FILE: &str = "exceptions.yaml";

fn known(name: &str) -> Result<(), String> {
    if NEEDS_EXCEPTION.contains(&name) {
        Ok(())
    } else {
        Err(format!(
            "no feed {name:?} needs an exception (known: {})",
            NEEDS_EXCEPTION.join(", ")
        ))
    }
}

fn key(line: &str) -> &str {
    line.split_once(':').map_or("", |(k, _)| k.trim())
}

/// The file's text; a missing file grants nothing.
fn read(data: &Path) -> Result<String, String> {
    match fs::read_to_string(data.join(FILE)) {
        Err(e) if e.kind() == ErrorKind::NotFound => Ok(String::new()),
        r => r.map_err(|e| format!("cannot read {FILE}: {e}")),
    }
}

/// Temp file then rename, so the core never reads half a file.
fn write(data: &Path, lines: &[&str]) -> Result<(), String> {
    let tmp = data.join(format!("{FILE}.tmp"));
    let text: String = lines.iter().map(|l| format!("{l}\n")).collect();
    fs::write(&tmp, text)
        .and_then(|()| {
            #[cfg(unix)]
            fs::set_permissions(&tmp, fs::Permissions::from_mode(0o644))?;
            fs::rename(&tmp, data.join(FILE))
        })
        .map_err(|e| format!("cannot write {FILE}: {e}"))
}

/// Every granted name with its date.
pub fn list(data: &Path) -> Result<Vec<(String, String)>, String> {
    Ok(read(data)?
        .lines()
        .filter_map(|l| {
            let (name, rest) = l.split_once(':')?;
            Some((name.trim().to_string(), rest.split('"').nth(1)?.to_string()))
        })
        .collect())
}

/// Grants `name` as of `now`, keeping the other entries.
pub fn grant(data: &Path, name: &str, now: &str) -> Result<(), String> {
    known(name)?;
    let text = read(data)?;
    let entry = format!("{name}: {{granted: \"{now}\"}}");
    let mut lines: Vec<&str> = text.lines().filter(|l| key(l) != name).collect();
    lines.push(&entry);
    write(data, &lines)
}

/// Removes `name`'s entry; false when it was not granted.
pub fn revoke(data: &Path, name: &str) -> Result<bool, String> {
    known(name)?;
    let text = read(data)?;
    let lines: Vec<&str> = text.lines().filter(|l| key(l) != name).collect();
    if lines.len() == text.lines().count() {
        return Ok(false);
    }
    write(data, &lines).map(|()| true)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn dir(tag: &str) -> std::path::PathBuf {
        let d = std::env::temp_dir().join(format!("phd-exc-{tag}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        fs::create_dir_all(&d).unwrap();
        d
    }

    #[test]
    fn grant_writes_the_file_and_keeps_other_names() {
        let data = dir("grant");
        fs::write(
            data.join(FILE),
            "other: {granted: \"2026-01-01T00:00:00Z\"}\n",
        )
        .unwrap();
        grant(&data, "moomoo", "2026-12-14T09:30:00Z").unwrap();
        grant(&data, "moomoo", "2026-12-15T09:30:00Z").unwrap();
        assert_eq!(
            fs::read_to_string(data.join(FILE)).unwrap(),
            "other: {granted: \"2026-01-01T00:00:00Z\"}\nmoomoo: {granted: \"2026-12-15T09:30:00Z\"}\n"
        );
        assert_eq!(
            list(&data).unwrap(),
            [
                ("other".to_string(), "2026-01-01T00:00:00Z".to_string()),
                ("moomoo".to_string(), "2026-12-15T09:30:00Z".to_string()),
            ]
        );
        #[cfg(unix)]
        assert_eq!(
            fs::metadata(data.join(FILE)).unwrap().permissions().mode() & 0o777,
            0o644
        );
        assert!(!data.join(format!("{FILE}.tmp")).exists());
        fs::remove_dir_all(&data).unwrap();
    }

    #[test]
    fn revoke_removes_the_entry() {
        let data = dir("revoke");
        assert!(!revoke(&data, "moomoo").unwrap());
        assert!(list(&data).unwrap().is_empty());
        fs::write(
            data.join(FILE),
            "other: {granted: \"2026-01-01T00:00:00Z\"}\n",
        )
        .unwrap();
        grant(&data, "moomoo", "2026-12-14T09:30:00Z").unwrap();
        assert!(revoke(&data, "moomoo").unwrap());
        assert_eq!(
            fs::read_to_string(data.join(FILE)).unwrap(),
            "other: {granted: \"2026-01-01T00:00:00Z\"}\n"
        );
        assert!(!revoke(&data, "moomoo").unwrap());
        fs::remove_dir_all(&data).unwrap();
    }

    #[test]
    fn unknown_names_are_refused() {
        let data = dir("unknown");
        for bad in ["finnhub", "MOOMOO", "", "moomoo: {granted: \"x\"}\nother"] {
            assert!(
                grant(&data, bad, "2026-12-14T09:30:00Z").is_err(),
                "{bad:?}"
            );
            assert!(revoke(&data, bad).is_err(), "{bad:?}");
        }
        assert!(!data.join(FILE).exists());
        fs::remove_dir_all(&data).unwrap();
    }
}
