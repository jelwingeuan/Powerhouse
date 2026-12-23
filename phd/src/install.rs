//! `ph install`: puts the phd and ph shipped with the app into <data>/bin, updates the core's
//! venv when the shipped core changed, re-copies the skills, restarts the service and waits
//! for the core's heartbeat. The new venv is made ready, downloads included, before the stop.
//! A failure after the stop puts the previous binaries and venv back and restarts them. With
//! no service yet, it runs the bundled first-time setup instead.

use std::fs;
use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::thread::sleep;
use std::time::{Duration, Instant, SystemTime};

use crate::heartbeat;

/// Progress on stdout. A closed stdout (ph install | head) must not stop an install midway,
/// as println! would by panicking.
macro_rules! say {
    ($($arg:tt)*) => {{
        use std::io::Write;
        let _ = writeln!(std::io::stdout(), $($arg)*);
    }};
}

/// How long ph install waits for the restarted core's first heartbeat.
pub const WAIT: Duration = Duration::from_secs(60);

const NEEDS_ROOT: &str = if cfg!(windows) {
    "ph install needs administrator rights: run elevated (open the terminal as administrator)"
} else {
    "ph install needs root: run with sudo"
};
const LABEL: &str = "system/com.powerhouse.phd";
const PLIST: &str = "/Library/LaunchDaemons/com.powerhouse.phd.plist";
const SERVICE: &str = "Powerhouse";
/// The owner's files in <data>, with the header each gets when missing. The core only reads
/// them; the person who installed Powerhouse edits them without sudo or an elevated editor.
const OWNER_FILES: [(&str, &str); 3] = [
    (
        "plans.yaml",
        "# Your plans. The app changes this file only when you save a plan there. A YAML list, one plan a line:\n\
         # - {id: P-1, symbol: TICKER, entry: [LOW, HIGH], stop: STOP}\n\
         # Optional: side, target, invalidation, expiry_day, thesis, setup, skill.\n",
    ),
    (
        "watchlist.yaml",
        "# Your watchlist. Powerhouse reads this file and never writes it. A YAML list of tickers:\n\
         # - TICKER\n",
    ),
    (
        "rules.yaml",
        "# Your rules. The app changes this file only when you save Settings. One name and value a line:\n\
         # account_size: DOLLARS\n\
         # risk_pct: PERCENT\n",
    ),
];

/// What ph install does outside its folders: the OS service and the programs it runs.
/// Tests fake it.
pub trait Host {
    /// Whether the service is set up. When not, this is a first install.
    fn installed(&self) -> bool;
    /// Returns once the service and its core have stopped.
    fn stop(&self) -> Result<(), String>;
    fn start(&self) -> Result<(), String>;
    /// Runs uv or a bundled script to the end.
    fn run(&self, cmd: &mut Command) -> Result<(), String>;
}

pub struct Install {
    pub data: PathBuf,
    /// Laid out like the repo: core/ (src, pyproject.toml, uv.lock, .python-version),
    /// ci/ (the setup and skills scripts, the plist) and the uv binary.
    pub bundle: PathBuf,
    /// The folder with the new phd and ph.
    pub bins: PathBuf,
    /// Root on Mac, an elevated token on Windows.
    pub admin: bool,
    pub wait: Duration,
}

/// Where the app ships the bundle: Contents/Resources/bundle beside Contents/MacOS on Mac,
/// bundle\ beside ph.exe on Windows.
pub fn default_bundle(bins: &Path) -> PathBuf {
    if cfg!(target_os = "macos") {
        bins.parent()
            .unwrap_or(bins)
            .join("Resources")
            .join("bundle")
    } else {
        bins.join("bundle")
    }
}

/// Upgrades the installed service, or sets it up when there is none. Ok holds the last line
/// to print, Err the plain reason.
pub fn install(i: &Install, host: &dyn Host) -> Result<String, String> {
    if !i.admin {
        return Err(NEEDS_ROOT.into());
    }
    let installed = fs::canonicalize(i.data.join("bin")).ok();
    if installed.is_some() && fs::canonicalize(&i.bins).ok() == installed {
        return Err("this is the installed ph: run the ph inside the app".into());
    }
    let script = |name: &str| script_path(&i.bundle, name);
    let parts = [
        i.bins.join(exe("phd")),
        i.bins.join(exe("ph")),
        i.bundle.join(exe("uv")),
        i.bundle.join("core").join("uv.lock"),
        i.bundle.join("core").join("pyproject.toml"),
        script("install"),
        script("skills"),
    ];
    if let Some(part) = parts.iter().find(|p| !p.is_file()) {
        return Err(format!(
            "no Powerhouse bundle here: {} is missing (pass --bundle DIR)",
            part.display()
        ));
    }
    let hash = core_hash(&i.bundle.join("core"))
        .map_err(|e| format!("cannot read the bundled core: {e}"))?;
    if host.installed() {
        upgrade(i, host, &hash)
    } else {
        first_install(i, host, &hash)
    }
}

fn first_install(i: &Install, host: &dyn Host, hash: &str) -> Result<String, String> {
    say!("no Powerhouse service yet: running the first-time setup");
    let before = heartbeat(&i.data);
    let mut setup = script(&i.bundle, "install");
    setup
        .env("PH_BIN_DIR", &i.bins)
        .env("PH_UV", i.bundle.join(exe("uv")));
    host.run(&mut setup)
        .map_err(|e| format!("the first-time setup failed: {e}"))?;
    record(&i.data, hash);
    owner_files(&i.data);
    say!(
        "waiting up to {} s for the core heartbeat",
        i.wait.as_secs()
    );
    let took = wait_for_beat(&i.data, before, i.wait).map_err(|e| {
        format!(
            "{e}: the service is set up but the core is not running, see {}",
            i.data.join("logs").display()
        )
    })?;
    Ok(format!(
        "Powerhouse installed, core heartbeat after {} s",
        took.as_secs()
    ))
}

