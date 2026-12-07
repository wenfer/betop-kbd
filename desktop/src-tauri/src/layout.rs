use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::HashMap;

pub const LAYOUT_JSON: &str = include_str!("../../../betop_kbd/data/betop84_layout.json");

pub fn hid_keycodes() -> HashMap<&'static str, u8> {
    HashMap::from([
        ("NONE", 0x00),
        ("A", 0x04), ("B", 0x05), ("C", 0x06), ("D", 0x07), ("E", 0x08), ("F", 0x09),
        ("G", 0x0A), ("H", 0x0B), ("I", 0x0C), ("J", 0x0D), ("K", 0x0E), ("L", 0x0F),
        ("M", 0x10), ("N", 0x11), ("O", 0x12), ("P", 0x13), ("Q", 0x14), ("R", 0x15),
        ("S", 0x16), ("T", 0x17), ("U", 0x18), ("V", 0x19), ("W", 0x1A), ("X", 0x1B),
        ("Y", 0x1C), ("Z", 0x1D),
        ("1", 0x1E), ("2", 0x1F), ("3", 0x20), ("4", 0x21), ("5", 0x22),
        ("6", 0x23), ("7", 0x24), ("8", 0x25), ("9", 0x26), ("0", 0x27),
        ("ENTER", 0x28), ("ESC", 0x29), ("BACKSPACE", 0x2A), ("TAB", 0x2B), ("SPACE", 0x2C),
        ("MINUS", 0x2D), ("EQUAL", 0x2E), ("LBRACKET", 0x2F), ("RBRACKET", 0x30),
        ("BACKSLASH", 0x31), ("SEMICOLON", 0x33), ("QUOTE", 0x34), ("GRAVE", 0x35),
        ("COMMA", 0x36), ("DOT", 0x37), ("SLASH", 0x38), ("CAPSLOCK", 0x39),
        ("F1", 0x3A), ("F2", 0x3B), ("F3", 0x3C), ("F4", 0x3D), ("F5", 0x3E), ("F6", 0x3F),
        ("F7", 0x40), ("F8", 0x41), ("F9", 0x42), ("F10", 0x43), ("F11", 0x44), ("F12", 0x45),
        ("PRINTSCREEN", 0x46), ("SCROLLLOCK", 0x47), ("PAUSE", 0x48),
        ("INSERT", 0x49), ("HOME", 0x4A), ("PAGEUP", 0x4B),
        ("DELETE", 0x4C), ("END", 0x4D), ("PAGEDOWN", 0x4E),
        ("RIGHT", 0x4F), ("LEFT", 0x50), ("DOWN", 0x51), ("UP", 0x52),
        ("NUMLOCK", 0x53),
        ("CTRL_L", 0xE0), ("LCTRL", 0xE0),
        ("SHIFT_L", 0xE1), ("LSHIFT", 0xE1),
        ("ALT_L", 0xE2), ("LALT", 0xE2),
        ("WIN_L", 0xE3), ("LGUI", 0xE3), ("META_L", 0xE3),
        ("CTRL_R", 0xE4), ("RCTRL", 0xE4),
        ("SHIFT_R", 0xE5), ("RSHIFT", 0xE5),
        ("ALT_R", 0xE6), ("RALT", 0xE6),
        ("WIN_R", 0xE7), ("RGUI", 0xE7),
        ("FN", 0xAF),
    ])
}

pub fn modifier_masks() -> HashMap<&'static str, u8> {
    HashMap::from([
        ("CTRL", 0x01), ("LCTRL", 0x01),
        ("SHIFT", 0x02), ("LSHIFT", 0x02),
        ("ALT", 0x04), ("LALT", 0x04),
        ("WIN", 0x08), ("LGUI", 0x08), ("META", 0x08),
        ("RCTRL", 0x10), ("RSHIFT", 0x20), ("RALT", 0x40), ("RGUI", 0x80),
    ])
}

