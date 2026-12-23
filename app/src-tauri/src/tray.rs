//! The menu-bar ring (Mac) and tray icon (Windows), driven by the render model's `tray`.
//! Shape first, words second, colour last: only P0 is red.

use tauri::image::Image;
use tauri::menu::MenuBuilder;
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager, Theme, include_image};

const ID: &str = "ring";

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Icon {
    Calm,
    Attention,
    P0,
    Blind,
    Paused,
    FullStop,
}

/// The model's tray state, tooltip and title -> (icon, tooltip, title). No model means
/// the core hasn't answered for a while: blind, never calm; if the service was never installed,
/// the tooltip says so. Windows can't show text beside a tray
/// icon, so there the title is None and its words go in the tooltip.
pub fn tray_state(
    state: Option<&str>,
    tooltip: Option<&str>,
    title: Option<&str>,
    windows: bool,
    installed: bool,
) -> (Icon, String, Option<String>) {
    let Some(state) = state else {
        let tooltip = if installed {
            "Powerhouse's background service isn't answering"
        } else {
            "Not installed · run ph install"
        };
        return (Icon::Blind, tooltip.into(), None);
    };
    let icon = match state {
        "calm" => Icon::Calm,
        "p0" => Icon::P0,
        "blind" => Icon::Blind,
        "paused" => Icon::Paused,
        "full_stop" => Icon::FullStop,
        _ => Icon::Attention, // a state this build doesn't know still asks for a look
    };
    let tooltip = tooltip.unwrap_or_default().to_owned();
    match title {
        Some(t) if windows && !tooltip.to_lowercase().contains(&t.to_lowercase()) => {
            (icon, format!("{t} · {tooltip}"), None)
        }
        _ if windows => (icon, tooltip, None),
        t => (icon, tooltip, t.map(str::to_owned)),
    }
}

/// The black set is the Mac template and the Windows light-taskbar set.
fn image(icon: Icon, white: bool) -> Image<'static> {
    match (icon, white) {
        (Icon::Calm, false) => include_image!("icons/tray/calm.png"),
        (Icon::Calm, true) => include_image!("icons/tray/calm-white.png"),
        (Icon::Attention, false) => include_image!("icons/tray/attention.png"),
        (Icon::Attention, true) => include_image!("icons/tray/attention-white.png"),
        (Icon::P0, false) => include_image!("icons/tray/p0.png"),
        (Icon::P0, true) => include_image!("icons/tray/p0-white.png"),
        (Icon::Blind, false) => include_image!("icons/tray/blind.png"),
        (Icon::Blind, true) => include_image!("icons/tray/blind-white.png"),
        (Icon::Paused, false) => include_image!("icons/tray/paused.png"),
        (Icon::Paused, true) => include_image!("icons/tray/paused-white.png"),
        (Icon::FullStop, false) => include_image!("icons/tray/full_stop.png"),
        (Icon::FullStop, true) => include_image!("icons/tray/full_stop-white.png"),
    }
}

/// Left click toggles the flyout; right click is a native menu.
pub fn build(app: &AppHandle) -> tauri::Result<()> {
    let menu = MenuBuilder::new(app)
        .text("open", "Open Powerhouse")
        .text("full_stop", "Full Stop")
        .separator()
        .text("quit", "Quit")
        .build()?;
    TrayIconBuilder::with_id(ID)
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id().as_ref() {
            "open" => crate::open_main(app.clone()),
            "full_stop" => crate::full_stop(app),
            "quit" => app.exit(0),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                rect,
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                let _ = crate::flyout::toggle(tray.app_handle(), rect);
            }
        })
        .build(app)?;
    apply(app, Some("blind"), Some("Starting…"), None) // until the app says more (useToday.ts)
}