/// What the upgrade has moved into <data>/rollback so far, so a rollback puts back just that.
#[derive(Default)]
struct Moved {
    bin: bool,
    venv: bool,
}

fn upgrade(i: &Install, host: &dyn Host, hash: &str) -> Result<String, String> {
    let old = i.data.join("rollback");
    if old.exists() {
        return Err(format!(
            "{} is left from a ph install that did not finish and holds the previous phd, ph \
             and venv; the service may be stopped. Move them back into {} or delete it, then \
             run ph install again",
            old.display(),
            i.data.display()
        ));
    }
    let sync = fs::read_to_string(i.data.join("core.hash")).ok().as_deref() != Some(hash);
    let next = i.data.join(NEXT);
    if sync {
        say!("the bundled core changed: preparing its venv while the service keeps running");
        if let Err(e) = prepare(i, host, &next) {
            let _ = fs::remove_dir_all(&next);
            return Err(format!(
                "{e}. Nothing changed: the service is still running"
            ));
        }
    } else {
        say!("the bundled core is unchanged: venv kept");
    }
    say!("stopping the service");
    if let Err(e) = host.stop() {
        let _ = fs::remove_dir_all(&next);
        // a stop that timed out may still finish (Windows): start it again, files untouched
        let again = host.start().err().map_or(String::new(), |s| {
            format!("; restarting it failed too: {s}")
        });
        return Err(format!(
            "cannot stop the service, nothing changed: {e}{again}"
        ));
    }
    let mut moved = Moved::default();
    match swap(i, host, &old, sync, &mut moved) {
        Ok(took) => {
            if sync {
                record(&i.data, hash);
            }
            owner_files(&i.data);
            if let Err(e) = settle("remove the rollback folder", || fs::remove_dir_all(&old)) {
                say!(
                    "warning: {e}; delete {} before the next ph install",
                    old.display()
                );
            }
            Ok(format!(
                "Powerhouse upgraded, core heartbeat after {} s",
                took.as_secs()
            ))
        }
        Err(e) => Err(roll_back(i, host, &old, &moved, e)),
    }
}

/// The next venv, built beside the running one.
const NEXT: &str = "venv.next";

/// Builds the next venv from a copy of the running one, so uv downloads only the packages
/// that changed: between most versions, none.
fn prepare(i: &Install, host: &dyn Host, next: &Path) -> Result<(), String> {
    if next.exists() {
        settle("remove an unfinished venv", || fs::remove_dir_all(next))?;
    }
    let venv = i.data.join("venv");
    if venv.exists() {
        copy_tree(&venv, next).map_err(|e| format!("cannot copy the venv: {e}"))?;
    }
    host.run(&mut uv_sync(i, next))
}

/// Copies a folder, links kept as links. On Mac fs::copy clones, so it costs no space.
fn copy_tree(from: &Path, to: &Path) -> io::Result<()> {
    fs::create_dir_all(to)?;
    fs::set_permissions(to, fs::metadata(from)?.permissions())?;
    for entry in fs::read_dir(from)? {
        let entry = entry?;
        let (path, to, kind) = (entry.path(), to.join(entry.file_name()), entry.file_type()?);
        if kind.is_dir() {
            copy_tree(&path, &to)?;
        } else if kind.is_symlink() {
            #[cfg(unix)]
            std::os::unix::fs::symlink(fs::read_link(&path)?, &to)?;
            #[cfg(windows)]
            fs::copy(&path, &to).map(drop)?; // a venv there has no links; follow a stray one
        } else {
            fs::copy(&path, &to)?;
        }
    }
    Ok(())
}

/// Moves bin (and, for a sync, the venv) aside, puts the new ones in, restarts the service
/// and waits for the new core's first heartbeat.
fn swap(
    i: &Install,
    host: &dyn Host,
    old: &Path,
    sync: bool,
    moved: &mut Moved,
) -> Result<Duration, String> {
    let (bin, venv) = (i.data.join("bin"), i.data.join("venv"));
    fs::create_dir_all(old).map_err(|e| format!("cannot create {}: {e}", old.display()))?;
    if bin.exists() {
        settle("move bin aside", || fs::rename(&bin, old.join("bin")))?;
        moved.bin = true;
    }
    if sync && venv.exists() {
        settle("move the venv aside", || {
            fs::rename(&venv, old.join("venv"))
        })?;
        moved.venv = true;
    }
    fs::create_dir_all(&bin).map_err(|e| format!("cannot create {}: {e}", bin.display()))?;
    for name in ["phd", "ph"] {
        copy_bin(&i.bins.join(exe(name)), &bin.join(exe(name)))?;
    }
    if sync {
        settle("put the new venv in", || {
            fs::rename(i.data.join(NEXT), &venv)
        })?;
    }
    host.run(&mut script(&i.bundle, "skills"))?;
    say!(
        "starting the service, waiting up to {} s for the core heartbeat",
        i.wait.as_secs()
    );
    let before = heartbeat(&i.data);
    host.start()?;
    wait_for_beat(&i.data, before, i.wait)
}

