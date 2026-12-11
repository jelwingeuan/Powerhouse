//! The menu-bar panel (Mac) and tray flyout (Windows): a borderless, always-on-top webview
//! made once at start and hidden, placed at the tray icon by a left click, hidden again
//! when it loses focus.

use crate::chrome::{self, Material};
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tauri::utils::config::WindowEffectsConfig;
use tauri::window::Effect;
use tauri::{AppHandle, Manager, PhysicalPosition, Rect, WebviewUrl, WebviewWindowBuilder, Window};

pub const LABEL: &str = "flyout";
const SIZE: (f64, f64) = (320.0, 420.0); // logical
/// A tray click this soon after a focus-loss hide is the click that took the focus away,
/// so it closes the flyout rather than opening it again.
const CLICK_GAP: Duration = Duration::from_millis(400);
static HIDDEN_AT: Mutex<Option<Instant>> = Mutex::new(None);

/// Made with the panel material this machine allows: Popover on the Mac, Acrylic on
/// Windows 11, solid otherwise. Its value rows stay opaque (shell.css).
pub fn create(app: &AppHandle) -> tauri::Result<()> {
    let mut builder =
        WebviewWindowBuilder::new(app, LABEL, WebviewUrl::App("index.html?view=flyout".into()))
            .title("Powerhouse")
            .inner_size(SIZE.0, SIZE.1)
            .decorations(false)
            .resizable(false)
            .always_on_top(true)
            .skip_taskbar(true)
            .visible(false);
    if let Some(m) = chrome::this_machine() {
        let (effect, name) = match m {
            Material::Vibrancy => (Effect::Popover, "vibrancy"),
            Material::Mica => (Effect::Acrylic, "acrylic"),
        };
        builder = builder
            .transparent(true)
            .effects(WindowEffectsConfig {
                effects: vec![effect],
                ..Default::default()
            })
            .initialization_script(format!("window.__PH_MATERIAL__ = \"{name}\";"));
    }
    builder.build()?;
    Ok(())
}

/// Top-left of a w×h flyout for a tray icon at [x, y, w, h], inside the work area
/// [x, y, w, h], all in physical pixels. Centred on the icon, then pushed in from the
/// edges: below a tray in the top half (the Mac menu bar), above one in the bottom half
/// (a Windows taskbar).
pub fn place(tray: [f64; 4], size: [f64; 2], work: [f64; 4]) -> (f64, f64) {
    let ([tx, ty, tw, th], [w, h], [wx, wy, ww, wh]) = (tray, size, work);
    let x = (tx + tw / 2.0 - w / 2.0).min(wx + ww - w).max(wx);
    let y = if ty + th / 2.0 < wy + wh / 2.0 {
        ty + th
    } else {
        ty - h
    };
    (x, y.min(wy + wh - h).max(wy))
}

pub fn toggle(app: &AppHandle, tray: Rect) -> tauri::Result<()> {
    let Some(w) = app.get_webview_window(LABEL) else {
        return Ok(());
    };
    let just_hidden = HIDDEN_AT
        .lock()
        .unwrap()
        .is_some_and(|t| t.elapsed() < CLICK_GAP);
    if just_hidden || w.is_visible()? {
        return w.hide();
    }
    let (at, size) = (
        tray.position.to_physical::<f64>(1.0),
        tray.size.to_physical::<f64>(1.0),
    );
    // The tray rect is physical; monitor_from_point on Mac tests points, so match each
    // monitor's physical rect instead (as tauri's own find_monitor_for_position does).
    let on = |m: &tauri::Monitor| {
        let (p, s) = (m.position(), m.size());
        (p.x as f64..p.x as f64 + s.width as f64).contains(&at.x)
            && (p.y as f64..p.y as f64 + s.height as f64).contains(&at.y)
    };
    if let Some(m) = app
        .available_monitors()?
        .into_iter()
        .find(on)
        .or(app.primary_monitor()?)
    {
        let (s, work) = (m.scale_factor(), m.work_area());
        let (x, y) = place(
            [at.x, at.y, size.width, size.height],
            [SIZE.0 * s, SIZE.1 * s],
            [
                work.position.x.into(),
                work.position.y.into(),
                work.size.width.into(),
                work.size.height.into(),
            ],
        );
        w.set_position(PhysicalPosition::new(x, y))?;
    }
    w.show()?;
    w.set_focus()
}

pub fn blurred(window: &Window) {
    *HIDDEN_AT.lock().unwrap() = Some(Instant::now());
    let _ = window.hide();
}

#[cfg(test)]
mod tests {
    use super::place;

    #[test]
    fn the_flyout_sits_above_a_windows_tray_and_below_the_mac_menu_bar() {
        // Windows, 1920x1080 at 100%, taskbar at the bottom, tray icon in its right corner.
        let work = [0.0, 0.0, 1920.0, 1032.0];
        let (x, y) = place([1860.0, 1040.0, 24.0, 32.0], [320.0, 420.0], work);
        assert_eq!((x, y), (1600.0, 612.0)); // above-left, flush with the work area's corner
        assert!(x + 320.0 <= 1920.0 && y + 420.0 <= 1032.0 && x >= 0.0 && y >= 0.0);

        // Mac at 2x: a 48 px menu bar on top, the item mid-screen; centred under it.
        let (x, y) = place(
            [1500.0, 0.0, 44.0, 48.0],
            [640.0, 840.0],
            [0.0, 48.0, 3024.0, 1868.0],
        );
        assert_eq!((x, y), (1202.0, 48.0));

        // An item near the left edge is pushed in, never off-screen.
        assert_eq!(
            place(
                [4.0, 0.0, 24.0, 24.0],
                [320.0, 420.0],
                [0.0, 24.0, 1512.0, 900.0]
            )
            .0,
            0.0
        );
    }
}
