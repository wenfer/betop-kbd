use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::HashMap;
use std::fs;
use std::path::PathBuf;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LightingConfig {
    pub enabled: bool,
    pub mode: u8,
    pub brightness: u8,
    pub speed: u8,
    pub direction: u8,
    pub color: [u8; 3],
    pub rainbow: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SettingsConfig {
    pub debounce: u8,
    pub sleep_minutes: u8,
    pub win_lock: bool,
    #[serde(default)]
    pub profile_id: u8,
    #[serde(default = "default_os_mode")]
    pub os_mode: String,
}

fn default_os_mode() -> String {
    "auto".into()
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ProfileData {
    pub lighting: LightingConfig,
    #[serde(default)]
    pub per_key: HashMap<String, [u8; 3]>,
    #[serde(default)]
    pub keymap: Value,
    #[serde(default)]
    pub macros: Vec<Value>,
    pub settings: SettingsConfig,
}

impl Default for ProfileData {
    fn default() -> Self {
        Self {
            lighting: LightingConfig {
                enabled: true,
                mode: 11,
                brightness: 5,
                speed: 3,
                direction: 0,
                color: [255, 128, 0],
                rainbow: false,
            },
            per_key: HashMap::new(),
            keymap: serde_json::json!({ "base": {}, "fn": {} }),
            macros: Vec::new(),
            settings: SettingsConfig {
                debounce: 2,
                sleep_minutes: 5,
                win_lock: false,
                profile_id: 0,
                os_mode: "auto".into(),
            },
        }
    }
}

pub fn profile_path() -> Option<PathBuf> {
    #[cfg(target_os = "windows")]
    {
        return std::env::var_os("APPDATA")
            .map(|p| PathBuf::from(p).join("betop-kbd").join("profile.json"));
    }
    #[cfg(target_os = "macos")]
    {
        return std::env::var_os("HOME").map(|p| {
            PathBuf::from(p)
                .join("Library")
                .join("Application Support")
                .join("betop-kbd")
                .join("profile.json")
        });
    }
    #[cfg(target_os = "linux")]
    {
        if let Some(xdg) = std::env::var_os("XDG_CONFIG_HOME") {
            return Some(PathBuf::from(xdg).join("betop-kbd").join("profile.json"));
        }
        return std::env::var_os("HOME")
            .map(|p| PathBuf::from(p).join(".config").join("betop-kbd").join("profile.json"));
    }
}

pub fn load_profile() -> ProfileData {
    let Some(path) = profile_path() else {
        return ProfileData::default();
    };
    let Ok(raw) = fs::read_to_string(path) else {
        return ProfileData::default();
    };
    serde_json::from_str(&raw).unwrap_or_default()
}

pub fn save_profile(profile: &ProfileData) {
    let Some(path) = profile_path() else {
        return;
    };
    if let Some(parent) = path.parent() {
        let _ = fs::create_dir_all(parent);
    }
    if let Ok(json) = serde_json::to_string_pretty(profile) {
        let _ = fs::write(path, format!("{json}\n"));
    }
}