/// Stops the service, puts back what was moved aside and restarts it. Returns the reason
/// to print.
fn roll_back(i: &Install, host: &dyn Host, old: &Path, moved: &Moved, why: String) -> String {
    let _ = host.stop();
    let _ = fs::remove_dir_all(i.data.join(NEXT));
    let restore = |name: &str| {
        let (now, prev) = (i.data.join(name), old.join(name));
        if now.exists() {
            settle(&format!("remove the new {name}"), || {
                fs::remove_dir_all(&now)
            })?;
        }
        settle(&format!("put back the previous {name}"), || {
            fs::rename(&prev, &now)
        })
    };
    // try each one, so a failed bin restore still puts the venv back
    let failed: Vec<String> = [("bin", moved.bin), ("venv", moved.venv)]
        .into_iter()
        .filter(|(_, was)| *was)
        .filter_map(|(name, _)| restore(name).err())
        .collect();
    if !failed.is_empty() {
        let e = failed.join("; ");
        return format!(
            "{why}. The rollback failed too ({e}): the previous version is in {}",
            old.display()
        );
    }
    let _ = fs::remove_dir_all(old);
    let what = if moved.venv {
        "phd, ph and venv"
    } else {
        "phd and ph"
    };
    match host.start() {
        Ok(()) => format!("{why}. Put back the previous {what} and restarted the service"),
        Err(e) => {
            format!("{why}. Put back the previous {what}, but the service did not start: {e}")
        }
    }
}

/// Saves the bundled core's hash, so the next ph install skips the sync while it matches.
fn record(data: &Path, hash: &str) {
    if let Err(e) = fs::write(data.join("core.hash"), hash) {
        say!("warning: cannot save the core's hash ({e}): the next ph install syncs again");
    }
}

/// Creates each owner file with its header when missing and hands it to the owner. Best
/// effort: a failure is a warning line, never a failed install.
fn owner_files(data: &Path) {
    for (name, header) in OWNER_FILES {
        if let Err(e) = owner_file(&data.join(name), header) {
            say!("warning: {e}; editing {name} needs sudo or an elevated editor");
        }
    }
}

/// Existing content is never touched. A link or anything but a plain file is refused.
fn owner_file(path: &Path, header: &str) -> Result<(), String> {
    let failed = |e: io::Error| format!("cannot set up {}: {e}", path.display());
    // create_new never follows a link: one in the way is AlreadyExists, then refused below
    match fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
    {
        Ok(mut f) => f.write_all(header.as_bytes()).map_err(failed)?,
        Err(e) if e.kind() == io::ErrorKind::AlreadyExists => {}
        Err(e) => return Err(failed(e)),
    }
    if !fs::symlink_metadata(path).map_err(failed)?.is_file() {
        return Err(not_plain(path));
    }
    hand_over(path)
}

fn not_plain(path: &Path) -> String {
    format!("{} is not a plain file, left as it is", path.display())
}

/// Mac: 0664, group admin, owned by the console user (root when no one is logged in, as in
/// CI, so any admin edits it). Through the open file, never a path a link could replace; a
/// file with a second hard link is refused, as install.sh does. chown needs root: run
/// unprivileged (the tests), only the mode is set.
#[cfg(unix)]
fn hand_over(path: &Path) -> Result<(), String> {
    use std::os::unix::fs::{MetadataExt, OpenOptionsExt, PermissionsExt};
    let failed = |e: io::Error| format!("cannot hand over {}: {e}", path.display());
    let f = fs::OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)
        .map_err(failed)?;
    let meta = f.metadata().map_err(failed)?;
    if !meta.is_file() || meta.nlink() > 1 {
        return Err(not_plain(path));
    }
    f.set_permissions(fs::Permissions::from_mode(0o664))
        .map_err(failed)?;
    if cfg!(target_os = "macos") && unsafe { libc::geteuid() } == 0 {
        const ADMIN: u32 = 80;
        let owner = fs::metadata("/dev/console").map_or(0, |m| m.uid());
        std::os::unix::fs::fchown(&f, Some(owner), Some(ADMIN)).map_err(failed)?;
    }
    Ok(())
}

/// Windows: the data dir's entries, but the service only reads it (it may change the rest of
/// the dir) and the user who ran the elevated installer may change it. /L: a link itself,
/// never its target.
#[cfg(windows)]
fn hand_over(path: &Path) -> Result<(), String> {
    let var = |k: &str| std::env::var(k).unwrap_or_default();
    let (user, domain) = (var("USERNAME"), var("USERDOMAIN"));
    if user.is_empty() || user.ends_with('$') {
        return Err(format!(
            "cannot hand over {}: the installing user is unknown",
            path.display()
        ));
    }
    let who = if domain.is_empty() {
        format!("{user}:M")
    } else {
        format!(r"{domain}\{user}:M")
    };
    let file = path.display().to_string();
    // Administrators own it, so a file the service created first can't keep its owner's
    // implicit right to change the ACL back.
    quiet(
        system32("icacls.exe"),
        &[file.as_str(), "/setowner", "*S-1-5-32-544", "/L"],
    )?;
    quiet(
        system32("icacls.exe"),
        &[
            file.as_str(),
            "/inheritance:r",
            "/grant:r",
            "*S-1-5-32-544:F",
            "*S-1-5-18:F",
            r"NT SERVICE\Powerhouse:RX",
            "*S-1-5-32-545:RX",
            who.as_str(),
            "/L",
        ],
    )
    .map(drop)
}

