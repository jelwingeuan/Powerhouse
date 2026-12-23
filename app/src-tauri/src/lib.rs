mod chrome;
mod flyout;
mod opend;
mod plans;
mod risk;
mod tray;

use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::time::Duration;
use tauri::{AppHandle, Emitter, Manager};

const API_PORT: u16 = 47821;

/// PH_DATA_DIR, else /Library/Application Support/Powerhouse on Mac and
/// %ProgramData%\Powerhouse on Windows, as phd uses.
fn data_dir() -> PathBuf {
    if let Some(dir) = std::env::var_os("PH_DATA_DIR") {
        return dir.into();
    }
    let base = if cfg!(windows) {
        PathBuf::from(std::env::var_os("ProgramData").unwrap_or_else(|| r"C:\ProgramData".into()))
    } else {
        PathBuf::from("/Library/Application Support")
    };
    base.join("Powerhouse")
}

/// (token, port) for the core's loopback API. The token is re-read on every call,
/// since the core writes a new one each time it starts.
/// No data dir at all means the service was never installed, which is not an outage.
#[tauri::command]
fn core_link() -> Result<(String, u16), String> {
    let token = token_in(&data_dir())?;
    let port = std::env::var("PH_API_PORT")
        .ok()
        .and_then(|p| p.parse().ok())
        .unwrap_or(API_PORT);
    Ok((token, port))
}

fn token_in(dir: &Path) -> Result<String, String> {
    if !dir.is_dir() {
        return Err(NOT_INSTALLED.into());
    }
    std::fs::read_to_string(dir.join("state").join("app.token"))
        .map(|t| t.trim().to_owned())
        .map_err(|e| format!("no core token: {e}"))
}

/// core_link's reason when the data dir doesn't exist; the app and tray say how to install.
const NOT_INSTALLED: &str = "not installed";

const NOT_REACHABLE: &str = "core not reachable";
const NO_ANSWER: &str = "no answer from the core";

/// A plain reason for a refused write.
fn reason(status: u16) -> String {
    match status {
        404 => "not found, already cleared?".into(),
        409 => "not an open P0 or P1 alert".into(),
        401 | 403 => "the core refused the app's key".into(),
        _ => format!("the core answered {status}"),
    }
}

/// One request to the core's loopback API, from here, so no webview origin or CORS is
/// involved. No HTTP crate: one request on a closed connection, waiting up to `wait` seconds
/// for the answer; returns (status, body).
fn exchange(port: u16, request: &str, wait: u64) -> Result<(u16, Vec<u8>), String> {
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    let mut s = TcpStream::connect_timeout(&addr, Duration::from_secs(2))
        .map_err(|_| NOT_REACHABLE.to_string())?;
    let _ = s.set_read_timeout(Some(Duration::from_secs(wait)));
    let mut answer = Vec::new();
    s.write_all(request.as_bytes())
        .and_then(|_| s.read_to_end(&mut answer))
        .map_err(|_| NO_ANSWER.to_string())?;
    // "HTTP/1.1 200 OK"
    let status: u16 = answer
        .get(9..12)
        .and_then(|c| std::str::from_utf8(c).ok()?.parse().ok())
        .ok_or(NO_ANSWER)?;
    let body = match answer.windows(4).position(|w| w == b"\r\n\r\n") {
        Some(end) => answer.split_off(end + 4),
        None => Vec::new(),
    };
    Ok((status, body))
}

/// One JSON POST: (status, body).
fn send(port: u16, token: &str, path: &str, body: &str, wait: u64) -> Result<(u16, Vec<u8>), String> {
    let request = format!(
        "POST {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAuthorization: Bearer {token}\r\n\
         Content-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
        body.len()
    );
    exchange(port, &request, wait)
}

/// One JSON POST; only the status is read.
fn post_to(port: u16, token: &str, path: &str, body: &str) -> Result<(), String> {
    match send(port, token, path, body, 5)?.0 {
        200..300 => Ok(()),
        status => Err(reason(status)),
    }
}

fn post(path: &str, body: &str) -> Result<(), String> {
    let (token, port) = core_link().map_err(|_| NOT_REACHABLE.to_string())?;
    post_to(port, &token, path, body)
}

