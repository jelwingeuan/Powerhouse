mod tray;

use std::path::PathBuf;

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

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .setup(|app| Ok(tray::build(app.handle())?))
        // Closing hides the window, so the ring and tray icon stay; a tray click shows it again.
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .invoke_handler(tauri::generate_handler![core_link, tray::tray_update])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
