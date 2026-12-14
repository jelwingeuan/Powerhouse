//! OpenD, moomoo's own quote gateway, on this computer: fetched only from moomoo's official link
//! (never bundled or mirrored), checked against moomoo's signature before anything uses it, and
//! started in its own window, where the owner signs in. Powerhouse never writes OpenD's config or
//! any sign-in value. Per user: no admin rights here.
//!
//! Windows: the inner layout of moomoo's .7z and its Authenticode signer are not verified yet.
//! The install expects one moomoo_OpenD-GUI_* folder with one .exe at its top, and requires every
//! .exe and .dll in that folder to be validly signed by a subject naming Futu Network Technology.
//! When Windows' own tar can't unpack the .7z, or the layout differs, the error starts with
//! "download page:" and the app offers moomoo's download page instead.

use std::fs::FileType;
use std::io::ErrorKind;
use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Command, Output, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;
use tauri::Emitter;

use crate::{js, last_line, main_only, powershell, system_root};

const FETCH_MAC: &str = "https://www.moomoo.com/download/fetch-lasted-link?name=opend-macos";
const FETCH_WIN: &str = "https://www.moomoo.com/download/fetch-lasted-link?name=opend-windows";
/// The only hosts a download may come from, after every redirect.
const HOSTS: [&str; 2] = ["www.moomoo.com", "softwaredownload.futustatic.com"];
const CDN: &str = "softwaredownload.futustatic.com";
/// moomoo's own download page, opened in the browser when the download can't be done here.
const PAGE: &str = "https://www.moomoo.com/download/OpenAPI";
/// An honest User-Agent: moomoo's site refuses curl's own, and a browser's is never sent.
const UA: &str = concat!(
    "Powerhouse/",
    env!("CARGO_PKG_VERSION"),
    " (+https://github.com/jelwingeuan/Powerhouse)"
);
/// Mac pins: moomoo's Developer ID team and OpenD's bundle id.
const TEAM: &str = "6HE4ZULJ45";
const BUNDLE: &str = "com.moomoo.opend";
/// Windows pin: the Authenticode signer's subject must name it.
const SIGNER: &str = "Futu Network Technology";
const AGENT: &str = "com.powerhouse.opend";
#[cfg(windows)]
const RUN_VALUE: &str = "Powerhouse OpenD";
const API_PORT: u16 = 11111;

/// One install at a time: a second click waits for the first to finish.
static BUSY: AtomicBool = AtomicBool::new(false);

fn home() -> Option<PathBuf> {
    env_dir("HOME")
}

/// ~/Applications/moomoo_OpenD.app
fn mac_app() -> Option<PathBuf> {
    Some(home()?.join("Applications").join("moomoo_OpenD.app"))
}

fn env_dir(var: &str) -> Option<PathBuf> {
    std::env::var_os(var).filter(|d| !d.is_empty()).map(PathBuf::from)
}

/// %LOCALAPPDATA%\Programs\moomoo OpenD
fn win_dir() -> Option<PathBuf> {
    Some(env_dir("LOCALAPPDATA")?.join("Programs").join("moomoo OpenD"))
}

/// Where OpenD may already be: Powerhouse's own install first, then where moomoo or the owner
/// put it. The Windows folder names besides Powerhouse's own are unverified.
fn places() -> Vec<PathBuf> {
    if cfg!(windows) {
        let bases = [
            env_dir("LOCALAPPDATA").map(|d| d.join("Programs")),
            env_dir("ProgramFiles"),
            env_dir("ProgramFiles(x86)"),
        ];
        bases
            .into_iter()
            .flatten()
            .flat_map(|b| ["moomoo OpenD", "moomoo_OpenD"].map(|n| b.join(n)))
            .collect()
    } else {
        let user = home().map(|h| h.join("Applications"));
        user.into_iter()
            .chain([PathBuf::from("/Applications")])
            .map(|d| d.join("moomoo_OpenD.app"))
            .collect()
    }
}

fn agent_path() -> Option<PathBuf> {
    Some(home()?.join("Library/LaunchAgents").join(format!("{AGENT}.plist")))
}

/// A tool from the system's own folder, never one found on PATH.
fn tool(name: &str) -> PathBuf {
    if cfg!(windows) {
        system_root().join("System32").join(format!("{name}.exe"))
    } else {
        PathBuf::from("/usr/bin").join(name)
    }
}

/// No console window flashes up on Windows.
fn quiet(mut c: Command) -> Command {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        c.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    c.stdin(Stdio::null());
    c
}

/// Runs to the end; a failure is a plain reason with the tool's last line.
fn run(mut c: Command, what: &str) -> Result<Output, String> {
    let out = c
        .output()
        .map_err(|e| format!("couldn't run {what}: {e}"))?;
    if out.status.success() {
        Ok(out)
    } else {
        Err(match last_line(&out.stderr) {
            Some(why) => format!("{what} failed: {why}"),
            None => format!("{what} failed"),
        })
    }
}