/// The core's own reason from an {"error": "..."} answer (aiohttp writes ASCII JSON).
fn said(body: &[u8]) -> Option<String> {
    let text = std::str::from_utf8(body).ok()?;
    let rest = &text[text.find(r#""error": ""#)? + 10..];
    let (mut out, mut esc) = (String::new(), false);
    for c in rest.chars() {
        match (esc, c) {
            (false, '\\') => esc = true,
            (false, '"') => return Some(out),
            (_, c) => {
                out.push(c);
                esc = false;
            }
        }
    }
    None
}

/// One journal write the owner typed (a copy stamp, a fill, a skip, the end-of-day
/// answers): the core's own reason when it refuses.
fn write_to(port: u16, token: &str, path: &str, body: &str) -> Result<(), String> {
    match send(port, token, path, body, 5)? {
        (200..300, _) => Ok(()),
        (status @ (401 | 403), _) => Err(reason(status)),
        (status, b) => Err(said(&b).unwrap_or_else(|| format!("the core answered {status}"))),
    }
}

async fn write(path: Result<String, String>, body: Result<String, String>) -> Result<(), String> {
    let (path, body) = (path?, body?);
    tauri::async_runtime::spawn_blocking(move || {
        let (token, port) = core_link().map_err(|_| NOT_REACHABLE.to_string())?;
        write_to(port, &token, &path, &body)
    })
    .await
    .map_err(|e| e.to_string())?
}

/// /plan/{id}/{what} for a plan id as the core takes it: no space, slash or dot segment.
fn plan_path(plan: &str, what: &str) -> Result<String, String> {
    let ok = plan.len() <= 40
        && plan.starts_with(|c: char| c.is_ascii_alphanumeric())
        && plan
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || "._-".contains(c));
    if ok {
        Ok(format!("/plan/{plan}/{what}"))
    } else {
        Err(format!("{plan} is not a plan id"))
    }
}

/// A JSON string.
fn js(s: &str) -> String {
    let mut out = String::from("\"");
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

/// A JSON number, or a plain reason.
fn num(what: &str, v: f64) -> Result<String, String> {
    if v.is_finite() && v > 0.0 {
        Ok(v.to_string())
    } else {
        Err(format!("{what} must be a number above 0"))
    }
}

/// A JSON object of the fields that have a value.
fn object(fields: &[(&str, Option<String>)]) -> String {
    let set: Vec<String> = fields
        .iter()
        .filter_map(|(k, v)| v.as_ref().map(|v| format!("{}:{v}", js(k))))
        .collect();
    format!("{{{}}}", set.join(","))
}

fn fill_body(
    kind: &str,
    side: &str,
    qty: f64,
    price: f64,
    ts: &str,
    fees: Option<f64>,
) -> Result<String, String> {
    if !["entry", "exit"].contains(&kind) {
        return Err(format!("{kind} is not an entry or an exit"));
    }
    let fees = match fees {
        Some(f) if !(f.is_finite() && f >= 0.0) => return Err("fees must be 0 or more".into()),
        f => f.map(|f| f.to_string()),
    };
    Ok(object(&[
        ("kind", Some(js(kind))),
        ("side", Some(js(side))),
        ("qty", Some(num("quantity", qty)?)),
        ("price", Some(num("price", price)?)),
        ("ts", Some(js(ts))),
        ("fees", fees),
    ]))
}

fn eod_body(
    day: &str,
    entered: &[(String, String)],
    what: Option<String>,
    why: Option<String>,
    feel: Option<String>,
) -> String {
    let entered: Vec<String> = entered
        .iter()
        .map(|(plan, v)| format!("{}:{}", js(plan), js(v)))
        .collect();
    object(&[
        ("day", Some(js(day))),
        ("entered", Some(format!("{{{}}}", entered.join(",")))),
        ("what", what.map(|s| js(&s))),
        ("why", why.map(|s| js(&s))),
        ("feel", feel.map(|s| js(&s))),
    ])
}

/// Stamps a plan as copied: copying is not taking it; 16:15 asks "Did you enter it?".
#[tauri::command]
async fn core_copy(plan: String) -> Result<(), String> {
    write(plan_path(&plan, "copy"), Ok("{}".into())).await
}

/// One fill the owner typed after acting in their own broker.
#[tauri::command]
async fn core_took_it(
    plan: String,
    kind: String,
    side: String,
    qty: f64,
    price: f64,
    ts: String,
    fees: Option<f64>,
) -> Result<(), String> {
    write(
        plan_path(&plan, "took-it"),
        fill_body(&kind, &side, qty, price, &ts, fees),
    )
    .await
}

#[tauri::command]
async fn core_skip(plan: String, reason: Option<String>) -> Result<(), String> {
    write(
        plan_path(&plan, "skip"),
        Ok(object(&[("reason", reason.map(|r| js(&r)))])),
    )
    .await
}

/// The end-of-day sheet's answers, the label of record; the core checks the values.
#[tauri::command]
async fn core_eod(
    day: String,
    entered: Vec<(String, String)>,
    what: Option<String>,
    why: Option<String>,
    feel: Option<String>,
) -> Result<(), String> {
    write(
        Ok("/eod".into()),
        Ok(eod_body(&day, &entered, what, why, feel)),
    )
    .await
}

/// One Time Machine run of a plan from its fired trigger: the view's JSON body after the run
/// (a refusal included), else the core's reason. It reads your tape and replays 10,000
/// times, so it may take a while.
fn replay_at(port: u16, token: &str, plan: &str) -> Result<String, String> {
    plan_path(plan, "")?; // the same id check
    match send(port, token, &format!("/timemachine/{plan}"), "{}", 60)? {
        (200, body) => String::from_utf8(body).map_err(|_| NO_ANSWER.to_string()),
        (status @ (401 | 403), _) => Err(reason(status)),
        (status, b) => Err(said(&b).unwrap_or_else(|| format!("the core answered {status}"))),
    }
}

#[tauri::command]
async fn core_timemachine(plan: String) -> Result<String, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let (token, port) = core_link().map_err(|_| NOT_REACHABLE.to_string())?;
        replay_at(port, &token, &plan)
    })
    .await
    .map_err(|e| e.to_string())?
}