pub fn consumer_codes() -> HashMap<&'static str, u16> {
    HashMap::from([
        ("MEDIA_PLAY_PAUSE", 0x00CD),
        ("MEDIA_STOP", 0x00B7),
        ("MEDIA_PREV", 0x00B6),
        ("MEDIA_NEXT", 0x00B5),
        ("VOL_UP", 0x00E9),
        ("VOL_DOWN", 0x00EA),
        ("VOL_MUTE", 0x00E2),
        ("CALC", 0x0192),
        ("MAIL", 0x018A),
        ("HOME_PAGE", 0x0223),
        ("BROWSER_BACK", 0x0224),
        ("BROWSER_FWD", 0x0225),
        ("BROWSER_STOP", 0x0226),
        ("BROWSER_REFRESH", 0x0227),
        ("BROWSER_BOOKMARKS", 0x022A),
        ("BROWSER_SEARCH", 0x0221),
    ])
}

pub fn mouse_actions() -> HashMap<&'static str, u8> {
    HashMap::from([
        ("MOUSE_LEFT", 0x01),
        ("MOUSE_RIGHT", 0x02),
        ("MOUSE_MIDDLE", 0x04),
        ("MOUSE_BACK", 0x08),
        ("MOUSE_FORWARD", 0x10),
        ("MOUSE_WHEEL_UP", 0x20),
        ("MOUSE_WHEEL_DOWN", 0x21),
    ])
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct KeyInfo {
    pub code: u8,
    pub name: String,
    pub desc: String,
    pub key_index: u8,
    pub light_index: u8,
    pub row: u8,
    pub col: u8,
    pub rect: Value,
    pub fnlayer_disable: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LightModeInfo {
    pub id: u8,
    pub name: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LightDefaults {
    pub mode: u8,
    pub brightness: u8,
    pub brightness_max: u8,
    pub speed: u8,
    pub speed_max: u8,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DeviceMeta {
    pub name: String,
    pub firmware_version: u16,
    pub cmd_delay_ms: u64,
    pub light_defaults: LightDefaults,
}

#[derive(Debug, Clone)]
pub struct KeyboardLayout {
    pub raw: Value,
    pub device: DeviceMeta,
    pub keys: Vec<KeyInfo>,
    pub light_modes: Vec<LightModeInfo>,
    by_key_index: HashMap<u8, KeyInfo>,
    by_name: HashMap<String, KeyInfo>,
}

impl KeyboardLayout {
    pub fn load() -> Result<Self, String> {
        let raw: Value =
            serde_json::from_str(LAYOUT_JSON).map_err(|e| format!("Failed to parse layout JSON: {e}"))?;
        let device: DeviceMeta =
            serde_json::from_value(raw["device"].clone()).map_err(|e| format!("Invalid device meta: {e}"))?;
        let keys: Vec<KeyInfo> =
            serde_json::from_value(raw["keys"].clone()).map_err(|e| format!("Invalid keys list: {e}"))?;
        let light_modes: Vec<LightModeInfo> =
            serde_json::from_value(raw["light_modes"].clone()).map_err(|e| format!("Invalid light_modes: {e}"))?;

        let mut by_key_index = HashMap::new();
        let mut by_name = HashMap::new();
        for k in &keys {
            by_key_index.insert(k.key_index, k.clone());
            by_name.insert(k.name.to_uppercase(), k.clone());
            by_name.insert(k.desc.to_uppercase(), k.clone());
        }

        Ok(Self {
            raw,
            device,
            keys,
            light_modes,
            by_key_index,
            by_name,
        })
    }

    pub fn find_key(&self, ident: &str) -> Result<&KeyInfo, String> {
        let trimmed = ident.trim();
        if let Ok(idx) = trimmed.parse::<u8>() {
            if let Some(k) = self.by_key_index.get(&idx) {
                return Ok(k);
            }
            return Err(format!("Unknown key_index: {idx}"));
        }
        let upper = trimmed.to_uppercase();
        let norm = match upper.as_str() {
            "UP" => "↑",
            "DOWN" => "↓",
            "LEFT" => "←",
            "RIGHT" => "→",
            "BACK" | "BS" => "BACKSPACE",
            "RETURN" => "ENTER",
            "DEL" => "DELETE",
            "CAPS" => "CAPSLOCK",
            "LCTRL" => "CTRL_L",
            "RCTRL" => "CTRL_R",
            "LSHIFT" => "SHIFT_L",
            "RSHIFT" => "SHIFT_R",
            "LALT" => "ALT_L",
            "RALT" => "ALT_R",
            "LWIN" => "WIN_L",
            other => other,
        };
        self.by_name
            .get(norm)
            .ok_or_else(|| format!("Unknown key name: {ident}"))
    }

    pub fn resolve_light_mode(&self, mode: u8) -> Result<u8, String> {
        if mode == 0 || mode == 20 {
            return Ok(0);
        }
        let max_active = self.light_modes.len().saturating_sub(1) as u8;
        if (1..=max_active).contains(&mode) {
            Ok(mode)
        } else {
            Err(format!("Lighting mode ID must be 0..{}, got {mode}", self.light_modes.len()))
        }
    }

    pub fn to_api_payload(&self) -> Value {
        let mut obj = self.raw.clone();
        if let Some(map) = obj.as_object_mut() {
            let mut kc: Vec<&str> = hid_keycodes().keys().copied().collect();
            kc.sort_unstable();
            let mut cc: Vec<&str> = consumer_codes().keys().copied().collect();
            cc.sort_unstable();
            let mut ma: Vec<&str> = mouse_actions().keys().copied().collect();
            ma.sort_unstable();
            map.insert("keycodes".into(), serde_json::json!(kc));
            map.insert("consumer_codes".into(), serde_json::json!(cc));
            map.insert("mouse_actions".into(), serde_json::json!(ma));
        }
        obj
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum KeyTarget {
    Default,
    Disable,
    Key(u8),
    Combo { mod_mask: u8, code: u8 },
    Mouse(u8),
    Consumer(u16),
    Macro { macro_id: u8, repeat_mode: u8, repeat_count: u8 },
}

pub fn parse_key_target(spec: &str) -> Result<KeyTarget, String> {
    let raw = spec.trim();
    let upper = raw.to_uppercase();
    if upper == "DEFAULT" {
        return Ok(KeyTarget::Default);
    }
    if upper == "DISABLE" || upper == "NONE" {
        return Ok(KeyTarget::Disable);
    }
    if let Some(rest) = upper.strip_prefix("MACRO:") {
        let parts: Vec<&str> = rest.split(':').collect();
        let macro_id: u8 = parts[0].parse().map_err(|_| format!("Invalid macro_id: {raw}"))?;
        let repeat_mode: u8 = parts.get(1).and_then(|s| s.parse().ok()).unwrap_or(0);
        let repeat_count: u8 = parts.get(2).and_then(|s| s.parse().ok()).unwrap_or(1);
        return Ok(KeyTarget::Macro {
            macro_id,
            repeat_mode,
            repeat_count,
        });
    }
    let cc = consumer_codes();
    if let Some(&code) = cc.get(upper.as_str()) {
        return Ok(KeyTarget::Consumer(code));
    }
    let ma = mouse_actions();
    if let Some(&code) = ma.get(upper.as_str()) {
        return Ok(KeyTarget::Mouse(code));
    }
    let kc = hid_keycodes();
    if upper.contains('+') {
        let parts: Vec<&str> = upper.split('+').map(|p| p.trim()).filter(|p| !p.is_empty()).collect();
        let mm = modifier_masks();
        let mut mask = 0u8;
        for &m in &parts[..parts.len() - 1] {
            mask |= *mm.get(m).ok_or_else(|| format!("Unknown modifier {m:?} in {spec:?}"))?;
        }
        let last = parts[parts.len() - 1];
        let code = *kc
            .get(last)
            .ok_or_else(|| format!("Unknown keycode {last:?} in {spec:?}"))?;
        return Ok(KeyTarget::Combo {
            mod_mask: mask,
            code,
        });
    }
    if let Some(&code) = kc.get(upper.as_str()) {
        return Ok(KeyTarget::Key(code));
    }
    if let Some(hex) = upper.strip_prefix("0X") {
        if let Ok(code) = u8::from_str_radix(hex, 16) {
            return Ok(KeyTarget::Key(code));
        }
    }
    Err(format!("Unsupported key target: {spec:?}"))
}