/// curl over HTTPS only, saying honestly who asks.
fn curl() -> Command {
    let mut c = quiet(Command::new(tool("curl")));
    c.args(["--proto", "=https", "--silent", "--show-error", "--user-agent", UA]);
    c
}

/// A reason the app answers by offering moomoo's download page.
fn page(why: &str) -> String {
    format!("download page: {why}")
}

/// The URL's host when it is HTTPS on one of the pinned hosts, else a plain reason.
fn pinned(url: &str) -> Result<&str, String> {
    let refused = || format!("refused a download from {url}: not moomoo's official link");
    if !url.bytes().all(|b| b.is_ascii_graphic()) {
        return Err(refused());
    }
    let rest = url.strip_prefix("https://").ok_or_else(refused)?;
    let authority = rest.split(['/', '?', '#']).next().unwrap_or("");
    let host = authority.strip_suffix(":443").unwrap_or(authority);
    if HOSTS.contains(&host) {
        Ok(host)
    } else {
        Err(refused())
    }
}

/// curl's "%{http_code} %{redirect_url}": the next pinned URL of a redirect.
fn next_hop(written: &str) -> Result<String, String> {
    let (code, url) = written.trim().split_once(' ').unwrap_or((written.trim(), ""));
    if !matches!(code, "301" | "302" | "303" | "307" | "308") || url.is_empty() {
        return Err(page(&format!("moomoo's download link answered {code}, not a download")));
    }
    pinned(url)?;
    if url.split(['?', '#']).next().unwrap_or("").ends_with("/403") {
        return Err(page(
            "moomoo's site refused the download; get OpenD from moomoo's download page instead",
        ));
    }
    Ok(url.to_owned())
}

/// Follows moomoo's link one hop at a time, checking each hop's host before going there,
/// to the file on moomoo's download host.
fn resolve(mut url: String) -> Result<String, String> {
    for _ in 0..3 {
        let mut c = curl();
        c.args(["--max-time", "30"])
            .args(["--output", if cfg!(windows) { "NUL" } else { "/dev/null" }])
            .args(["--write-out", "%{http_code} %{redirect_url}", "--"])
            .arg(&url);
        let out = run(c, "the download")?;
        url = next_hop(&String::from_utf8_lossy(&out.stdout))?;
        if pinned(&url)? == CDN {
            return Ok(url);
        }
    }
    Err(page("moomoo's download link went round in circles"))
}

/// The package's file name and version: moomoo_OpenD_<ver>_Mac.tar.gz or _Windows.7z.
fn package(url: &str, windows: bool) -> Result<(String, String), String> {
    let name = url.split(['?', '#']).next().unwrap_or("").rsplit('/').next().unwrap_or("");
    let tail = if windows { "_Windows.7z" } else { "_Mac.tar.gz" };
    let version = name
        .strip_prefix("moomoo_OpenD_")
        .and_then(|n| n.strip_suffix(tail))
        .filter(|v| !v.is_empty() && v.chars().all(|c| c.is_ascii_alphanumeric() || c == '.'));
    match version {
        Some(v) => Ok((name.to_owned(), v.to_owned())),
        None => Err(format!("{name} is not an OpenD package")),
    }
}

/// Content-Length from `curl --head`'s headers, for the progress bar.
fn length(headers: &str) -> Option<u64> {
    headers.lines().rev().find_map(|l| {
        let (k, v) = l.split_once(':')?;
        k.trim().eq_ignore_ascii_case("content-length").then(|| v.trim().parse().ok())?
    })
}

/// The package into `file`, with no redirect followed: the host was checked before.
fn download(url: &str, file: &Path, progress: &dyn Fn(&str, Option<f64>)) -> Result<(), String> {
    pinned(url)?;
    let fetch = || {
        let mut c = curl();
        c.arg("--fail");
        c
    };
    let mut head = fetch();
    head.args(["--head", "--max-time", "30", "--"]).arg(url);
    let total = head.output().ok().and_then(|o| length(&String::from_utf8_lossy(&o.stdout)));

    let mut c = fetch();
    c.args(["--max-time", "3600", "--write-out", "%{http_code} %{url_effective}", "--output"])
        .arg(file)
        .arg("--")
        .arg(url)
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    let mut child = c.spawn().map_err(|e| format!("couldn't run the download: {e}"))?;
    progress("download", total.map(|_| 0.0));
    while child.try_wait().map_err(|e| e.to_string())?.is_none() {
        std::thread::sleep(Duration::from_millis(500));
        if let (Some(t), Ok(m)) = (total, std::fs::metadata(file)) {
            progress("download", Some((m.len() as f64 * 100.0 / t.max(1) as f64).min(100.0)));
        }
    }
    let out = child.wait_with_output().map_err(|e| e.to_string())?;
    let written = String::from_utf8_lossy(&out.stdout);
    if !out.status.success() || written.trim() != format!("200 {url}") {
        let why = last_line(&out.stderr).unwrap_or_else(|| written.trim().to_owned());
        return Err(format!("the download failed: {why}"));
    }
    Ok(())
}