/// One GET of an analysis view, a record (/record/{ref}), the journal list, a practice replay
/// (/replay/{symbol}[/{day}?until=HH:MM]) or the practice list (/practice): the JSON body
/// on 200, else a plain reason. Reads only.
fn get_from(port: u16, token: &str, path: &str) -> Result<String, String> {
    // Visible ASCII only: a space, CR or LF could add a second request that inherits the token.
    let allowed = path.starts_with("/analysis/")
        || path.starts_with("/record/")
        || path.starts_with("/replay/")
        || path == "/journal"
        || path == "/practice";
    // No dot segments either: /record/../today must not reach another route.
    let dots = path
        .split('/')
        .any(|seg| seg == ".." || seg == "." || seg.contains("%2e") || seg.contains("%2E"));
    if !allowed || dots || !path.bytes().all(|b| b.is_ascii_graphic()) {
        return Err(format!("{path} is not an analysis view or record"));
    }
    let request = format!(
        "GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAuthorization: Bearer {token}\r\n\
         Accept: application/json\r\nConnection: close\r\n\r\n"
    );
    match exchange(port, &request, 5)? {
        (200, body) => String::from_utf8(body).map_err(|_| NO_ANSWER.to_string()),
        (404, _) => Err("not found".into()),
        (status, _) => Err(reason(status)),
    }
}

#[tauri::command]
async fn core_get(path: String) -> Result<String, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let (token, port) = core_link().map_err(|_| NOT_REACHABLE.to_string())?;
        get_from(port, &token, &path)
    })
    .await
    .map_err(|e| e.to_string())?
}

/// A practice write: /practice (start), /practice/{session}/fill or
/// /practice/fill/{id}/correct, nothing else. Its rows are about a replay of a past session
/// and are sent nowhere; the core checks the body.
fn practice_path(path: &str) -> Result<(), String> {
    let digits = |s: &str| !s.is_empty() && s.len() <= 18 && s.bytes().all(|b| b.is_ascii_digit());
    let seg: Vec<&str> = path.split('/').collect();
    let ok = match seg.as_slice() {
        ["", "practice"] => true,
        ["", "practice", id, "fill"] => digits(id),
        ["", "practice", "fill", id, "correct"] => digits(id),
        _ => false,
    };
    if ok {
        Ok(())
    } else {
        Err(format!("{path} is not a practice path"))
    }
}

/// One practice write: the core's JSON answer, else its reason.
fn practice_to(port: u16, token: &str, path: &str, body: &str) -> Result<String, String> {
    practice_path(path)?;
    match send(port, token, path, body, 5)? {
        (200, b) => String::from_utf8(b).map_err(|_| NO_ANSWER.to_string()),
        (status @ (401 | 403), _) => Err(reason(status)),
        (status, b) => Err(said(&b).unwrap_or_else(|| format!("the core answered {status}"))),
    }
}

#[tauri::command]
async fn core_practice(path: String, body: String) -> Result<String, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let (token, port) = core_link().map_err(|_| NOT_REACHABLE.to_string())?;
        practice_to(port, &token, &path, &body)
    })
    .await
    .map_err(|e| e.to_string())?
}

