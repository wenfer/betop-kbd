use serde::Serialize;

#[cfg(target_os = "linux")]
mod linux;
#[cfg(not(target_os = "linux"))]
mod hidapi_backend;

#[cfg(target_os = "linux")]
pub use linux::{
    enumerate_devices, find_vendor_device, get_hid_apple_fnmode, get_hid_apple_swap_opt_cmd,
    query_battery_level, LinuxHidrawTransport as PlatformTransport,
};
#[cfg(not(target_os = "linux"))]
pub use hidapi_backend::{
    enumerate_devices, find_vendor_device, query_battery_level,
    HidApiTransport as PlatformTransport,
};

pub const TARGET_VID: u16 = 0x05AC;
pub const TARGET_PID: u16 = 0x024F;
pub const REPORT_SIZE: usize = 64;
pub const WIRE_SIZE: usize = 65;
pub const DONGLE_REPORT_SIZE: usize = 32;
pub const DONGLE_WIRE_SIZE: usize = 33;
pub const DONGLE_MAX_CHUNK: usize = 28;

#[derive(Debug, Clone, Serialize)]
pub struct HidDeviceInfo {
    pub hidraw_path: String,
    pub vid: u16,
    pub pid: u16,
    pub hid_name: String,
    pub hid_phys: String,
    pub driver: String,
    pub usage_page: Option<u16>,
    pub usage: Option<u16>,
    pub accessible: bool,
    pub report_count: Option<usize>,
    pub has_feature: bool,
    pub interface_number: i32,
}