/// Waits for a heartbeat other than `before`, the last one of the stopped core.
fn wait_for_beat(
    data: &Path,
    before: Option<SystemTime>,
    wait: Duration,
) -> Result<Duration, String> {
    let start = Instant::now();
    loop {
        let beat = heartbeat(data);
        if beat.is_some() && beat != before {
            return Ok(start.elapsed());
        }
        if start.elapsed() >= wait {
            return Err(format!("no core heartbeat within {} s", wait.as_secs()));
        }
        sleep(Duration::from_millis(200));
    }
}

/// A hash of what uv syncs from: uv.lock, pyproject.toml, .python-version and src/. Not
/// uv.lock alone: the venv holds a built copy of the core, and uv.lock doesn't change with
/// the core's own code.
pub fn core_hash(core: &Path) -> io::Result<String> {
    let mut files: Vec<PathBuf> = ["uv.lock", "pyproject.toml", ".python-version"]
        .map(|f| core.join(f))
        .into_iter()
        .filter(|p| p.is_file())
        .collect();
    sources(&core.join("src"), &mut files)?;
    files.sort();
    let mut hash: u64 = 0xcbf2_9ce4_8422_2325; // FNV-1a
    for file in &files {
        let name = file.strip_prefix(core).unwrap_or(file).to_string_lossy();
        let body = fs::read(file)?;
        let bytes = name
            .bytes()
            .chain([0])
            .chain((body.len() as u64).to_le_bytes());
        for b in bytes.chain(body) {
            hash = (hash ^ u64::from(b)).wrapping_mul(0x0100_0000_01b3);
        }
    }
    Ok(format!("{hash:016x}"))
}

/// Every file under `dir`, bytecode caches left out.
fn sources(dir: &Path, out: &mut Vec<PathBuf>) -> io::Result<()> {
    for entry in fs::read_dir(dir)? {
        let path = entry?.path();
        if !path.is_dir() {
            out.push(path);
        } else if path.file_name().is_none_or(|n| n != "__pycache__") {
            sources(&path, out)?;
        }
    }
    Ok(())
}

/// The same sync as the setup scripts: the managed Python and the venv under the data dir,
/// the core copied in (no editable link) and no uv cache.
fn uv_sync(i: &Install, venv: &Path) -> Command {
    let mut uv = Command::new(i.bundle.join(exe("uv")));
    uv.args([
        "sync",
        "--frozen",
        "--no-editable",
        "--no-dev",
        "--no-cache",
        "--compile-bytecode",
        // The venv is a copy with the old core in it, perhaps of the same version.
        "--reinstall-package",
        "powerhouse",
    ]);
    if cfg!(windows) {
        // As install.ps1: copies, so the files take the venv's permissions, not the cache's.
        uv.args(["--link-mode", "copy"]);
    }
    uv.current_dir(i.bundle.join("core"))
        .env("UV_PYTHON_INSTALL_DIR", i.data.join("python"))
        .env("UV_PROJECT_ENVIRONMENT", venv)
        .env("UV_PYTHON_PREFERENCE", "only-managed")
        .env("UV_HTTP_TIMEOUT", "300"); // uv's 30 s gives up on a slow line
    uv
}

fn script_path(bundle: &Path, name: &str) -> PathBuf {
    let ext = if cfg!(windows) { "ps1" } else { "sh" };
    bundle.join("ci").join(format!("{name}.{ext}"))
}

/// A bundled script: install (the first-time setup) or skills.
fn script(bundle: &Path, name: &str) -> Command {
    let path = script_path(bundle, name);
    if cfg!(windows) {
        let mut ps = Command::new(system32(r"WindowsPowerShell\v1.0\powershell.exe"));
        ps.args([
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
        ])
        .arg(path);
        ps
    } else {
        let mut sh = Command::new("/bin/sh");
        sh.arg(path);
        sh
    }
}

fn exe(name: &str) -> String {
    format!("{name}{}", std::env::consts::EXE_SUFFIX)
}

fn system32(file: &str) -> PathBuf {
    let root = std::env::var_os("SystemRoot").unwrap_or_else(|| r"C:\Windows".into());
    PathBuf::from(root).join("System32").join(file)
}

fn copy_bin(from: &Path, to: &Path) -> Result<(), String> {
    let failed = |e: io::Error| format!("cannot copy {} to {}: {e}", from.display(), to.display());
    fs::copy(from, to).map_err(failed)?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        fs::set_permissions(to, fs::Permissions::from_mode(0o755)).map_err(failed)?;
    }
    Ok(())
}

/// Windows keeps a stopped service's files locked until its processes have exited, so moves
/// and deletes there are retried for up to 15 s.
fn settle(what: &str, mut op: impl FnMut() -> io::Result<()>) -> Result<(), String> {
    let patience = if cfg!(windows) { 15 } else { 0 };
    let end = Instant::now() + Duration::from_secs(patience);
    loop {
        match op() {
            Ok(()) => return Ok(()),
            Err(e) if Instant::now() >= end => return Err(format!("cannot {what}: {e}")),
            Err(_) => sleep(Duration::from_millis(250)),
        }
    }
}

/// macOS's admin prompt (osascript "with administrator privileges") starts ph with SIGCHLD
/// blocked, and children inherit that: uv then never hears that its bytecode workers ended
/// and waits forever. Unblocks every signal for this thread, so for what it starts.
fn unblock_signals() {
    #[cfg(unix)]
    unsafe {
        let mut none: libc::sigset_t = std::mem::zeroed();
        libc::sigemptyset(&mut none);
        libc::pthread_sigmask(libc::SIG_SETMASK, &none, std::ptr::null_mut());
    }
}