/// Only ever safer: a pause added, or FULL_STOP. Re-arm lives in the re-arm sheet.
fn safer(to: &str) -> Result<(), String> {
    if !["PAUSE_ALERTS", "PAUSE_LLM", "FULL_STOP"].contains(&to) {
        return Err(format!("{to} is not a safer mode"));
    }
    post("/mode/safer", &format!(r#"{{"to":"{to}"}}"#))
}

/// Acknowledges outbox row `id`, as a phone ack does; the core cancels Pushover's retries.
#[tauri::command]
async fn core_ack(id: u64) -> Result<(), String> {
    tauri::async_runtime::spawn_blocking(move || post(&format!("/ack/{id}"), "{}"))
        .await
        .map_err(|e| e.to_string())?
}

/// POST /alert/{id}/rate {"rating": "useful" | "noise"}: the owner's rating of a P1 or P2 alert.
fn rate_request(id: u64, rating: &str) -> Result<(String, String), String> {
    if !["useful", "noise"].contains(&rating) {
        return Err(format!("{rating} is not Useful or Noise"));
    }
    Ok((
        format!("/alert/{id}/rate"),
        object(&[("rating", Some(js(rating)))]),
    ))
}

/// Rates outbox row `id` Useful or Noise; the core keeps it per watcher for the Sunday review.
#[tauri::command]
async fn core_rate(id: u64, rating: String) -> Result<(), String> {
    let (path, body) = rate_request(id, &rating)?;
    write(Ok(path), Ok(body)).await
}

#[tauri::command]
async fn core_safer(to: String) -> Result<(), String> {
    tauri::async_runtime::spawn_blocking(move || safer(&to))
        .await
        .map_err(|e| e.to_string())?
}

/// Full Stop from the tray menu, off the main thread. A failure is never silent: the
/// main window opens and says why.
fn full_stop(app: &AppHandle) {
    let app = app.clone();
    std::thread::spawn(move || {
        if let Err(why) = safer("FULL_STOP") {
            open_main(app.clone());
            let _ = app.emit("core-error", format!("Full Stop failed: {why}"));
        }
    });
}

/// Only the main window may run what changes this computer: the flyout can call every app command too.
fn main_only(label: &str) -> Result<(), String> {
    if label == "main" {
        Ok(())
    } else {
        Err("do this from the main window".into())
    }
}

/// %SystemRoot%, the Windows folder.
fn system_root() -> PathBuf {
    let root = std::env::var_os("SystemRoot").filter(|r| !r.is_empty());
    PathBuf::from(root.unwrap_or_else(|| r"C:\Windows".into()))
}

/// Windows PowerShell from the system's own folder, never one found on PATH.
fn powershell() -> PathBuf {
    system_root()
        .join("System32")
        .join("WindowsPowerShell")
        .join("v1.0")
        .join("powershell.exe")
}

/// ph beside the app's own binary, as the bundle lays it out (Contents/MacOS, or beside app.exe).
fn ph_beside(exe: &Path) -> Result<PathBuf, String> {
    let ph = exe.with_file_name(format!("ph{}", std::env::consts::EXE_SUFFIX));
    if ph.is_file() {
        Ok(ph)
    } else {
        Err("ph isn't beside the app: use the packaged app".into())
    }
}

/// Whether the installed service is another build than this app's: a DMG update replaces the
/// app and leaves the service. Compares phd, which ph install copies as it is and which names
/// its version. A missing file (no service yet, a dev build) is not stale.
fn stale(shipped: &Path, installed: &Path) -> bool {
    matches!((std::fs::read(shipped), std::fs::read(installed)), (Ok(a), Ok(b)) if a != b)
}

fn service_is_stale() -> bool {
    let phd = format!("phd{}", std::env::consts::EXE_SUFFIX);
    std::env::current_exe()
        .is_ok_and(|exe| stale(&exe.with_file_name(&phd), &data_dir().join("bin").join(&phd)))
}

/// True when the background service is another version than this app: Today offers the update.
#[tauri::command]
async fn service_stale() -> bool {
    tauri::async_runtime::spawn_blocking(service_is_stale)
        .await
        .unwrap_or(false)
}

/// What ph runs behind the admin prompt: fixed words, never a path or a typed value, and
/// what to say when it prints nothing.
#[derive(Clone, Copy)]
struct Job {
    args: &'static str,
    done: &'static str,
}

const INSTALL: Job = Job { args: "install", done: "installed" };
const GRANT_MOOMOO: Job = Job { args: "exception grant moomoo", done: "granted" };

/// `ph <job>` behind the system's own admin prompt. The path goes in as an argument
/// (osascript's argv) or an environment variable (PowerShell), never into the script.
/// `update` (Mac) runs ph install first, in the same prompt: the service is another version.
fn elevate(ph: &Path, job: Job, windows: bool, update: bool) -> std::process::Command {
    if windows {
        let mut c = std::process::Command::new(powershell());
        c.args([
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            &format!(
                "$p = Start-Process -FilePath $env:PH_EXE -ArgumentList '{}' -Verb RunAs -Wait -PassThru; exit $p.ExitCode",
                job.args
            ),
        ])
        .env("PH_EXE", ph);
        c
    } else {
        // A job can work on an old service that then can't use it, so a stale one is updated
        // first; the fallback covers one that doesn't know the job.
        let script = if job.args == INSTALL.args {
            format!("set ph to quoted form of item 1 of argv\ndo shell script ph & \" {}\" with administrator privileges", job.args)
        } else if update {
            format!(
                "set ph to quoted form of item 1 of argv\ndo shell script ph & \" install && \" & ph & \" {a}\" with administrator privileges",
                a = job.args
            )
        } else {
            format!(
                "set ph to quoted form of item 1 of argv\ndo shell script ph & \" {a} || (\" & ph & \" install && \" & ph & \" {a})\" with administrator privileges",
                a = job.args
            )
        };
        let mut c = std::process::Command::new("/usr/bin/osascript");
        c.args(["-e", "on run argv", "-e", &script, "-e", "end run"]).arg(ph);
        c
    }
}

fn last_line(out: &[u8]) -> Option<String> {
    String::from_utf8_lossy(out)
        .lines()
        .map(str::trim)
        .rfind(|l| !l.is_empty())
        .map(str::to_owned)
}

/// The run's last output line, or a plain reason; a dismissed password or UAC prompt is "cancelled".
fn outcome(ok: bool, stdout: &[u8], stderr: &[u8], job: Job) -> Result<String, String> {
    if ok {
        return Ok(last_line(stdout).unwrap_or_else(|| job.done.into()));
    }
    let err = String::from_utf8_lossy(stderr);
    if err.contains("(-128)")
        || err.contains("User canceled")
        || err.contains("canceled by the user")
    {
        return Err("cancelled".into());
    }
    Err(last_line(stderr)
        .or_else(|| last_line(stdout))
        .unwrap_or_else(|| format!("ph {} failed", job.args)))
}

/// `ph <job>` from the main window, after the system's admin prompt.
async fn elevated(window: tauri::Window, job: Job) -> Result<String, String> {
    main_only(window.label())?;
    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    let ph = ph_beside(&exe)?;
    tauri::async_runtime::spawn_blocking(move || {
        let mut cmd = elevate(&ph, job, cfg!(windows), service_is_stale());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW: no console flashes up
        }
        let out = cmd
            .output()
            .map_err(|e| format!("couldn't ask for admin rights: {e}"))?;
        outcome(out.status.success(), &out.stdout, &out.stderr, job)
    })
    .await
    .map_err(|e| e.to_string())?
}

/// Sets up the background service with `ph install`, after the system's admin prompt.
/// Blocking: the first run downloads Python packages.
#[tauri::command]
async fn install_service(window: tauri::Window) -> Result<String, String> {
    elevated(window, INSTALL).await
}

/// Grants the moomoo exception (`ph exception grant moomoo`) behind one admin prompt, so the
/// core may read quotes from the owner's own OpenD.
#[tauri::command]
async fn grant_moomoo(window: tauri::Window) -> Result<String, String> {
    elevated(window, GRANT_MOOMOO).await
}

#[tauri::command]
fn open_main(app: AppHandle) {
    if let Some(f) = app.get_webview_window(flyout::LABEL) {
        let _ = f.hide();
    }
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.unminimize();
        let _ = w.show();
        let _ = w.set_focus();
        let _ = w.emit("shown", true); // useVisible: the quiet-day drawing may run again
    }
}