impl HidDeviceInfo {
    pub fn connection_mode(&self) -> &'static str {
        if self.hid_name.to_lowercase().contains("2.4g") {
            "2.4g"
        } else {
            "usb"
        }
    }

    pub fn is_vendor_config(&self) -> bool {
        self.vid == TARGET_VID
            && self.pid == TARGET_PID
            && matches!(self.usage_page, Some(0xFF13) | Some(0xFF60))
    }

    pub fn use_24g_protocol(&self) -> bool {
        self.usage_page == Some(0xFF60)
            && (self.report_count == Some(DONGLE_REPORT_SIZE) || self.connection_mode() == "2.4g")
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct BatteryStatus {
    pub supported: bool,
    pub available: bool,
    pub level: Option<u8>,
    pub charging: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hidraw: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub raw_hex: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub reason: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub mock: Option<bool>,
}

#[derive(Debug, Clone, Serialize)]
pub struct SystemModeInfo {
    pub mode: String,
    pub label: String,
    pub sublabel: String,
    pub host_os: String,
    pub fnmode: Option<i32>,
    pub swap_opt_cmd: Option<i32>,
}

pub fn get_system_mode_info() -> SystemModeInfo {
    #[cfg(target_os = "macos")]
    {
        return SystemModeInfo {
            mode: "mac".into(),
            label: "Mac 模式".into(),
            sublabel: "macOS 布局".into(),
            host_os: "Darwin".into(),
            fnmode: None,
            swap_opt_cmd: None,
        };
    }
    #[cfg(target_os = "windows")]
    {
        return SystemModeInfo {
            mode: "win".into(),
            label: "Win 模式".into(),
            sublabel: "Windows 适用".into(),
            host_os: "Windows".into(),
            fnmode: None,
            swap_opt_cmd: None,
        };
    }
    #[cfg(target_os = "linux")]
    {
        let fnmode = get_hid_apple_fnmode();
        let swap_opt_cmd = get_hid_apple_swap_opt_cmd();
        let (mode, label, sublabel) = if matches!(fnmode, Some(1) | Some(3)) {
            (
                "mac_hijacked",
                "Mac 映射异常",
                "Linux (hid_apple 劫持了 F1–F12，建议设为 Win 模式)",
            )
        } else if matches!(swap_opt_cmd, Some(1) | Some(2)) {
            ("mac", "Mac 键位", "Linux (swap_opt_cmd 已启用)")
        } else {
            ("win", "Win 模式", "Linux 适用")
        };
        SystemModeInfo {
            mode: mode.into(),
            label: label.into(),
            sublabel: sublabel.into(),
            host_os: "Linux".into(),
            fnmode,
            swap_opt_cmd,
        }
    }
}

pub fn build_24g_packet(cmd: u8, length: u8, sub: u8, payload: &[u8]) -> Result<[u8; DONGLE_WIRE_SIZE], String> {
    if payload.len() > DONGLE_MAX_CHUNK {
        return Err(format!(
            "2.4G payload exceeds {DONGLE_MAX_CHUNK} bytes: got {}",
            payload.len()
        ));
    }
    let mut buf = [0u8; DONGLE_WIRE_SIZE];
    buf[0] = 0x00;
    buf[1] = cmd;
    buf[2] = length;
    buf[3] = sub;
    buf[4..4 + payload.len()].copy_from_slice(payload);
    let csum: u32 = buf[..32].iter().map(|&b| b as u32).sum();
    buf[32] = (csum & 0xFF) as u8;
    Ok(buf)
}

pub fn parse_battery_response(resp: &[u8]) -> Option<(u8, bool, String)> {
    if resp.len() < 4 || resp[0] != 0x20 || resp[3] == 0 {
        return None;
    }
    let level = resp[3].min(100);
    let charging = resp[2] == 1;
    let hex_len = resp.len().min(8);
    let raw_hex = resp[..hex_len]
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect::<String>();
    Some((level, charging, raw_hex))
}

pub fn extract_descriptor_info(desc: &[u8]) -> (Option<u16>, Option<u16>, Option<usize>, bool) {
    let mut i = 0usize;
    let mut usage_page: Option<u16> = None;
    let mut usage: Option<u16> = None;
    let mut max_report_count: Option<usize> = None;
    let mut has_feature = false;

    while i < desc.len() {
        let b = desc[i];
        i += 1;
        if b == 0xFE {
            if i >= desc.len() {
                break;
            }
            let sz = desc[i] as usize;
            i = i.saturating_add(2 + sz);
            continue;
        }
        let size = match b & 3 {
            3 => 4usize,
            n => n as usize,
        };
        let btype = (b >> 2) & 3;
        let btag = (b >> 4) & 0x0F;
        let mut val: u32 = 0;
        if size > 0 && i + size <= desc.len() {
            for idx in 0..size {
                val |= (desc[i + idx] as u32) << (8 * idx);
            }
        }
        i = i.saturating_add(size);

        if btype == 0 && btag == 0x0B {
            has_feature = true;
        } else if btype == 1 && btag == 0 && usage_page.is_none() {
            usage_page = Some(val as u16);
        } else if btype == 2 && btag == 0 && usage.is_none() {
            usage = Some(val as u16);
        } else if btype == 1 && btag == 9 {
            let cnt = val as usize;
            max_report_count = Some(max_report_count.map_or(cnt, |m| m.max(cnt)));
        }
    }
    (usage_page, usage, max_report_count, has_feature)
}

pub trait HidTransport {
    fn is_24g(&self) -> bool;
    fn set_feature(&mut self, payload64: &[u8]) -> Result<(), String>;
    fn get_feature(&mut self) -> Result<Vec<u8>, String>;
    fn send_24g_packet(&mut self, wire33: &[u8]) -> Result<Vec<u8>, String>;
}

pub struct MockHidTransport {
    pub sent_packets: Vec<Vec<u8>>,
    pub busy_remaining: usize,
    pub is_24g_mode: bool,
}

impl MockHidTransport {
    pub fn new(busy_responses: usize, is_24g_mode: bool) -> Self {
        Self {
            sent_packets: Vec::new(),
            busy_remaining: busy_responses,
            is_24g_mode,
        }
    }
}

impl HidTransport for MockHidTransport {
    fn is_24g(&self) -> bool {
        self.is_24g_mode
    }

    fn set_feature(&mut self, payload64: &[u8]) -> Result<(), String> {
        if payload64.len() != REPORT_SIZE {
            return Err(format!("Expected {REPORT_SIZE}-byte payload, got {}", payload64.len()));
        }
        self.sent_packets.push(payload64.to_vec());
        Ok(())
    }

    fn get_feature(&mut self) -> Result<Vec<u8>, String> {
        let mut resp = vec![0u8; REPORT_SIZE];
        if self.busy_remaining > 0 {
            self.busy_remaining -= 1;
            resp[0] = 0xFF;
        }
        Ok(resp)
    }

    fn send_24g_packet(&mut self, wire33: &[u8]) -> Result<Vec<u8>, String> {
        if wire33.len() != DONGLE_WIRE_SIZE {
            return Err(format!("Expected {DONGLE_WIRE_SIZE}-byte 2.4G wire packet, got {}", wire33.len()));
        }
        self.sent_packets.push(wire33.to_vec());
        let mut resp = vec![0u8; DONGLE_REPORT_SIZE];
        resp[0..3].copy_from_slice(&wire33[1..4]);
        Ok(resp)
    }
}
