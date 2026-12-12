//! The chrome material, chosen once at start by OS: vibrancy through the main window's
//! sidebar on the Mac, Mica on Windows 11, and none on Windows 10 or when the owner has
//! turned transparency off (Reduce Transparency, or Windows' Transparency effects). The
//! flyout takes the panel form of the same choice (flyout.rs): Popover or Acrylic. A
//! window is transparent only when a material applies; values stay opaque (shell.css).

use tauri::utils::config::{WindowConfig, WindowEffectsConfig};
use tauri::window::{Effect, EffectState};
use tauri::{AppHandle, WebviewWindowBuilder};

#[derive(Debug, Clone, Copy, PartialEq)]
#[allow(dead_code)] // each build constructs only its own OS
pub enum Os {
    Mac,
    Windows { build: u32 },
    Other,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Material {
    Vibrancy,
    Mica,
}

/// Windows 11 starts at build 22000.
const WINDOWS_11: u32 = 22000;

pub fn material(os: Os, reduce_transparency: bool) -> Option<Material> {
    match os {
        _ if reduce_transparency => None,
        Os::Mac => Some(Material::Vibrancy),
        Os::Windows { build } if build >= WINDOWS_11 => Some(Material::Mica),
        _ => None,
    }
}

#[cfg(target_os = "macos")]
fn here() -> (Os, bool) {
    // Reduce Transparency: the accessibility default, "1" when on. Unreadable counts as off.
    let reduce = std::process::Command::new("defaults")
        .args(["read", "com.apple.universalaccess", "reduceTransparency"])
        .output()
        .is_ok_and(|o| String::from_utf8_lossy(&o.stdout).trim() == "1");
    (Os::Mac, reduce)
}

#[cfg(windows)]
fn here() -> (Os, bool) {
    use winreg::{
        RegKey,
        enums::{HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE},
    };
    let build = RegKey::predef(HKEY_LOCAL_MACHINE)
        .open_subkey(r"SOFTWARE\Microsoft\Windows NT\CurrentVersion")
        .and_then(|k| k.get_value::<String, _>("CurrentBuildNumber"))
        .ok()
        .and_then(|b| b.parse().ok())
        .unwrap_or(0);
    let off = RegKey::predef(HKEY_CURRENT_USER)
        .open_subkey(r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        .and_then(|k| k.get_value::<u32, _>("EnableTransparency"))
        .is_ok_and(|v| v == 0);
    (Os::Windows { build }, off)
}

#[cfg(not(any(target_os = "macos", windows)))]
fn here() -> (Os, bool) {
    (Os::Other, false)
}

/// The material this machine allows.
pub fn this_machine() -> Option<Material> {
    let (os, reduce) = here();
    material(os, reduce)
}

/// Builds the main window from its tauri.conf.json entry (created here, not by config),
/// with the material this machine allows. The webview learns it as __PH_MATERIAL__.
pub fn main_window(app: &AppHandle, config: &WindowConfig) -> tauri::Result<()> {
    let mut builder = WebviewWindowBuilder::from_config(app, config)?;
    if let Some(m) = this_machine() {
        let (effect, name) = match m {
            Material::Vibrancy => (Effect::Sidebar, "vibrancy"),
            Material::Mica => (Effect::Mica, "mica"),
        };
        builder = builder
            .transparent(true)
            .effects(WindowEffectsConfig {
                effects: vec![effect],
                state: Some(EffectState::FollowsWindowActiveState),
                ..Default::default()
            })
            .initialization_script(format!("window.__PH_MATERIAL__ = \"{name}\";"));
    }
    builder.build()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::{Material, Os, material};

    #[test]
    fn each_os_gets_its_material_and_none_without_transparency() {
        assert_eq!(material(Os::Mac, false), Some(Material::Vibrancy));
        assert_eq!(
            material(Os::Windows { build: 22631 }, false),
            Some(Material::Mica)
        );
        assert_eq!(
            material(Os::Windows { build: 22000 }, false),
            Some(Material::Mica)
        );
        assert_eq!(material(Os::Windows { build: 19045 }, false), None); // Windows 10
        assert_eq!(material(Os::Windows { build: 0 }, false), None); // build unread
        assert_eq!(material(Os::Mac, true), None);
        assert_eq!(material(Os::Windows { build: 22631 }, true), None);
        assert_eq!(material(Os::Other, false), None);
    }
}
