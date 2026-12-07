mod hid;
mod layout;
mod protocol;
mod storage;

use hid::{
    enumerate_devices, find_vendor_device, get_system_mode_info, query_battery_level, BatteryStatus,
    HidTransport, MockHidTransport, PlatformTransport,
};
use layout::KeyboardLayout;
use protocol::BetopKeyboardClient;
use serde::Deserialize;
use serde_json::Value;
use std::collections::HashMap;
use std::sync::Mutex;
use std::time::{Duration, Instant};
use storage::{load_profile, save_profile, LightingConfig, ProfileData};
use tauri::State;

pub struct AppState {
    layout: KeyboardLayout,
    inner: Mutex<InnerState>,
}

struct InnerState {
    profile: ProfileData,
    battery_cache: Option<(Instant, BatteryStatus)>,
}

impl AppState {
    pub fn new() -> Result<Self, String> {
        let layout = KeyboardLayout::load()?;
        let profile = load_profile();
        Ok(Self {
            layout,
            inner: Mutex::new(InnerState {
                profile,
                battery_cache: None,
            }),
        })
    }

    fn resolved_system_mode(&self, os_override: &str) -> Value {
        let info = get_system_mode_info();
        let (effective, label, sublabel) = match os_override {
            "win" => (
                "win".to_string(),
                "Win 模式".to_string(),
                format!("手动指定 ({})", info.host_os),
            ),
            "mac" => (
                "mac".to_string(),
                "Mac 模式".to_string(),
                format!("手动指定 ({})", info.host_os),
            ),
            _ => (info.mode.clone(), info.label.clone(), info.sublabel.clone()),
        };
        serde_json::json!({
            "mode": info.mode,
            "label": info.label,
            "sublabel": info.sublabel,
            "host_os": info.host_os,
            "fnmode": info.fnmode,
            "swap_opt_cmd": info.swap_opt_cmd,
            "override": os_override,
            "effective_mode": effective,
            "display_label": label,
            "display_sublabel": sublabel,
            "hardware_shortcuts": { "win": "Fn + W", "mac": "Fn + E" }
        })
    }