/// The real host: launchd on Mac, the Service Control Manager (sc.exe) on Windows.
pub struct System;

impl Host for System {
    fn installed(&self) -> bool {
        if cfg!(windows) {
            sc(&["query", SERVICE]).is_ok()
        } else {
            Path::new(PLIST).is_file()
        }
    }

    fn stop(&self) -> Result<(), String> {
        // Each fails when the service is already stopped, and may return before it has gone:
        // sc.exe at STOP_PENDING, and phd gives the core up to 10 s.
        let stopped = || {
            if cfg!(windows) {
                let query = sc(&["query", SERVICE])?;
                Ok::<_, String>(query.split_whitespace().any(|w| w == "STOPPED"))
            } else {
                Ok(launchctl(&["print", LABEL]).is_err()) // no longer loaded
            }
        };
        let _ = if cfg!(windows) {
            sc(&["stop", SERVICE])
        } else {
            launchctl(&["bootout", LABEL])
        };
        let end = Instant::now() + Duration::from_secs(30);
        while !stopped()? {
            if Instant::now() >= end {
                return Err("the service did not stop within 30 s".into());
            }
            sleep(Duration::from_millis(500));
        }
        Ok(())
    }

    fn start(&self) -> Result<(), String> {
        if cfg!(windows) {
            sc(&["start", SERVICE]).map(drop)
        } else {
            launchctl(&["bootstrap", "system", PLIST]).map(drop)
        }
    }

    fn run(&self, cmd: &mut Command) -> Result<(), String> {
        // A script by its file name, anything else (uv) by the program's.
        let script = cmd
            .get_args()
            .last()
            .map(Path::new)
            .filter(|p| p.extension().is_some_and(|e| e == "sh" || e == "ps1"));
        let name = script
            .unwrap_or(Path::new(cmd.get_program()))
            .file_name()
            .map_or_else(String::new, |n| n.to_string_lossy().into_owned());
        unblock_signals();
        let status = cmd
            .status()
            .map_err(|e| format!("cannot run {name}: {e}"))?;
        if status.success() {
            Ok(())
        } else {
            Err(format!("{name} failed ({status})"))
        }
    }
}

fn sc(args: &[&str]) -> Result<String, String> {
    quiet(system32("sc.exe"), args)
}

fn launchctl(args: &[&str]) -> Result<String, String> {
    quiet(PathBuf::from("/bin/launchctl"), args)
}