/// A folder removed with everything in it when this goes out of scope.
struct Gone(PathBuf);

impl Gone {
    /// A new, empty folder: never one that was already there.
    fn fresh(base: &Path, name: &str) -> Result<Self, String> {
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.subsec_nanos())
            .unwrap_or(0);
        let dir = base.join(format!("{name}-{}-{nanos}", std::process::id()));
        std::fs::create_dir(&dir).map_err(|e| format!("couldn't make a folder for the download: {e}"))?;
        Ok(Gone(dir))
    }
}

impl Drop for Gone {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

/// A disk image mounted read-only, detached when this goes out of scope.
struct Mounted(PathBuf);

impl Drop for Mounted {
    fn drop(&mut self) {
        let mut c = quiet(Command::new(tool("hdiutil")));
        c.args(["detach", "-force"]).arg(&self.0);
        let _ = c.output();
    }
}

/// The one entry under `dir` (depth levels down, symlinks not followed) that `pick` takes.
fn only(dir: &Path, depth: u8, pick: &dyn Fn(&Path, &FileType) -> bool) -> Result<PathBuf, String> {
    fn walk(dir: &Path, depth: u8, pick: &dyn Fn(&Path, &FileType) -> bool, found: &mut Vec<PathBuf>) {
        let Ok(entries) = std::fs::read_dir(dir) else { return };
        for e in entries.flatten() {
            let Ok(kind) = e.file_type() else { continue };
            let path = e.path();
            if pick(&path, &kind) {
                found.push(path.clone());
            }
            if kind.is_dir() && depth > 1 {
                walk(&path, depth - 1, pick, found);
            }
        }
    }
    let mut found = Vec::new();
    walk(dir, depth, pick, &mut found);
    match <[PathBuf; 1]>::try_from(found) {
        Ok([one]) => Ok(one),
        Err(_) => Err("moomoo's package has an unexpected layout: nothing was installed".into()),
    }
}

fn named(path: &Path, test: impl Fn(&str) -> bool) -> bool {
    path.file_name().and_then(|n| n.to_str()).is_some_and(test)
}

/// The one .exe at the top of `dir`.
fn exe_in(dir: &Path) -> Result<PathBuf, String> {
    only(dir, 1, &|p, k| k.is_file() && named(p, |n| n.to_ascii_lowercase().ends_with(".exe")))
}

/// Puts `new` at `dest`; an older one is moved aside first and removed only once `new` is in.
fn swap(new: &Path, dest: &Path) -> Result<(), String> {
    let name = dest.file_name().and_then(|n| n.to_str()).unwrap_or("OpenD");
    let old = dest.with_file_name(format!(".{name}.old"));
    let _ = std::fs::remove_dir_all(&old);
    let had = dest.exists();
    if had {
        std::fs::rename(dest, &old)
            .map_err(|_| "couldn't move the older OpenD aside: quit OpenD and try again".to_string())?;
    }
    if let Err(e) = std::fs::rename(new, dest) {
        if had {
            let _ = std::fs::rename(&old, dest);
        }
        return Err(format!("couldn't install OpenD: {e}"));
    }
    let _ = std::fs::remove_dir_all(&old);
    Ok(())
}

/// codesign -dv's lines must name moomoo's team and OpenD's bundle id exactly.
fn signer_mac(details: &str) -> Result<(), String> {
    let has = |want: String| details.lines().any(|l| l.trim() == want);
    if has(format!("TeamIdentifier={TEAM}")) && has(format!("Identifier={BUNDLE}")) {
        Ok(())
    } else {
        Err("OpenD isn't signed by moomoo: refused".into())
    }
}

/// One "<Status>|<signer subject>" line per file from Get-AuthenticodeSignature: at least one,
/// and every one Valid and signed by moomoo.
fn signer_win(answer: &str) -> Result<(), String> {
    let lines: Vec<&str> = answer.lines().map(str::trim).filter(|l| !l.is_empty()).collect();
    let moomoo = |l: &&str| matches!(l.split_once('|'), Some(("Valid", s)) if s.contains(SIGNER));
    if !lines.is_empty() && lines.iter().all(moomoo) {
        Ok(())
    } else {
        Err("OpenD isn't signed by moomoo: refused".into())
    }
}

/// Sealed, notarized and signed by moomoo's team as OpenD, or refused.
fn verify_mac(app: &Path) -> Result<(), String> {
    let requirement = format!(
        "=anchor apple generic and certificate leaf[subject.OU] = \"{TEAM}\" and identifier \"{BUNDLE}\""
    );
    let mut c = quiet(Command::new(tool("codesign")));
    c.args(["--verify", "--deep", "--strict", "-R", &requirement]).arg(app);
    run(c, "the signature check")?;
    let mut c = quiet(Command::new("/usr/sbin/spctl"));
    c.args(["--assess", "--type", "exec"]).arg(app);
    run(c, "the notarization check")?;
    let mut c = quiet(Command::new(tool("codesign")));
    c.arg("-dv").arg(app);
    signer_mac(&String::from_utf8_lossy(&run(c, "the signature check")?.stderr))
}

/// Every .exe and .dll in `dir`, at any depth, validly signed by moomoo, or refused.
fn verify_win(dir: &Path) -> Result<(), String> {
    let mut c = quiet(Command::new(powershell()));
    c.args([
        "-NoProfile",
        "-NonInteractive",
        "-Command",
        "Get-ChildItem -LiteralPath $env:OPEND_DIR -Recurse -File | Where-Object { $_.Extension -in '.exe', '.dll' } | ForEach-Object { $s = Get-AuthenticodeSignature -LiteralPath $_.FullName; \"$($s.Status)|$($s.SignerCertificate.Subject)\" }",
    ])
    .env("OPEND_DIR", dir);
    signer_win(&String::from_utf8_lossy(&run(c, "the signature check")?.stdout))
}

/// The value of `plutil -extract <key> xml1`.
fn plist_string(xml: &str) -> Option<String> {
    let start = xml.find("<string>")? + "<string>".len();
    let end = start + xml[start..].find("</string>")?;
    Some(xml[start..end].trim().to_owned()).filter(|v| !v.is_empty())
}

fn version_of(path: &Path) -> Option<String> {
    if cfg!(windows) {
        let mut c = quiet(Command::new(powershell()));
        c.args([
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "(Get-Item -LiteralPath $env:OPEND_EXE).VersionInfo.ProductVersion",
        ])
        .env("OPEND_EXE", path);
        last_line(&run(c, "PowerShell").ok()?.stdout)
    } else {
        let mut c = quiet(Command::new(tool("plutil")));
        c.args(["-extract", "CFBundleShortVersionString", "xml1", "-o", "-"])
            .arg(path.join("Contents").join("Info.plist"));
        plist_string(&String::from_utf8_lossy(&run(c, "plutil").ok()?.stdout))
    }
}

/// The installed app (Mac) or exe (Windows), wherever it was found first.
fn installed() -> Option<PathBuf> {
    places().into_iter().find_map(|p| {
        if cfg!(windows) {
            exe_in(&p).ok()
        } else {
            p.is_dir().then_some(p)
        }
    })
}

/// The installed OpenD, checked against moomoo's signature on every use.
fn verified() -> Result<PathBuf, String> {
    let path = installed().ok_or("install OpenD first")?;
    let checked = if cfg!(windows) {
        verify_win(path.parent().unwrap_or(path.as_path()))
    } else {
        verify_mac(&path)
    };
    checked.map_err(|e| format!("{e}: {}", path.display()))?;
    Ok(path)
}

/// Downloads OpenD from moomoo's official link and copies the app, signature checked, to `dest`:
/// the package's version.
fn fetch_mac(dest: &Path, progress: &dyn Fn(&str, Option<f64>)) -> Result<String, String> {
    let tmp = Gone::fresh(&std::env::temp_dir(), "ph-opend")?;
    let url = resolve(FETCH_MAC.into())?;
    let (name, version) = package(&url, false)?;
    let file = tmp.0.join(name);
    download(&url, &file, progress)?;

    progress("verify", None);
    let x = tmp.0.join("x");
    std::fs::create_dir(&x).map_err(|e| e.to_string())?;
    let mut c = quiet(Command::new(tool("tar")));
    c.arg("-xzf").arg(&file).arg("-C").arg(&x);
    run(c, "unpacking")?;
    let dmg = only(&x, 4, &|p, k| k.is_file() && named(p, |n| n.ends_with(".dmg")))?;
    let mnt = tmp.0.join("mnt");
    std::fs::create_dir(&mnt).map_err(|e| e.to_string())?;
    let mut c = quiet(Command::new(tool("hdiutil")));
    c.args(["attach", "-nobrowse", "-readonly", "-noautoopen", "-mountpoint"])
        .arg(&mnt)
        .arg(&dmg);
    run(c, "opening the disk image")?;
    let mounted = Mounted(mnt);
    let from = mounted.0.join("moomoo_OpenD.app");
    if !std::fs::symlink_metadata(&from).is_ok_and(|m| m.is_dir()) {
        return Err("moomoo's package has an unexpected layout: nothing was installed".into());
    }
    let mut c = quiet(Command::new(tool("ditto")));
    c.arg(&from).arg(dest);
    run(c, "copying OpenD")?;
    drop(mounted);
    verify_mac(dest).map_err(|e| format!("{e}, and the download was deleted"))?;
    Ok(version)
}

fn install_mac(progress: &dyn Fn(&str, Option<f64>)) -> Result<String, String> {
    let app = mac_app().ok_or("no home folder")?;
    let apps = app.parent().ok_or("no Applications folder")?;
    std::fs::create_dir_all(apps).map_err(|e| e.to_string())?;
    let incoming = Gone(apps.join(".moomoo_OpenD.app.incoming"));
    let _ = std::fs::remove_dir_all(&incoming.0);
    let version = fetch_mac(&incoming.0, progress)?;

    progress("install", None);
    swap(&incoming.0, &app)?;
    Ok(version_of(&app).unwrap_or(version))
}

fn install_win(progress: &dyn Fn(&str, Option<f64>)) -> Result<String, String> {
    let dest = win_dir().ok_or("no LOCALAPPDATA folder")?;
    let programs = dest.parent().ok_or("no Programs folder")?;
    std::fs::create_dir_all(programs).map_err(|e| e.to_string())?;
    let tmp = Gone::fresh(&std::env::temp_dir(), "ph-opend")?;
    let url = resolve(FETCH_WIN.into())?;
    let (name, version) = package(&url, true)?;
    let file = tmp.0.join(name);
    download(&url, &file, progress)?;

    progress("verify", None);
    // Unpacked beside the install so the move in is a rename; removed whatever happens.
    let stage = Gone::fresh(programs, ".moomoo OpenD.incoming")?;
    let mut c = quiet(Command::new(tool("tar")));
    c.arg("-xf").arg(&file).arg("-C").arg(&stage.0);
    run(c, "unpacking").map_err(|_| page("this Windows can't unpack moomoo's archive"))?;
    let layout = |_| page("moomoo's package has an unexpected layout: nothing was installed");
    let gui = only(&stage.0, 3, &|p, k| k.is_dir() && named(p, |n| n.starts_with("moomoo_OpenD-GUI")))
        .map_err(layout)?;
    exe_in(&gui).map_err(layout)?;
    verify_win(&gui).map_err(|e| format!("{e}, and the download was deleted"))?;

    progress("install", None);
    swap(&gui, &dest)?;
    Ok(exe_in(&dest).ok().and_then(|e| version_of(&e)).unwrap_or(version))
}

/// The LaunchAgent that opens OpenD at login, so its window shows for the sign-in.
fn agent_plist(app: &Path) -> String {
    let app = app
        .to_string_lossy()
        .replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;");
    format!(
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n\
         <!DOCTYPE plist PUBLIC \"-//Apple//DTD PLIST 1.0//EN\" \"http://www.apple.com/DTDs/PropertyList-1.0.dtd\">\n\
         <plist version=\"1.0\">\n<dict>\n\
         \t<key>Label</key>\n\t<string>{AGENT}</string>\n\
         \t<key>ProgramArguments</key>\n\t<array>\n\
         \t\t<string>/usr/bin/open</string>\n\t\t<string>-a</string>\n\t\t<string>{app}</string>\n\
         \t</array>\n\
         \t<key>RunAtLoad</key>\n\t<true/>\n\
         </dict>\n</plist>\n"
    )
}

fn autostart_mac(on: bool) -> Result<(), String> {
    let plist = agent_path().ok_or("no home folder")?;
    let mut c = quiet(Command::new(tool("id")));
    c.arg("-u");
    let uid = last_line(&run(c, "id")?.stdout).unwrap_or_default();
    let mut c = quiet(Command::new("/bin/launchctl"));
    c.arg("bootout").arg(format!("gui/{uid}/{AGENT}"));
    let _ = c.output(); // not loaded is fine
    if !on {
        return match std::fs::remove_file(&plist) {
            Err(e) if e.kind() != ErrorKind::NotFound => Err(e.to_string()),
            _ => Ok(()),
        };
    }
    let app = verified()?;
    if let Some(dir) = plist.parent() {
        std::fs::create_dir_all(dir).map_err(|e| e.to_string())?;
    }
    std::fs::write(&plist, agent_plist(&app)).map_err(|e| e.to_string())?;
    let mut c = quiet(Command::new("/bin/launchctl"));
    c.arg("bootstrap").arg(format!("gui/{uid}")).arg(&plist);
    run(c, "launchctl").map(|_| ())
}

#[cfg(windows)]
const RUN_KEY: &str = r"Software\Microsoft\Windows\CurrentVersion\Run";

#[cfg(windows)]
fn autostart_win(on: bool) -> Result<(), String> {
    use winreg::{RegKey, enums::HKEY_CURRENT_USER};
    let (key, _) = RegKey::predef(HKEY_CURRENT_USER)
        .create_subkey(RUN_KEY)
        .map_err(|e| e.to_string())?;
    if on {
        let exe = verified()?;
        key.set_value(RUN_VALUE, &format!("\"{}\"", exe.display()))
            .map_err(|e| e.to_string())
    } else {
        match key.delete_value(RUN_VALUE) {
            Err(e) if e.kind() != ErrorKind::NotFound => Err(e.to_string()),
            _ => Ok(()),
        }
    }
}

#[cfg(not(windows))]
fn autostart_win(_on: bool) -> Result<(), String> {
    Err("Windows only".into())
}

fn autostart() -> bool {
    #[cfg(windows)]
    {
        use winreg::{RegKey, enums::HKEY_CURRENT_USER};
        RegKey::predef(HKEY_CURRENT_USER)
            .open_subkey(RUN_KEY)
            .and_then(|k| k.get_value::<String, _>(RUN_VALUE))
            .is_ok()
    }
    #[cfg(not(windows))]
    {
        agent_path().is_some_and(|p| p.is_file())
    }
}

fn running() -> bool {
    TcpStream::connect_timeout(&SocketAddr::from(([127, 0, 0, 1], API_PORT)), Duration::from_millis(300)).is_ok()
}

fn status_json(path: Option<&Path>, version: Option<&str>, running: bool, autostart: bool) -> String {
    let or_null = |s: Option<String>| s.map_or_else(|| "null".to_owned(), |s| js(&s));
    format!(
        "{{\"installed\":{},\"path\":{},\"version\":{},\"running\":{running},\"autostart\":{autostart}}}",
        path.is_some(),
        or_null(path.map(|p| p.to_string_lossy().into_owned())),
        or_null(version.map(str::to_owned)),
    )
}

fn progress_json(step: &str, pct: Option<f64>) -> String {
    let pct = pct.map_or_else(|| "null".to_owned(), |p| format!("{:.0}", p.clamp(0.0, 100.0)));
    format!("{{\"step\":{},\"pct\":{pct}}}", js(step))
}

async fn blocking<T: Send + 'static>(
    f: impl FnOnce() -> Result<T, String> + Send + 'static,
) -> Result<T, String> {
    tauri::async_runtime::spawn_blocking(f)
        .await
        .map_err(|e| e.to_string())?
}

