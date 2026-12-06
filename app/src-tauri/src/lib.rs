mod flyout;
mod tray;

use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::PathBuf;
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
#[tauri::command]
fn core_link() -> Result<(String, u16), String> {
    let token = std::fs::read_to_string(data_dir().join("state").join("app.token"))
        .map_err(|e| format!("no core token: {e}"))?;
    let port = std::env::var("PH_API_PORT")
        .ok()
        .and_then(|p| p.parse().ok())
        .unwrap_or(API_PORT);
    Ok((token.trim().to_owned(), port))
}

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
/// involved. No HTTP crate: one request on a closed connection; returns (status, body).
fn exchange(port: u16, request: &str) -> Result<(u16, Vec<u8>), String> {
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    let mut s = TcpStream::connect_timeout(&addr, Duration::from_secs(2))
        .map_err(|_| NOT_REACHABLE.to_string())?;
    let _ = s.set_read_timeout(Some(Duration::from_secs(5)));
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

/// One JSON POST; only the status is read.
fn post_to(port: u16, token: &str, path: &str, body: &str) -> Result<(), String> {
    let request = format!(
        "POST {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAuthorization: Bearer {token}\r\n\
         Content-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
        body.len()
    );
    match exchange(port, &request)?.0 {
        200..300 => Ok(()),
        status => Err(reason(status)),
    }
}

fn post(path: &str, body: &str) -> Result<(), String> {
    let (token, port) = core_link().map_err(|_| NOT_REACHABLE.to_string())?;
    post_to(port, &token, path, body)
}

/// One GET of an analysis view or a record (/record/{ref}): the JSON body on 200, else a
/// plain reason. Reads only.
fn get_from(port: u16, token: &str, path: &str) -> Result<String, String> {
    // Visible ASCII only: a space, CR or LF could add a second request that inherits the token.
    let allowed = path.starts_with("/analysis/") || path.starts_with("/record/");
    // No dot segments either: /record/../today must not reach another route.
    let dots = path.split('/').any(|seg| seg == ".." || seg == "." || seg.contains("%2e") || seg.contains("%2E"));
    if !allowed || dots || !path.bytes().all(|b| b.is_ascii_graphic()) {
        return Err(format!("{path} is not an analysis view or record"));
    }
    let request = format!(
        "GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAuthorization: Bearer {token}\r\n\
         Accept: application/json\r\nConnection: close\r\n\r\n"
    );
    match exchange(port, &request)? {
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

#[tauri::command]
fn open_main(app: AppHandle) {
    if let Some(f) = app.get_webview_window(flyout::LABEL) {
        let _ = f.hide();
    }
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.unminimize();
        let _ = w.show();
        let _ = w.set_focus();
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
            flyout::create(app.handle())?;
            Ok(tray::build(app.handle())?)
        })
        .on_window_event(|window, event| match event {
            // Closing hides the window, so the ring and tray icon stay.
            tauri::WindowEvent::CloseRequested { api, .. } => {
                api.prevent_close();
                let _ = window.hide();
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
    fn a_read_gets_an_analysis_view_with_the_token_and_no_origin() {
        let (port, core) = serve("HTTP/1.1 200 OK\r\nContent-Length: 18\r\n\r\n{\"view\":\"posture\"}");
        assert_eq!(
            get_from(port, "t0k", "/analysis/posture"),
            Ok(r#"{"view":"posture"}"#.into())
        );
        let req = core.join().unwrap();
        assert!(req.starts_with("GET /analysis/posture HTTP/1.1\r\n"), "{req}");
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
        assert_eq!(get_from(port, "t0k", "/analysis/posture"), Err(NOT_REACHABLE.into()));
        assert_eq!(get_from(port, "t0k", "/record/J-1"), Err(NOT_REACHABLE.into()));
        // Reads only: nothing outside /analysis/ and /record/ goes out.
        assert_eq!(
            get_from(port, "t0k", "/today"),
            Err("/today is not an analysis view or record".into())
        );
        assert!(get_from(port, "t0k", "/record/J-1 HTTP/1.1\r\nX-Smuggled: 1").is_err());
        assert!(get_from(port, "t0k", "/record/../today").is_err());
        assert!(get_from(port, "t0k", "/analysis/%2e%2e/today").is_err());
    }
}