/// Runs a system tool and returns its output, or what it said when it failed.
fn quiet(program: PathBuf, args: &[&str]) -> Result<String, String> {
    let out = Command::new(&program)
        .args(args)
        .stdin(Stdio::null())
        .output()
        .map_err(|e| format!("cannot run {}: {e}", program.display()))?;
    let text = |b: &[u8]| String::from_utf8_lossy(b).trim().to_string();
    if out.status.success() {
        Ok(text(&out.stdout))
    } else {
        let said = [text(&out.stdout), text(&out.stderr)].join(" ");
        Err(format!(
            "{} {} failed: {}",
            program.display(),
            args.join(" "),
            said.trim()
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::RefCell;
    use std::ffi::OsStr;

    /// A temp tree: the app's folder with the new phd, ph and the bundle, and a data dir with
    /// the old phd, ph and venv.
    struct Fixture {
        root: PathBuf,
        job: Install,
    }

    impl Fixture {
        fn new(name: &str) -> Fixture {
            let root =
                std::env::temp_dir().join(format!("phd-install-{name}-{}", std::process::id()));
            let _ = fs::remove_dir_all(&root);
            let (app, data) = (root.join("app"), root.join("data"));
            let bundle = app.join("bundle");
            let script = |name: &str| script_path(&bundle, name);
            let core = bundle.join("core");
            for (path, text) in [
                (app.join(exe("phd")), "new phd"),
                (app.join(exe("ph")), "new ph"),
                (bundle.join(exe("uv")), "uv"),
                (core.join("uv.lock"), "lock 2"),
                (core.join("pyproject.toml"), "[project]"),
                (core.join(".python-version"), "3.13"),
                (
                    core.join("src").join("powerhouse").join("__init__.py"),
                    "code 2",
                ),
                (script("install"), "setup"),
                (script("skills"), "skills"),
                (data.join("bin").join(exe("phd")), "old phd"),
                (data.join("bin").join(exe("ph")), "old ph"),
                (data.join("venv").join("marker"), "old venv"),
            ] {
                fs::create_dir_all(path.parent().unwrap()).unwrap();
                fs::write(path, text).unwrap();
            }
            let job = Install {
                data,
                bundle,
                bins: app,
                admin: true,
                wait: Duration::from_secs(5),
            };
            Fixture { root, job }
        }

        fn read(&self, rel: &str) -> String {
            fs::read_to_string(self.job.data.join(rel)).unwrap_or_default()
        }

        fn bin(&self, name: &str) -> String {
            self.read(&format!("bin/{}", exe(name)))
        }

        /// The installed venv matches the bundle, as after an earlier ph install.
        fn synced(&self) {
            let hash = core_hash(&self.job.bundle.join("core")).unwrap();
            fs::write(self.job.data.join("core.hash"), hash).unwrap();
        }
    }

    impl Drop for Fixture {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.root);
        }
    }

    /// Records each call. uv writes a new venv (and fails if told to); the setup script
    /// starts the service as the real one does.
    struct Fake {
        data: PathBuf,
        installed: bool,
        beats: bool,
        uv_fails: bool,
        stop_fails: bool,
        calls: RefCell<Vec<String>>,
        commands: RefCell<Vec<Command>>,
    }

    impl Fake {
        fn new(f: &Fixture) -> Fake {
            Fake {
                data: f.job.data.clone(),
                installed: true,
                beats: true,
                uv_fails: false,
                stop_fails: false,
                calls: RefCell::default(),
                commands: RefCell::default(),
            }
        }

        fn calls(&self) -> Vec<String> {
            self.calls.borrow().clone()
        }

        fn beat(&self) {
            if self.beats {
                let state = self.data.join("state");
                fs::create_dir_all(&state).unwrap();
                fs::write(state.join("core.heartbeat"), "{}").unwrap();
            }
        }
    }

    impl Host for Fake {
        fn installed(&self) -> bool {
            self.installed
        }

        fn stop(&self) -> Result<(), String> {
            self.calls.borrow_mut().push("stop".into());
            if self.stop_fails {
                return Err("timed out".into());
            }
            Ok(())
        }

        fn start(&self) -> Result<(), String> {
            self.calls.borrow_mut().push("start".into());
            self.beat();
            Ok(())
        }

        fn run(&self, cmd: &mut Command) -> Result<(), String> {
            let program = Path::new(cmd.get_program()).file_stem().unwrap();
            let call = if program == "uv" {
                let venv = PathBuf::from(env(cmd, "UV_PROJECT_ENVIRONMENT").unwrap());
                fs::create_dir_all(&venv).unwrap();
                fs::write(venv.join("marker"), "new venv").unwrap();
                "uv"
            } else {
                let script = Path::new(cmd.get_args().last().unwrap());
                match script.file_stem().unwrap().to_str().unwrap() {
                    "install" => {
                        self.beat();
                        "setup"
                    }
                    other => other,
                }
            };
            self.calls.borrow_mut().push(call.into());
            let mut copy = Command::new(cmd.get_program());
            copy.args(cmd.get_args());
            for (k, v) in cmd.get_envs() {
                copy.env(k, v.unwrap_or_default());
            }
            if let Some(dir) = cmd.get_current_dir() {
                copy.current_dir(dir);
            }
            self.commands.borrow_mut().push(copy);
            if call == "uv" && self.uv_fails {
                return Err("uv failed (exit status: 2)".into());
            }
            Ok(())
        }
    }

    fn env<'a>(cmd: &'a Command, name: &str) -> Option<&'a OsStr> {
        cmd.get_envs()
            .find(|(k, _)| *k == name)
            .and_then(|(_, v)| v)
    }

    #[test]
    fn the_default_bundle_is_where_tauri_puts_resources() {
        let app = Path::new("Powerhouse.app").join("Contents");
        let bins = app.join("MacOS");
        let want = if cfg!(target_os = "macos") {
            app.join("Resources").join("bundle")
        } else {
            bins.join("bundle")
        };
        assert_eq!(default_bundle(&bins), want);
    }

    #[test]
    fn refuses_without_root_or_admin() {
        let mut f = Fixture::new("refuse");
        f.job.admin = false;
        let fake = Fake::new(&f);
        let e = install(&f.job, &fake).unwrap_err();
        assert!(
            e.contains(if cfg!(windows) {
                "run elevated"
            } else {
                "run with sudo"
            }),
            "{e}"
        );
        assert!(fake.calls().is_empty());
        assert_eq!(f.bin("phd"), "old phd");
    }

    #[test]
    fn swaps_in_the_new_phd_and_ph() {
        let f = Fixture::new("swap");
        f.synced();
        let fake = Fake::new(&f);
        let done = install(&f.job, &fake).unwrap();
        assert!(done.starts_with("Powerhouse upgraded"), "{done}");
        assert_eq!(
            (f.bin("phd"), f.bin("ph")),
            ("new phd".into(), "new ph".into())
        );
        assert_eq!(fake.calls(), ["stop", "skills", "start"]);
        assert!(!f.job.data.join("rollback").exists());
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let mode = fs::metadata(f.job.data.join("bin/phd"))
                .unwrap()
                .permissions()
                .mode();
            assert_eq!(mode & 0o777, 0o755);
        }
    }

    #[test]
    fn keeps_the_venv_when_the_core_is_unchanged() {
        let f = Fixture::new("nosync");
        f.synced();
        let before = f.read("core.hash");
        let fake = Fake::new(&f);
        install(&f.job, &fake).unwrap();
        assert!(!fake.calls().contains(&"uv".to_string()));
        assert_eq!(f.read("venv/marker"), "old venv");
        assert_eq!(f.read("core.hash"), before);
    }

    #[test]
    fn syncs_a_new_venv_when_uv_lock_changed() {
        let f = Fixture::new("sync");
        f.synced();
        fs::write(f.job.bundle.join("core/uv.lock"), "lock 3").unwrap();
        fs::create_dir_all(f.job.data.join("venv/lib")).unwrap();
        fs::write(f.job.data.join("venv/lib/numpy"), "kept").unwrap();
        fs::create_dir_all(f.job.data.join("venv.next/half")).unwrap(); // a killed install's
        let fake = Fake::new(&f);
        install(&f.job, &fake).unwrap();
        // The service stops only once the venv is ready.
        assert_eq!(fake.calls(), ["uv", "stop", "skills", "start"]);
        assert_eq!(f.read("venv/marker"), "new venv");
        assert_eq!(f.read("venv/lib/numpy"), "kept"); // installed packages aren't fetched again
        assert!(!f.job.data.join("venv/half").exists());
        assert!(!f.job.data.join("venv.next").exists());
        assert_eq!(f.bin("phd"), "new phd");
        let hash = core_hash(&f.job.bundle.join("core")).unwrap();
        assert_eq!(f.read("core.hash"), hash);

        let uv = &fake.commands.borrow()[0];
        let args: Vec<_> = uv.get_args().map(|a| a.to_str().unwrap()).collect();
        assert_eq!(
            args[..8],
            [
                "sync",
                "--frozen",
                "--no-editable",
                "--no-dev",
                "--no-cache",
                "--compile-bytecode",
                "--reinstall-package",
                "powerhouse"
            ]
        );
        assert_eq!(uv.get_program(), f.job.bundle.join(exe("uv")));
        assert_eq!(
            uv.get_current_dir(),
            Some(f.job.bundle.join("core").as_path())
        );
        let data = &f.job.data;
        assert_eq!(
            env(uv, "UV_PYTHON_INSTALL_DIR"),
            Some(data.join("python").as_os_str())
        );
        assert_eq!(
            env(uv, "UV_PROJECT_ENVIRONMENT"),
            Some(data.join("venv.next").as_os_str())
        );
        assert_eq!(
            env(uv, "UV_PYTHON_PREFERENCE"),
            Some(OsStr::new("only-managed"))
        );
    }

    #[test]
    fn syncs_when_only_the_core_code_changed() {
        let f = Fixture::new("code");
        f.synced();
        let init = f.job.bundle.join("core/src/powerhouse/__init__.py");
        fs::write(init, "code 3").unwrap();
        // Bytecode isn't source: a new cache alone changes nothing.
        let cache = f.job.bundle.join("core/src/powerhouse/__pycache__");
        fs::create_dir_all(&cache).unwrap();
        let hash = core_hash(&f.job.bundle.join("core")).unwrap();
        fs::write(cache.join("x.pyc"), "bytes").unwrap();
        assert_eq!(core_hash(&f.job.bundle.join("core")).unwrap(), hash);

        let fake = Fake::new(&f);
        install(&f.job, &fake).unwrap();
        assert!(fake.calls().contains(&"uv".to_string()));
        assert_eq!(f.read("core.hash"), hash);
    }

    #[test]
    fn a_stop_that_times_out_changes_nothing_and_starts_the_service_again() {
        let f = Fixture::new("badstop");
        f.synced();
        let mut fake = Fake::new(&f);
        fake.stop_fails = true;
        let e = install(&f.job, &fake).unwrap_err();
        assert!(
            e.starts_with("cannot stop the service, nothing changed"),
            "{e}"
        );
        assert_eq!(fake.calls(), ["stop", "start"]);
        assert_eq!(f.bin("phd"), "old phd");
        assert!(!f.job.data.join("rollback").exists());
    }

    #[test]
    fn a_failed_sync_leaves_the_service_running() {
        let f = Fixture::new("badsync");
        fs::write(f.job.data.join("core.hash"), "an older core").unwrap();
        let mut fake = Fake::new(&f);
        fake.uv_fails = true;
        let e = install(&f.job, &fake).unwrap_err();
        assert!(e.starts_with("uv failed"), "{e}");
        assert!(e.contains("the service is still running"), "{e}");
        assert_eq!(fake.calls(), ["uv"]); // never stopped
        assert_eq!(
            (f.bin("phd"), f.bin("ph")),
            ("old phd".into(), "old ph".into())
        );
        assert_eq!(f.read("venv/marker"), "old venv");
        assert_eq!(f.read("core.hash"), "an older core");
        assert!(!f.job.data.join("venv.next").exists());
        assert!(!f.job.data.join("rollback").exists());
    }

    /// As the admin prompt leaves it: the child must not inherit a blocked SIGCHLD.
    #[cfg(unix)]
    #[test]
    fn runs_programs_with_sigchld_unblocked() {
        let blocked = || unsafe {
            let mut now: libc::sigset_t = std::mem::zeroed();
            libc::pthread_sigmask(libc::SIG_SETMASK, std::ptr::null(), &mut now);
            libc::sigismember(&now, libc::SIGCHLD) == 1
        };
        unsafe {
            let mut chld: libc::sigset_t = std::mem::zeroed();
            libc::sigemptyset(&mut chld);
            libc::sigaddset(&mut chld, libc::SIGCHLD);
            libc::pthread_sigmask(libc::SIG_BLOCK, &chld, std::ptr::null_mut());
        }
        assert!(blocked());
        // perl's POSIX module reads the mask the child really got
        let check = "use POSIX; my $m = POSIX::SigSet->new; \
                     sigprocmask(SIG_BLOCK, POSIX::SigSet->new, $m); exit $m->ismember(SIGCHLD);";
        System
            .run(Command::new("perl").args(["-e", check]))
            .unwrap();
        assert!(!blocked());
    }

    #[cfg(unix)]
    #[test]
    fn copies_a_tree_with_its_links_and_modes() {
        use std::os::unix::fs::PermissionsExt;
        let f = Fixture::new("tree");
        let (from, to) = (f.root.join("from"), f.root.join("to"));
        fs::create_dir_all(from.join("bin")).unwrap();
        fs::write(from.join("bin/tool"), "x").unwrap();
        fs::set_permissions(from.join("bin/tool"), fs::Permissions::from_mode(0o755)).unwrap();
        std::os::unix::fs::symlink("/nowhere/python", from.join("bin/python")).unwrap();
        copy_tree(&from, &to).unwrap();
        let mode = fs::metadata(to.join("bin/tool"))
            .unwrap()
            .permissions()
            .mode();
        assert_eq!(mode & 0o777, 0o755);
        assert_eq!(
            fs::read_link(to.join("bin/python")).unwrap(),
            Path::new("/nowhere/python")
        );
    }

    #[test]
    fn rolls_back_when_the_new_core_sends_no_heartbeat() {
        let mut f = Fixture::new("nobeat");
        f.job.wait = Duration::from_millis(300);
        fs::write(f.job.data.join("core.hash"), "an older core").unwrap();
        let mut fake = Fake::new(&f);
        fake.beats = false;
        let e = install(&f.job, &fake).unwrap_err();
        assert!(e.starts_with("no core heartbeat within"), "{e}");
        assert_eq!(
            fake.calls(),
            ["uv", "stop", "skills", "start", "stop", "start"]
        );
        assert_eq!(
            (f.bin("phd"), f.bin("ph")),
            ("old phd".into(), "old ph".into())
        );
        assert_eq!(f.read("venv/marker"), "old venv");
        assert_eq!(f.read("core.hash"), "an older core");
        assert!(!f.job.data.join("rollback").exists());
    }

    #[test]
    fn a_first_install_runs_the_bundled_setup() {
        let f = Fixture::new("first");
        let mut fake = Fake::new(&f);
        fake.installed = false;
        let done = install(&f.job, &fake).unwrap();
        assert!(done.starts_with("Powerhouse installed"), "{done}");
        assert_eq!(fake.calls(), ["setup"]);
        let setup = &fake.commands.borrow()[0];
        let script = script_path(&f.job.bundle, "install");
        assert_eq!(setup.get_args().last(), Some(script.as_os_str()));
        assert_eq!(env(setup, "PH_BIN_DIR"), Some(f.job.bins.as_os_str()));
        assert_eq!(
            env(setup, "PH_UV"),
            Some(f.job.bundle.join(exe("uv")).as_os_str())
        );
        let hash = core_hash(&f.job.bundle.join("core")).unwrap();
        assert_eq!(f.read("core.hash"), hash);
        for (name, header) in OWNER_FILES {
            assert_eq!(f.read(name), header);
        }
    }

    #[test]
    fn an_upgrade_creates_the_owner_files_and_keeps_what_is_written() {
        let f = Fixture::new("owner");
        f.synced();
        fs::write(f.job.data.join("plans.yaml"), "- {id: P-1}\n").unwrap();
        install(&f.job, &Fake::new(&f)).unwrap();
        assert_eq!(f.read("plans.yaml"), "- {id: P-1}\n");
        assert!(f.read("watchlist.yaml").starts_with("# Your watchlist."));
        assert!(f.read("rules.yaml").starts_with("# Your rules."));
        #[cfg(unix)]
        for name in ["plans.yaml", "watchlist.yaml", "rules.yaml"] {
            use std::os::unix::fs::PermissionsExt;
            let mode = fs::metadata(f.job.data.join(name))
                .unwrap()
                .permissions()
                .mode();
            assert_eq!(mode & 0o777, 0o664, "{name}");
        }
    }

    #[cfg(unix)]
    #[test]
    fn refuses_a_linked_owner_file_and_still_installs() {
        use std::os::unix::fs::{PermissionsExt, symlink};
        let f = Fixture::new("ownerlink");
        f.synced();
        let elsewhere = f.root.join("elsewhere");
        fs::write(&elsewhere, "not yours").unwrap();
        fs::set_permissions(&elsewhere, fs::Permissions::from_mode(0o600)).unwrap();
        let (plans, watch) = (
            f.job.data.join("plans.yaml"),
            f.job.data.join("watchlist.yaml"),
        );
        symlink(&elsewhere, &plans).unwrap();
        fs::hard_link(&elsewhere, &watch).unwrap();

        let done = install(&f.job, &Fake::new(&f)).unwrap();
        assert!(done.starts_with("Powerhouse upgraded"), "{done}");
        for (path, header) in [(&plans, OWNER_FILES[0].1), (&watch, OWNER_FILES[1].1)] {
            let e = owner_file(path, header).unwrap_err();
            assert!(e.ends_with("is not a plain file, left as it is"), "{e}");
        }
        assert_eq!(fs::read_to_string(&elsewhere).unwrap(), "not yours");
        let mode = fs::metadata(&elsewhere).unwrap().permissions().mode();
        assert_eq!(mode & 0o777, 0o600);
    }

    #[test]
    fn refuses_an_unfinished_install_or_a_partial_bundle() {
        let f = Fixture::new("leftover");
        fs::create_dir_all(f.job.data.join("rollback")).unwrap();
        let fake = Fake::new(&f);
        let e = install(&f.job, &fake).unwrap_err();
        assert!(e.contains("did not finish"), "{e}");

        fs::remove_file(f.job.bundle.join(exe("uv"))).unwrap();
        let e = install(&f.job, &fake).unwrap_err();
        assert!(e.starts_with("no Powerhouse bundle here"), "{e}");
        assert!(fake.calls().is_empty());
        assert_eq!(f.bin("phd"), "old phd");
    }
}