/// {"installed", "path", "version", "running", "autostart"}; running means OpenD's API
/// answers on 127.0.0.1:11111.
#[tauri::command]
pub async fn opend_status(window: tauri::Window) -> Result<String, String> {
    main_only(window.label())?;
    blocking(|| {
        let path = installed();
        let version = path.as_deref().and_then(version_of);
        Ok(status_json(path.as_deref(), version.as_deref(), running(), autostart()))
    })
    .await
}

/// Downloads OpenD from moomoo, checks its signature and installs it for this user: the
/// installed version. Emits "opend-progress" {"step", "pct"} on the way.
#[tauri::command]
pub async fn opend_install(window: tauri::Window) -> Result<String, String> {
    main_only(window.label())?;
    if BUSY.swap(true, Ordering::SeqCst) {
        return Err("OpenD is already being installed".into());
    }
    let w = window.clone();
    let done = blocking(move || {
        let progress = |step: &str, pct: Option<f64>| {
            let _ = w.emit_str("opend-progress", progress_json(step, pct));
        };
        if cfg!(windows) { install_win(&progress) } else { install_mac(&progress) }
    })
    .await;
    BUSY.store(false, Ordering::SeqCst);
    done
}

/// Opens OpenD's own window, where the owner signs in.
#[tauri::command]
pub async fn opend_open(window: tauri::Window) -> Result<String, String> {
    main_only(window.label())?;
    blocking(|| {
        let path = verified()?;
        if cfg!(windows) {
            let mut c = Command::new(&path);
            if let Some(dir) = path.parent() {
                c.current_dir(dir);
            }
            c.spawn().map_err(|e| format!("couldn't open OpenD: {e}"))?;
        } else {
            let mut c = quiet(Command::new("/usr/bin/open"));
            c.arg("-a").arg(&path);
            run(c, "opening OpenD")?;
        }
        Ok("opened".into())
    })
    .await
}