/// Quits the app only: the core and phd keep running, so alerts, Pushover and
/// Healthchecks carry on.
#[tauri::command]
fn quit(app: AppHandle) {
    app.exit(0);
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .setup(|app| {
            // The main window is made here, so it is transparent only where a material applies.
            if let Some(main) = app.config().app.windows.iter().find(|w| w.label == "main") {
                chrome::main_window(app.handle(), main)?;
            }
            flyout::create(app.handle())?;
            Ok(tray::build(app.handle())?)
        })
        .on_window_event(|window, event| match event {
            // Closing hides the window, so the ring and tray icon stay.
            tauri::WindowEvent::CloseRequested { api, .. } => {
                api.prevent_close();
                let _ = window.hide();
                let _ = window.emit("shown", false); // WebView2 may not flip document.hidden
            }
            tauri::WindowEvent::Focused(false) if window.label() == flyout::LABEL => {
                flyout::blurred(window)
            }
            _ => {}
        })
        .invoke_handler(tauri::generate_handler![
            core_link,
            core_get,
            core_ack,
            core_safer,
            core_rate,
            core_copy,
            core_took_it,
            core_skip,
            core_eod,
            core_timemachine,
            core_practice,
            install_service,
            service_stale,
            grant_moomoo,
            opend::opend_status,
            opend::opend_install,
            opend::opend_open,
            opend::opend_autostart,
            opend::opend_download_page,
            plans::plan_read,
            plans::plan_save,
            plans::plan_remove,
            risk::risk_read,
            risk::risk_save,
            open_main,
            quit,
            tray::tray_update
        ])
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(|_app, event| match event {
            // The Dock icon brings the main window back.
            #[cfg(target_os = "macos")]
            tauri::RunEvent::Reopen { .. } => open_main(_app.clone()),
            _ => {}
        });
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::net::TcpListener;

    fn serve(answer: &'static str) -> (u16, std::thread::JoinHandle<String>) {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = listener.local_addr().unwrap().port();
        let core = std::thread::spawn(move || {
            let (mut s, _) = listener.accept().unwrap();
            let mut got = [0u8; 1024];
            let n = s.read(&mut got).unwrap();
            s.write_all(answer.as_bytes()).unwrap();
            String::from_utf8_lossy(&got[..n]).into_owned()
        });
        (port, core)
    }

    #[test]
    fn no_data_dir_is_not_installed_but_a_missing_token_is_an_outage() {
        let dir = std::env::temp_dir().join(format!("ph-link-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(token_in(&dir), Err(NOT_INSTALLED.to_string()));
        std::fs::create_dir_all(dir.join("state")).unwrap();
        let missing = token_in(&dir).unwrap_err();
        assert!(missing.starts_with("no core token"), "{missing}");
        std::fs::write(dir.join("state").join("app.token"), "tok\n").unwrap();
        assert_eq!(token_in(&dir), Ok("tok".to_string()));
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn only_the_main_window_finds_ph_beside_the_app() {
        assert_eq!(main_only("main"), Ok(()));
        assert_eq!(main_only("flyout"), Err("do this from the main window".into()));
        let dir = std::env::temp_dir().join(format!("ph-beside-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let exe = dir.join("app");
        let ph = dir.join(format!("ph{}", std::env::consts::EXE_SUFFIX));
        let _ = std::fs::remove_file(&ph);
        assert!(
            ph_beside(&exe)
                .unwrap_err()
                .contains("ph isn't beside the app")
        );
        std::fs::write(&ph, "").unwrap();
        assert_eq!(ph_beside(&exe), Ok(ph));
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn the_ph_path_goes_in_as_an_argument_never_into_the_script() {
        let ph = Path::new("/Applications/Power house.app/Contents/MacOS/ph");
        let mac = elevate(ph, INSTALL, false, false);
        assert_eq!(mac.get_program(), "/usr/bin/osascript");
        let args: Vec<_> = mac.get_args().collect();
        assert_eq!(args.len(), 7);
        assert_eq!(args[6], ph.as_os_str());
        assert!(
            args[..6]
                .iter()
                .all(|a| !a.to_string_lossy().contains("Power house"))
        );
        assert!(
            args[3]
                .to_string_lossy()
                .contains("with administrator privileges")
        );
        let win = elevate(Path::new(r"C:\Program Files\Powerhouse\ph.exe"), INSTALL, true, false);
        assert_eq!(win.get_program(), powershell().as_os_str());
        assert!(win.get_program().to_string_lossy().ends_with("powershell.exe"));
        assert!(
            win.get_args()
                .all(|a| !a.to_string_lossy().contains("Program Files"))
        );
        assert!(
            win.get_args()
                .any(|a| a.to_string_lossy().contains("-Verb RunAs"))
        );
        let env: Vec<_> = win.get_envs().collect();
        assert_eq!(
            env,
            [(
                std::ffi::OsStr::new("PH_EXE"),
                Some(std::ffi::OsStr::new(r"C:\Program Files\Powerhouse\ph.exe"))
            )]
        );
    }

    #[test]
    fn a_stale_service_is_updated_before_the_grant() {
        let dir = std::env::temp_dir().join(format!("ph-stale-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let (app, service) = (dir.join("app-phd"), dir.join("service-phd"));
        std::fs::write(&app, "phd 2").unwrap();
        assert!(!stale(&app, &service)); // no service yet
        std::fs::write(&service, "phd 1").unwrap();
        assert!(stale(&app, &service));
        std::fs::copy(&app, &service).unwrap();
        assert!(!stale(&app, &service));
        std::fs::remove_dir_all(&dir).unwrap();

        let mac = elevate(Path::new("/x/ph"), GRANT_MOOMOO, false, true);
        assert!(mac.get_args().any(|a| a.to_string_lossy().ends_with(
            "do shell script ph & \" install && \" & ph & \" exception grant moomoo\" with administrator privileges"
        )));
    }

    #[test]
    fn the_moomoo_grant_takes_the_same_admin_prompt_with_fixed_words() {
        let ph = Path::new("/Applications/Power house.app/Contents/MacOS/ph");
        let mac = elevate(ph, GRANT_MOOMOO, false, false);
        let args: Vec<_> = mac.get_args().collect();
        assert_eq!(args.len(), 7);
        assert_eq!(args[6], ph.as_os_str());
        assert_eq!(
            args[3],
            "set ph to quoted form of item 1 of argv\ndo shell script ph & \" exception grant moomoo || (\" & ph & \" install && \" & ph & \" exception grant moomoo)\" with administrator privileges"
        );
        let win = elevate(Path::new(r"C:\Program Files\Powerhouse\ph.exe"), GRANT_MOOMOO, true, false);
        assert!(win.get_args().any(|a| a
            == "$p = Start-Process -FilePath $env:PH_EXE -ArgumentList 'exception grant moomoo' -Verb RunAs -Wait -PassThru; exit $p.ExitCode"));
        assert!(win.get_args().all(|a| !a.to_string_lossy().contains("Program Files")));
        assert_eq!(outcome(true, b"", b"", GRANT_MOOMOO), Ok("granted".into()));
        assert_eq!(
            outcome(true, b"exception moomoo granted\n", b"", GRANT_MOOMOO),
            Ok("exception moomoo granted".into())
        );
        let cancel = b"0:83: execution error: User canceled. (-128)\n";
        assert_eq!(outcome(false, b"", cancel, GRANT_MOOMOO), Err("cancelled".into()));
        assert_eq!(
            outcome(false, b"", b"", GRANT_MOOMOO),
            Err("ph exception grant moomoo failed".into())
        );
    }

    #[test]
    fn the_outcome_is_the_last_line_or_a_plain_reason_and_a_dismissed_prompt_is_cancelled() {
        assert_eq!(
            outcome(true, b"a\nService running.\n\n", b"", INSTALL),
            Ok("Service running.".into())
        );
        assert_eq!(outcome(true, b"", b"", INSTALL), Ok("installed".into()));
        let mac = b"0:83: execution error: User canceled. (-128)\n";
        assert_eq!(outcome(false, b"", mac, INSTALL), Err("cancelled".into()));
        let win = b"Start-Process : This command cannot be run due to the error: The operation was canceled by the user.\n";
        assert_eq!(outcome(false, b"", win, INSTALL), Err("cancelled".into()));
        assert_eq!(
            outcome(false, b"", b"no heartbeat in 60 s\n", INSTALL),
            Err("no heartbeat in 60 s".into())
        );
        assert_eq!(outcome(false, b"", b"", INSTALL), Err("ph install failed".into()));
    }

    #[test]
    fn a_write_carries_the_token_as_json_and_a_refusal_says_why() {
        let (port, core) = serve("HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n");
        assert_eq!(post_to(port, "t0k", "/ack/5", "{}"), Ok(()));
        let req = core.join().unwrap();
        assert!(req.starts_with("POST /ack/5 HTTP/1.1\r\n"), "{req}");
        assert!(req.contains("Authorization: Bearer t0k\r\n"));
        assert!(req.contains("Content-Type: application/json\r\n"));
        assert!(req.ends_with("\r\n\r\n{}"));

        let (port, core) = serve("HTTP/1.1 409 Conflict\r\n\r\n");
        assert_eq!(
            post_to(port, "t0k", "/ack/5", "{}"),
            Err("not an open P0 or P1 alert".into())
        );
        core.join().unwrap(); // the listener is gone: nothing answers there now
        assert_eq!(
            post_to(port, "t0k", "/ack/5", "{}"),
            Err(NOT_REACHABLE.into())
        );
        assert!(safer("RUN").is_err());
    }

    #[test]
    fn a_rating_is_useful_or_noise_on_one_alert() {
        assert_eq!(
            rate_request(7, "useful"),
            Ok(("/alert/7/rate".into(), r#"{"rating":"useful"}"#.into()))
        );
        assert_eq!(
            rate_request(7, "noise"),
            Ok(("/alert/7/rate".into(), r#"{"rating":"noise"}"#.into()))
        );
        assert!(rate_request(7, "Useful\"").is_err());
        let (port, core) = serve("HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n");
        assert_eq!(
            write_to(port, "t0k", "/alert/7/rate", r#"{"rating":"noise"}"#),
            Ok(())
        );
        let req = core.join().unwrap();
        assert!(req.starts_with("POST /alert/7/rate HTTP/1.1\r\n"), "{req}");
        assert!(req.ends_with(r#"{"rating":"noise"}"#));
    }

    #[test]
    fn a_read_gets_an_analysis_view_with_the_token_and_no_origin() {
        let (port, core) =
            serve("HTTP/1.1 200 OK\r\nContent-Length: 18\r\n\r\n{\"view\":\"posture\"}");
        assert_eq!(
            get_from(port, "t0k", "/analysis/posture"),
            Ok(r#"{"view":"posture"}"#.into())
        );
        let req = core.join().unwrap();
        assert!(
            req.starts_with("GET /analysis/posture HTTP/1.1\r\n"),
            "{req}"
        );
        assert!(req.contains("Authorization: Bearer t0k\r\n"));
        assert!(!req.to_lowercase().contains("origin"));
        assert!(req.ends_with("\r\n\r\n"));
        assert!(get_from(port, "t0k", "/analysis/x HTTP/1.1\r\nX-Smuggled: 1").is_err());

        let (port, core) = serve("HTTP/1.1 401 Unauthorized\r\n\r\n");
        assert_eq!(
            get_from(port, "t0k", "/analysis/posture"),
            Err("the core refused the app's key".into())
        );
        core.join().unwrap();
        assert_eq!(
            get_from(port, "t0k", "/analysis/posture"),
            Err(NOT_REACHABLE.into())
        );
        assert_eq!(
            get_from(port, "t0k", "/record/J-1"),
            Err(NOT_REACHABLE.into())
        );
        // Reads only: nothing outside /analysis/ and /record/ goes out.
        assert_eq!(
            get_from(port, "t0k", "/today"),
            Err("/today is not an analysis view or record".into())
        );
        assert!(get_from(port, "t0k", "/record/J-1 HTTP/1.1\r\nX-Smuggled: 1").is_err());
        assert!(get_from(port, "t0k", "/record/../today").is_err());
        assert!(get_from(port, "t0k", "/analysis/%2e%2e/today").is_err());
        assert_eq!(get_from(port, "t0k", "/journal"), Err(NOT_REACHABLE.into()));
        assert!(
            get_from(port, "t0k", "/journalx")
                .unwrap_err()
                .contains("not an analysis view")
        );
    }

    #[test]
    fn the_owners_writes_go_as_json_and_a_refusal_carries_the_cores_reason() {
        let (port, core) = serve("HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n");
        let body = fill_body(
            "entry",
            "LONG",
            120.0,
            141.5,
            "2026-12-08T15:42:00.000Z",
            None,
        )
        .unwrap();
        let path = plan_path("P-0142", "took-it").unwrap();
        assert_eq!(write_to(port, "t0k", &path, &body), Ok(()));
        let req = core.join().unwrap();
        assert!(
            req.starts_with("POST /plan/P-0142/took-it HTTP/1.1\r\n"),
            "{req}"
        );
        assert!(req.contains("Authorization: Bearer t0k\r\n"));
        assert!(req.contains("Content-Type: application/json\r\n"));
        assert!(!req.to_lowercase().contains("origin"));
        assert!(req.ends_with(
            r#"{"kind":"entry","side":"LONG","qty":120,"price":141.5,"ts":"2026-12-08T15:42:00.000Z"}"#
        ));

        let (port, core) = serve(
            "HTTP/1.1 400 Bad Request\r\n\r\n{\"error\": \"side does not match your plan, which is \\\"SHORT\\\".\"}",
        );
        assert_eq!(
            write_to(port, "t0k", "/plan/P-1/took-it", "{}"),
            Err(r#"side does not match your plan, which is "SHORT"."#.into())
        );
        core.join().unwrap();
        let (port, core) = serve("HTTP/1.1 500 Internal Server Error\r\n\r\n");
        assert_eq!(
            write_to(port, "t0k", "/eod", "{}"),
            Err("the core answered 500".into())
        );
        core.join().unwrap();
        assert_eq!(
            write_to(port, "t0k", "/eod", "{}"),
            Err(NOT_REACHABLE.into())
        );
    }

    #[test]
    fn a_time_machine_run_posts_an_empty_body_and_answers_the_view_or_the_cores_reason() {
        let (port, core) = serve("HTTP/1.1 200 OK\r\nContent-Length: 30\r\n\r\n{\"view\":\"timemachine/P-0142\"}");
        assert_eq!(replay_at(port, "t0k", "P-0142"), Ok(r#"{"view":"timemachine/P-0142"}"#.into()));
        let req = core.join().unwrap();
        assert!(req.starts_with("POST /timemachine/P-0142 HTTP/1.1\r\n"), "{req}");
        assert!(req.contains("Authorization: Bearer t0k\r\n"));
        assert!(req.ends_with("\r\n\r\n{}"));
        let (port, core) = serve("HTTP/1.1 404 Not Found\r\n\r\n{\"error\": \"No such plan.\"}");
        assert_eq!(replay_at(port, "t0k", "P-9"), Err("No such plan.".into()));
        core.join().unwrap();
        assert!(replay_at(port, "t0k", "../x").unwrap_err().contains("not a plan id"));
    }

    #[test]
    fn practice_reads_and_writes_reach_only_their_own_paths() {
        let (port, core) = serve("HTTP/1.1 200 OK\r\nContent-Length: 8\r\n\r\n{\"id\":1}");
        assert_eq!(practice_to(port, "t0k", "/practice", "{}"), Ok(r#"{"id":1}"#.into()));
        assert!(core.join().unwrap().starts_with("POST /practice HTTP/1.1\r\n"));
        for ok in ["/practice/7/fill", "/practice/fill/7/correct"] {
            assert!(practice_path(ok).is_ok(), "{ok}");
        }
        for bad in [
            "/practice/x/fill",
            "/practice/7/fill/",
            "/practice/fill/7",
            "/practice/../ack/1",
            "/plan/P-1/took-it",
            "/practice/7/fill HTTP/1.1\r\nX: 1",
        ] {
            assert!(practice_to(1, "t0k", bad, "{}").unwrap_err().contains("not a practice path"));
        }
        assert_eq!(get_from(1, "t0k", "/practice"), Err(NOT_REACHABLE.into()));
        assert_eq!(get_from(1, "t0k", "/replay/TSLA/2026-11-30?until=10:00"), Err(NOT_REACHABLE.into()));
        assert!(get_from(1, "t0k", "/replay/../today").is_err());
        assert!(get_from(1, "t0k", "/practicex").unwrap_err().contains("not an analysis view"));
    }

    #[test]
    fn bodies_and_paths_are_checked_and_escaped_before_anything_goes_out() {
        assert_eq!(plan_path("P-0142", "copy").unwrap(), "/plan/P-0142/copy");
        for bad in [
            "",
            "../x",
            ".x",
            "P 1",
            "P/1",
            "P-1 HTTP/1.1\r\nX: 1",
            &"P".repeat(41),
        ] {
            assert!(plan_path(bad, "copy").is_err(), "{bad}");
        }
        assert!(fill_body("short", "LONG", 1.0, 1.0, "t", None).is_err());
        assert!(fill_body("exit", "LONG", 0.0, 1.0, "t", None).is_err());
        assert!(fill_body("exit", "LONG", 1.0, f64::NAN, "t", None).is_err());
        assert!(fill_body("exit", "LONG", 1.0, 1.0, "t", Some(-1.0)).is_err());
        assert!(
            fill_body("exit", "LONG", 2.5, 3.0, "t", Some(0.5))
                .unwrap()
                .ends_with(r#""fees":0.5}"#)
        );
        assert_eq!(
            object(&[("reason", Some(js("a \"b\"\n\\")))]),
            r#"{"reason":"a \"b\"\u000a\\"}"#
        );
        assert_eq!(object(&[("reason", None)]), "{}");
        let entered = [("P-1".to_string(), "as_planned".to_string())];
        assert_eq!(
            eod_body(
                "2026-12-08",
                &entered,
                Some("held".into()),
                None,
                Some("fomo".into())
            ),
            r#"{"day":"2026-12-08","entered":{"P-1":"as_planned"},"what":"held","feel":"fomo"}"#
        );
    }
}