    fn execute<F>(&self, action: F) -> Result<Value, String>
    where
        F: FnOnce(&mut BetopKeyboardClient<'_, dyn HidTransport>) -> Result<Vec<Vec<u8>>, String>,
    {
        if let Some(dev) = find_vendor_device().filter(|d| d.accessible) {
            let mut tr = PlatformTransport::open(&dev)?;
            let proto = if tr.is_24g() { "2.4g" } else { "usb" };
            let mut client = BetopKeyboardClient::new(&mut tr as &mut dyn HidTransport, &self.layout, None);
            let _ = action(&mut client)?;
            return Ok(serde_json::json!({
                "ok": true,
                "mode": "hardware",
                "protocol": proto,
                "hidraw": dev.hidraw_path
            }));
        }

        let mut mock = MockHidTransport::new(0, false);
        let mut client = BetopKeyboardClient::new(&mut mock as &mut dyn HidTransport, &self.layout, Some(0));
        let _ = action(&mut client)?;
        let preview: Vec<String> = mock
            .sent_packets
            .iter()
            .take(6)
            .map(|p| p.iter().take(16).map(|b| format!("{b:02x}")).collect())
            .collect();
        Ok(serde_json::json!({
            "ok": true,
            "mode": "mock",
            "packet_count": mock.sent_packets.len(),
            "packets_preview": preview
        }))
    }
}

impl HidTransport for &mut dyn HidTransport {
    fn is_24g(&self) -> bool {
        (**self).is_24g()
    }
    fn set_feature(&mut self, payload64: &[u8]) -> Result<(), String> {
        (**self).set_feature(payload64)
    }
    fn get_feature(&mut self) -> Result<Vec<u8>, String> {
        (**self).get_feature()
    }
    fn send_24g_packet(&mut self, wire33: &[u8]) -> Result<Vec<u8>, String> {
        (**self).send_24g_packet(wire33)
    }
}

#[derive(Debug, Deserialize)]
pub struct LightingReq {
    pub enabled: Option<bool>,
    pub mode: Option<u8>,
    pub brightness: Option<u8>,
    pub speed: Option<u8>,
    pub direction: Option<u8>,
    pub color: Option<[u8; 3]>,
    pub rainbow: Option<bool>,
}

#[derive(Debug, Deserialize)]
pub struct PerKeyReq {
    #[serde(default)]
    pub colors: HashMap<String, [u8; 3]>,
}

#[derive(Debug, Deserialize)]
pub struct KeymapReq {
    pub layer: Option<String>,
    #[serde(default)]
    pub mappings: HashMap<String, String>,
}

#[derive(Debug, Deserialize)]
pub struct MacroReq {
    pub macro_id: Option<u8>,
    #[serde(default)]
    pub steps: Vec<Value>,
}

#[derive(Debug, Deserialize)]
pub struct SettingsReq {
    pub debounce: Option<u8>,
    pub sleep_minutes: Option<u8>,
    pub win_lock: Option<bool>,
    pub profile_id: Option<u8>,
    pub os_mode: Option<String>,
}

#[tauri::command]
fn get_battery(state: State<'_, AppState>, force_refresh: Option<bool>) -> BatteryStatus {
    let mut guard = state.inner.lock().unwrap();
    let refresh = force_refresh.unwrap_or(false);
    if !refresh {
        if let Some((ts, ref cached)) = guard.battery_cache {
            if ts.elapsed() < Duration::from_secs(10) {
                return cached.clone();
            }
        }
    }
    let res = query_battery_level();
    guard.battery_cache = Some((Instant::now(), res.clone()));
    res
}

#[tauri::command]
fn get_status(state: State<'_, AppState>) -> Value {
    let devices = enumerate_devices();
    let vendor = find_vendor_device();
    let mock_mode = vendor.as_ref().map_or(true, |v| !v.accessible);
    let conn_mode = vendor
        .as_ref()
        .map(|v| v.connection_mode())
        .or_else(|| devices.first().map(|d| d.connection_mode()))
        .unwrap_or("none");
    let conn_label = match conn_mode {
        "2.4g" => "2.4G 无线",
        "usb" => "USB 有线",
        _ => "未连接",
    };

    let (os_override, battery) = {
        let mut guard = state.inner.lock().unwrap();
        let bat = if let Some((ts, ref cached)) = guard.battery_cache {
            if ts.elapsed() < Duration::from_secs(10) {
                cached.clone()
            } else {
                let res = query_battery_level();
                guard.battery_cache = Some((Instant::now(), res.clone()));
                res
            }
        } else {
            let res = query_battery_level();
            guard.battery_cache = Some((Instant::now(), res.clone()));
            res
        };
        (guard.profile.settings.os_mode.clone(), bat)
    };

    #[cfg(target_os = "linux")]
    let fnmode = hid::get_hid_apple_fnmode();
    #[cfg(not(target_os = "linux"))]
    let fnmode: Option<i32> = None;

    let ifaces: Vec<Value> = devices
        .iter()
        .map(|d| {
            serde_json::json!({
                "hidraw": d.hidraw_path,
                "name": d.hid_name,
                "usage_page": d.usage_page.map(|u| format!("0x{u:04X}")),
                "driver": d.driver,
                "accessible": d.accessible,
                "is_vendor_config": d.is_vendor_config(),
                "connection_mode": d.connection_mode(),
            })
        })
        .collect();

    serde_json::json!({
        "device_name": state.layout.device.name,
        "firmware_version": state.layout.device.firmware_version,
        "connected": vendor.is_some(),
        "accessible": vendor.as_ref().map_or(false, |v| v.accessible),
        "mock_mode": mock_mode,
        "connection_mode": conn_mode,
        "connection_label": conn_label,
        "vendor_hidraw": vendor.map(|v| v.hidraw_path),
        "hid_apple_fnmode": fnmode,
        "system_mode": state.resolved_system_mode(&os_override),
        "battery": battery,
        "interfaces": ifaces,
    })
}

#[tauri::command]
fn get_layout(state: State<'_, AppState>) -> Value {
    state.layout.to_api_payload()
}

#[tauri::command]
fn get_profile(state: State<'_, AppState>) -> ProfileData {
    state.inner.lock().unwrap().profile.clone()
}

#[tauri::command]
fn set_lighting(state: State<'_, AppState>, req: LightingReq) -> Value {
    let lg = {
        let mut guard = state.inner.lock().unwrap();
        let prev = guard.profile.lighting.clone();
        let req_mode = req.mode.unwrap_or(prev.mode);
        let enabled = req.enabled.unwrap_or(true) && req_mode != 0 && req_mode != 20;
        let active_mode = if req_mode != 0 && req_mode != 20 {
            req_mode
        } else {
            prev.mode
        };
        let next = LightingConfig {
            enabled,
            mode: active_mode,
            brightness: req.brightness.unwrap_or(prev.brightness),
            speed: req.speed.unwrap_or(prev.speed),
            direction: req.direction.unwrap_or(prev.direction),
            color: req.color.unwrap_or(prev.color),
            rainbow: req.rainbow.unwrap_or(prev.rainbow),
        };
        guard.profile.lighting = next.clone();
        save_profile(&guard.profile);
        next
    };

    match state.execute(|c| {
        c.set_lighting(
            if lg.enabled { lg.mode } else { 0 },
            lg.brightness,
            lg.speed,
            lg.direction,
            lg.color,
            lg.rainbow,
            lg.enabled,
        )
    }) {
        Ok(mut res) => {
            if let Some(m) = res.as_object_mut() {
                m.insert("lighting".into(), serde_json::to_value(&lg).unwrap());
            }
            res
        }
        Err(e) => serde_json::json!({ "ok": false, "error": e }),
    }
}

#[tauri::command]
fn set_per_key(state: State<'_, AppState>, req: PerKeyReq) -> Value {
    {
        let mut guard = state.inner.lock().unwrap();
        guard.profile.per_key = req.colors.clone();
        save_profile(&guard.profile);
    }
    match state.execute(|c| c.set_per_key_rgb(&req.colors)) {
        Ok(res) => res,
        Err(e) => serde_json::json!({ "ok": false, "error": e }),
    }
}

#[tauri::command]
fn set_keymap(state: State<'_, AppState>, req: KeymapReq) -> Value {
    let layer = req.layer.unwrap_or_else(|| "base".into());
    {
        let mut guard = state.inner.lock().unwrap();
        if let Some(map) = guard.profile.keymap.as_object_mut() {
            map.insert(layer.clone(), serde_json::to_value(&req.mappings).unwrap_or(Value::Null));
        }
        save_profile(&guard.profile);
    }
    match state.execute(|c| c.set_keymap(&req.mappings, &layer)) {
        Ok(res) => res,
        Err(e) => serde_json::json!({ "ok": false, "error": e }),
    }
}

#[tauri::command]
fn set_macro(state: State<'_, AppState>, req: MacroReq) -> Value {
    let macro_id = req.macro_id.unwrap_or(0);
    match state.execute(|c| c.set_macros(&req.steps, macro_id)) {
        Ok(res) => res,
        Err(e) => serde_json::json!({ "ok": false, "error": e }),
    }
}

#[tauri::command]
fn set_settings(state: State<'_, AppState>, req: SettingsReq) -> Value {
    let (debounce, sleep_minutes, win_lock, profile_id, os_mode) = {
        let mut guard = state.inner.lock().unwrap();
        let prev = &guard.profile.settings;
        let debounce = req.debounce.unwrap_or(prev.debounce);
        let sleep_minutes = req.sleep_minutes.unwrap_or(prev.sleep_minutes);
        let win_lock = req.win_lock.unwrap_or(prev.win_lock);
        let profile_id = req.profile_id.unwrap_or(prev.profile_id);
        let os_mode = match req.os_mode.as_deref() {
            Some("win") => "win".to_string(),
            Some("mac") => "mac".to_string(),
            _ => "auto".to_string(),
        };
        guard.profile.settings.debounce = debounce;
        guard.profile.settings.sleep_minutes = sleep_minutes;
        guard.profile.settings.win_lock = win_lock;
        guard.profile.settings.profile_id = profile_id;
        guard.profile.settings.os_mode = os_mode.clone();
        save_profile(&guard.profile);
        (debounce, sleep_minutes, win_lock, profile_id, os_mode)
    };

    match state.execute(|c| c.set_settings(debounce, sleep_minutes, win_lock, profile_id)) {
        Ok(mut res) => {
            if let Some(m) = res.as_object_mut() {
                m.insert("system_mode".into(), state.resolved_system_mode(&os_mode));
            }
            res
        }
        Err(e) => serde_json::json!({ "ok": false, "error": e }),
    }
}

#[tauri::command]
fn import_profile(state: State<'_, AppState>, profile: ProfileData) -> Value {
    {
        let mut guard = state.inner.lock().unwrap();
        guard.profile = profile.clone();
        save_profile(&guard.profile);
    }
    match state.execute(|c| {
        let mut res = c.set_lighting(
            if profile.lighting.enabled { profile.lighting.mode } else { 0 },
            profile.lighting.brightness,
            profile.lighting.speed,
            profile.lighting.direction,
            profile.lighting.color,
            profile.lighting.rainbow,
            profile.lighting.enabled,
        )?;
        if !profile.per_key.is_empty() {
            res.extend(c.set_per_key_rgb(&profile.per_key)?);
        }
        res.extend(c.set_settings(
            profile.settings.debounce,
            profile.settings.sleep_minutes,
            profile.settings.win_lock,
            profile.settings.profile_id,
        )?);
        Ok(res)
    }) {
        Ok(res) => res,
        Err(e) => serde_json::json!({ "ok": false, "error": e }),
    }
}

#[tauri::command]
fn reset_lighting(state: State<'_, AppState>) -> Value {
    let defaults = &state.layout.device.light_defaults;
    let lg = LightingConfig {
        enabled: true,
        mode: defaults.mode,
        brightness: defaults.brightness,
        speed: defaults.speed,
        direction: 0,
        color: [255, 128, 0],
        rainbow: false,
    };
    {
        let mut guard = state.inner.lock().unwrap();
        guard.profile.lighting = lg.clone();
        save_profile(&guard.profile);
    }
    match state.execute(|c| {
        c.set_lighting(lg.mode, lg.brightness, lg.speed, 0, lg.color, false, true)
    }) {
        Ok(mut res) => {
            if let Some(m) = res.as_object_mut() {
                m.insert("lighting".into(), serde_json::to_value(&lg).unwrap());
            }
            res
        }
        Err(e) => serde_json::json!({ "ok": false, "error": e }),
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let state = AppState::new().expect("failed to initialize Betop keyboard layout");
    tauri::Builder::default()
        .manage(state)
        .invoke_handler(tauri::generate_handler![
            get_status,
            get_battery,
            get_layout,
            get_profile,
            set_lighting,
            set_per_key,
            set_keymap,
            set_macro,
            set_settings,
            import_profile,
            reset_lighting,
        ])
        .run(tauri::generate_context!())
        .expect("error while running Betop Guofeng 84 desktop app");
}