/// Opens OpenD at login, or stops doing so: a per-user login item, no admin rights.
#[tauri::command]
pub async fn opend_autostart(window: tauri::Window, on: bool) -> Result<String, String> {
    main_only(window.label())?;
    blocking(move || {
        if cfg!(windows) { autostart_win(on) } else { autostart_mac(on) }?;
        Ok(if on { "on" } else { "off" }.into())
    })
    .await
}

/// Opens moomoo's own OpenD download page in the default browser: a fixed address, no input.
#[tauri::command]
pub async fn opend_download_page(window: tauri::Window) -> Result<String, String> {
    main_only(window.label())?;
    blocking(|| {
        if cfg!(windows) {
            // explorer.exe answers 1 even when it opened the page: only a failed start counts.
            let mut c = quiet(Command::new(system_root().join("explorer.exe")));
            c.arg(PAGE)
                .spawn()
                .map_err(|e| format!("couldn't open moomoo's download page: {e}"))?;
        } else {
            let mut c = quiet(Command::new("/usr/bin/open"));
            c.arg(PAGE);
            run(c, "opening moomoo's download page")?;
        }
        Ok("opened".into())
    })
    .await
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_https_on_moomoos_two_hosts_is_followed() {
        let cdn = "https://softwaredownload.futustatic.com/moomoo_OpenD_9.4.5408_Mac.tar.gz";
        assert_eq!(pinned(cdn), Ok(CDN));
        assert_eq!(pinned(FETCH_MAC), Ok("www.moomoo.com"));
        assert_eq!(pinned("https://softwaredownload.futustatic.com:443/x"), Ok(CDN));
        for bad in [
            "http://softwaredownload.futustatic.com/x",
            "https://softwaredownload.futustatic.com.evil.example/x",
            "https://evil.example/softwaredownload.futustatic.com/x",
            "https://user@softwaredownload.futustatic.com/x",
            "https://softwaredownload.futustatic.com@evil.example/x",
            "https://softwaredownload.futustatic.com:8443/x",
            "https://moomoo.com/x",
            "https://softwaredownload.futustatic.com/a b",
            "ftp://www.moomoo.com/x",
            "",
        ] {
            assert!(pinned(bad).is_err(), "{bad}");
        }
        assert_eq!(next_hop(&format!("302 {cdn}")), Ok(cdn.to_string()));
        assert!(next_hop("302 https://evil.example/moomoo_OpenD_1_Mac.tar.gz").is_err());
        assert!(next_hop(&format!("200 {cdn}")).is_err());
        assert!(next_hop("302 ").is_err());
        let refused = "download page: moomoo's site refused the download; get OpenD from moomoo's download page instead";
        assert_eq!(next_hop("302 https://www.moomoo.com/403"), Err(refused.into()));
        assert_eq!(next_hop("302 https://www.moomoo.com/en/403?from=x"), Err(refused.into()));
        assert!(UA.starts_with(&format!("Powerhouse/{} (+https://", env!("CARGO_PKG_VERSION"))));
    }

    #[test]
    fn the_package_name_carries_the_version() {
        let mac = "https://softwaredownload.futustatic.com/moomoo_OpenD_9.4.5408_Mac.tar.gz";
        assert_eq!(
            package(mac, false),
            Ok(("moomoo_OpenD_9.4.5408_Mac.tar.gz".into(), "9.4.5408".into()))
        );
        assert!(package(mac, true).is_err());
        let win = "https://softwaredownload.futustatic.com/moomoo_OpenD_9.4.5408_Windows.7z?x=1";
        assert_eq!(package(win, true).unwrap().1, "9.4.5408");
        assert!(package("https://softwaredownload.futustatic.com/moomoo_OpenD_../x_Mac.tar.gz", false).is_err());
        assert!(package("https://softwaredownload.futustatic.com/other.tar.gz", false).is_err());
        assert_eq!(length("HTTP/1.1 200 OK\r\nContent-Length: 420\r\n\r\n"), Some(420));
        assert_eq!(length("HTTP/2 200\r\ncontent-length: 7\r\n"), Some(7));
        assert_eq!(length("HTTP/2 200\r\n"), None);
    }

    #[test]
    fn only_moomoos_team_and_bundle_id_pass() {
        let ok = "Executable=/x/moomoo_OpenD.app/Contents/MacOS/moomoo_OpenD\n\
                  Identifier=com.moomoo.opend\nFormat=app bundle\nTeamIdentifier=6HE4ZULJ45\n";
        assert_eq!(signer_mac(ok), Ok(()));
        assert!(signer_mac(&ok.replace("6HE4ZULJ45", "ABCDE12345")).is_err());
        assert!(signer_mac(&ok.replace("TeamIdentifier=6HE4ZULJ45", "TeamIdentifier=not set")).is_err());
        assert!(signer_mac(&ok.replace("Identifier=com.moomoo.opend", "Identifier=com.other")).is_err());
        assert!(signer_mac("TeamIdentifier=6HE4ZULJ45X\nIdentifier=com.moomoo.opend\n").is_err());
        assert!(signer_mac("").is_err());

        let subject = "CN=Shenzhen Futu Network Technology Company Limited, O=Shenzhen Futu Network Technology Company Limited, C=CN";
        assert_eq!(signer_win(&format!("Valid|{subject}\r\n")), Ok(()));
        assert_eq!(signer_win(&format!("Valid|{subject}\r\nValid|{subject}\r\n")), Ok(()));
        // Every .exe and .dll must pass, not just one.
        assert!(signer_win(&format!("Valid|{subject}\r\nNotSigned|\r\n")).is_err());
        assert!(signer_win(&format!("Valid|{subject}\r\nValid|CN=Someone Else\r\n")).is_err());
        assert!(signer_win(&format!("NotSigned|{subject}")).is_err());
        assert!(signer_win(&format!("HashMismatch|{subject}")).is_err());
        assert!(signer_win("Valid|CN=Someone Else").is_err());
        assert!(signer_win("").is_err());
    }

    #[test]
    fn the_login_item_opens_the_installed_app_at_login() {
        let plist = agent_plist(Path::new("/Applications/A&B <x>.app"));
        assert!(plist.contains("<string>com.powerhouse.opend</string>"));
        assert!(plist.contains(
            "<string>/usr/bin/open</string>\n\t\t<string>-a</string>\n\t\t<string>/Applications/A&amp;B &lt;x&gt;.app</string>"
        ));
        assert!(plist.contains("<key>RunAtLoad</key>\n\t<true/>"));
        assert!(!plist.contains("A&B"));
    }

    #[test]
    fn status_and_progress_are_json() {
        assert_eq!(
            status_json(Some(Path::new("/A \"b\".app")), Some("9.4"), true, false),
            r#"{"installed":true,"path":"/A \"b\".app","version":"9.4","running":true,"autostart":false}"#
        );
        assert_eq!(
            status_json(None, None, false, false),
            r#"{"installed":false,"path":null,"version":null,"running":false,"autostart":false}"#
        );
        assert_eq!(progress_json("download", Some(41.6)), r#"{"step":"download","pct":42}"#);
        assert_eq!(progress_json("verify", None), r#"{"step":"verify","pct":null}"#);
        let xml = "<?xml version=\"1.0\"?>\n<plist version=\"1.0\">\n<string>9.4.5408</string>\n</plist>\n";
        assert_eq!(plist_string(xml), Some("9.4.5408".into()));
        assert_eq!(plist_string("<string></string>"), None);
    }

    #[test]
    fn an_older_install_is_replaced_only_once_the_new_one_is_in() {
        let base = Gone::fresh(&std::env::temp_dir(), "ph-opend-test").unwrap();
        let (new, dest) = (base.0.join("new"), base.0.join("moomoo OpenD"));
        std::fs::create_dir_all(dest.join("old")).unwrap();
        std::fs::create_dir_all(new.join("gui")).unwrap();
        std::fs::write(new.join("gui").join("OpenD.exe"), "").unwrap();
        swap(&new.join("gui"), &dest).unwrap();
        assert!(dest.join("OpenD.exe").is_file());
        assert!(!dest.join("old").exists());
        assert!(!base.0.join(".moomoo OpenD.old").exists());
        assert_eq!(exe_in(&dest), Ok(dest.join("OpenD.exe")));
        // A missing new one leaves the old one where it was.
        assert!(swap(&base.0.join("absent"), &dest).is_err());
        assert!(dest.join("OpenD.exe").is_file());
        std::fs::write(dest.join("Other.EXE"), "").unwrap();
        assert!(exe_in(&dest).is_err());
        assert!(Gone::fresh(&base.0, "x").unwrap().0.is_dir());
    }

    #[test]
    fn the_one_disk_image_is_found_and_two_are_refused() {
        let base = Gone::fresh(&std::env::temp_dir(), "ph-opend-find").unwrap();
        let deep = base.0.join("a").join("b");
        std::fs::create_dir_all(&deep).unwrap();
        std::fs::write(deep.join("moomoo_OpenD-GUI_1_Mac.dmg"), "").unwrap();
        let dmg = |p: &Path, k: &FileType| k.is_file() && named(p, |n| n.ends_with(".dmg"));
        assert_eq!(only(&base.0, 4, &dmg), Ok(deep.join("moomoo_OpenD-GUI_1_Mac.dmg")));
        assert!(only(&base.0, 2, &dmg).is_err());
        std::fs::write(base.0.join("second.dmg"), "").unwrap();
        assert!(only(&base.0, 4, &dmg).is_err());
    }

    #[cfg(unix)]
    #[test]
    fn a_symlink_is_never_the_one_file() {
        let base = Gone::fresh(&std::env::temp_dir(), "ph-opend-link").unwrap();
        std::fs::write(base.0.join("real"), "").unwrap();
        std::os::unix::fs::symlink(base.0.join("real"), base.0.join("OpenD.dmg")).unwrap();
        std::os::unix::fs::symlink(base.0.join("real"), base.0.join("OpenD.exe")).unwrap();
        let dmg = |p: &Path, k: &FileType| k.is_file() && named(p, |n| n.ends_with(".dmg"));
        assert!(only(&base.0, 1, &dmg).is_err());
        assert!(exe_in(&base.0).is_err());
    }

    #[test]
    fn opend_is_looked_for_in_the_usual_places() {
        let found = places();
        if cfg!(windows) {
            assert!(found.iter().all(|p| p.ends_with("moomoo OpenD") || p.ends_with("moomoo_OpenD")));
        } else {
            assert_eq!(found.last(), Some(&PathBuf::from("/Applications/moomoo_OpenD.app")));
            if let Some(app) = mac_app() {
                assert_eq!(found.first(), Some(&app));
            }
        }
    }

    /// Live, run by hand: moomoo's real Mac link is resolved, downloaded, unpacked and checked
    /// against the pins in a temp folder, then everything is deleted. Installs nothing.
    /// `cargo test -- --ignored live_download_verifies`
    #[cfg(target_os = "macos")]
    #[test]
    #[ignore]
    fn live_download_verifies() {
        let tmp = Gone::fresh(&std::env::temp_dir(), "ph-opend-live").unwrap();
        let app = tmp.0.join("moomoo_OpenD.app");
        let version = fetch_mac(&app, &|_, _| {}).unwrap();
        assert!(!version.is_empty());
        assert_eq!(verify_mac(&app), Ok(()));
        drop(tmp);
        assert!(!app.exists());
    }
}