fn apply(
    app: &AppHandle,
    state: Option<&str>,
    tooltip: Option<&str>,
    title: Option<&str>,
) -> tauri::Result<()> {
    let Some(tray) = app.tray_by_id(ID) else {
        return Ok(());
    };
    let installed =
        state.is_some() || crate::core_link().err().as_deref() != Some(crate::NOT_INSTALLED);
    let (icon, tooltip, title) = tray_state(state, tooltip, title, cfg!(windows), installed);
    // Windows: the taskbar's own theme, which can be dark while apps are light. Mac (the
    // red P0, the one icon not drawn as a template): the window's, which follows the system.
    let dark = taskbar_dark().unwrap_or_else(|| {
        app.get_webview_window("main").and_then(|w| w.theme().ok()) == Some(Theme::Dark)
    });
    let img = Some(image(icon, dark));
    if icon == Icon::P0 {
        tray.set_icon(img)?; // red: the one icon not drawn as a template
    } else {
        tray.set_icon_templated(img)?;
    }
    tray.set_tooltip(Some(tooltip))?;
    tray.set_title(title)
}

/// SystemUsesLightTheme is 0 when the taskbar is dark; None when it can't be read.
#[cfg(windows)]
fn taskbar_dark() -> Option<bool> {
    use winreg::{RegKey, enums::HKEY_CURRENT_USER};
    let key = RegKey::predef(HKEY_CURRENT_USER)
        .open_subkey(r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        .ok()?;
    Some(key.get_value::<u32, _>("SystemUsesLightTheme").ok()? == 0)
}

#[cfg(not(windows))]
fn taskbar_dark() -> Option<bool> {
    None
}

/// Called by the app whenever the model's `tray` changes, with nothing when the core is gone.
#[tauri::command]
pub fn tray_update(
    app: AppHandle,
    state: Option<String>,
    tooltip: Option<String>,
    title: Option<String>,
) -> Result<(), String> {
    apply(&app, state.as_deref(), tooltip.as_deref(), title.as_deref()).map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    const STATES: [&str; 6] = ["calm", "attention", "p0", "blind", "paused", "full_stop"];

    #[test]
    fn windows_has_no_title_and_puts_the_words_in_the_tooltip() {
        let mac = tray_state(
            Some("paused"),
            Some("Paused: AI · watchers running"),
            Some("AI"),
            false,
            true,
        );
        assert_eq!(
            mac,
            (
                Icon::Paused,
                "Paused: AI · watchers running".into(),
                Some("AI".into())
            )
        );
        let win = tray_state(
            Some("p0"),
            Some("breached at 189.40"),
            Some("STOP AAPL"),
            true,
            true,
        );
        assert_eq!(
            win,
            (Icon::P0, "STOP AAPL · breached at 189.40".into(), None)
        );
        // Words already in the tooltip aren't said twice.
        let win = tray_state(
            Some("blind"),
            Some("Blind · Finnhub · last tick 3m"),
            Some("Finnhub"),
            true,
            true,
        );
        assert_eq!(win.1, "Blind · Finnhub · last tick 3m");
        assert_eq!(tray_state(None, None, None, true, true).0, Icon::Blind);
    }

    #[test]
    fn no_core_is_blind_and_a_missing_install_says_how() {
        assert_eq!(
            tray_state(None, None, None, false, true),
            (Icon::Blind, "Powerhouse's background service isn't answering".into(), None)
        );
        assert_eq!(
            tray_state(None, None, None, false, false),
            (Icon::Blind, "Not installed · run ph install".into(), None)
        );
    }

    #[test]
    fn each_state_maps_to_a_distinct_icon() {
        let icons: Vec<Icon> = STATES
            .iter()
            .map(|s| tray_state(Some(s), None, None, false, true).0)
            .collect();
        for white in [false, true] {
            let pixels: Vec<Vec<u8>> = icons
                .iter()
                .map(|&i| image(i, white).rgba().to_vec())
                .collect();
            for a in 0..icons.len() {
                for b in a + 1..icons.len() {
                    assert_ne!(icons[a], icons[b]);
                    assert_ne!(
                        pixels[a], pixels[b],
                        "{} and {} look alike",
                        STATES[a], STATES[b]
                    );
                }
            }
        }
    }
}
