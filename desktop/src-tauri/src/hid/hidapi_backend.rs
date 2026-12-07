use super::{
    build_24g_packet, parse_battery_response, BatteryStatus, HidDeviceInfo, HidTransport,
    DONGLE_REPORT_SIZE, DONGLE_WIRE_SIZE, REPORT_SIZE, TARGET_PID, TARGET_VID, WIRE_SIZE,
};
use hidapi::{HidApi, HidDevice};
use std::thread;
use std::time::Duration;

pub fn enumerate_devices() -> Vec<HidDeviceInfo> {
    let Ok(api) = HidApi::new() else {
        return Vec::new();
    };
    api.device_list()
        .filter(|d| d.vendor_id() == TARGET_VID && d.product_id() == TARGET_PID)
        .map(|d| {
            let up = d.usage_page();
            let usage = d.usage();
            let iface = d.interface_number();
            let hid_name = d.product_string().unwrap_or("Betop Guofeng 84").to_string();
            let is_24g = hid_name.to_lowercase().contains("2.4g");
            let report_count = if up == 0xFF13 {
                Some(REPORT_SIZE)
            } else if up == 0xFF60 && iface == 3 {
                Some(DONGLE_REPORT_SIZE)
            } else if up == 0xFF60 {
                Some(REPORT_SIZE)
            } else {
                None
            };
            HidDeviceInfo {
                hidraw_path: d.path().to_string_lossy().into_owned(),
                vid: d.vendor_id(),
                pid: d.product_id(),
                hid_name,
                hid_phys: format!("interface:{iface}"),
                driver: if is_24g { "hidapi-2.4g".into() } else { "hidapi-usb".into() },
                usage_page: Some(up),
                usage: Some(usage),
                accessible: true,
                report_count,
                has_feature: up == 0xFF13,
                interface_number: iface,
            }
        })
        .collect()
}

pub fn find_vendor_device() -> Option<HidDeviceInfo> {
    let candidates: Vec<HidDeviceInfo> = enumerate_devices()
        .into_iter()
        .filter(|d| d.is_vendor_config())
        .collect();
    if let Some(d) = candidates.iter().find(|d| d.usage_page == Some(0xFF13)) {
        return Some(d.clone());
    }
    if let Some(d) = candidates
        .iter()
        .find(|d| d.usage_page == Some(0xFF60) && d.interface_number == 3)
    {
        return Some(d.clone());
    }
    if let Some(d) = candidates
        .iter()
        .find(|d| d.usage_page == Some(0xFF60) && d.usage == Some(0x61))
    {
        return Some(d.clone());
    }
    candidates.into_iter().next()
}

pub fn query_battery_level() -> BatteryStatus {
    let candidates: Vec<HidDeviceInfo> = enumerate_devices()
        .into_iter()
        .filter(|d| d.connection_mode() == "2.4g" && d.usage_page == Some(0xFF60))
        .collect();
    let dev = candidates
        .iter()
        .find(|d| d.interface_number == 3)
        .or_else(|| candidates.first())
        .cloned();
    let Some(dev) = dev else {
        return BatteryStatus {
            supported: false,
            available: false,
            level: None,
            charging: None,
            hidraw: None,
            raw_hex: None,
            reason: Some("仅 2.4G 无线模式下支持读取电量".into()),
            mock: None,
        };
    };

    let Ok(api) = HidApi::new() else {
        return BatteryStatus {
            supported: true,
            available: false,
            level: None,
            charging: None,
            hidraw: Some(dev.hidraw_path),
            raw_hex: None,
            reason: Some("初始化 HidApi 失败".into()),
            mock: None,
        };
    };
    let Ok(c_path) = std::ffi::CString::new(dev.hidraw_path.as_str()) else {
        return BatteryStatus {
            supported: true,
            available: false,
            level: None,
            charging: None,
            hidraw: Some(dev.hidraw_path),
            raw_hex: None,
            reason: Some("无效的 HID 设备路径".into()),
            mock: None,
        };
    };
    let Ok(handle) = api.open_path(&c_path) else {
        return BatteryStatus {
            supported: true,
            available: false,
            level: None,
            charging: None,
            hidraw: Some(dev.hidraw_path),
            raw_hex: None,
            reason: Some("无权限打开 HID 设备（macOS 请在隐私与安全性中授予输入监控权限）".into()),
            mock: None,
        };
    };

    let req = build_24g_packet(0x20, 0x01, 0x00, &[]).expect("valid battery packet");
    if handle.write(&req).is_err() {
        return BatteryStatus {
            supported: true,
            available: false,
            level: None,
            charging: None,
            hidraw: Some(dev.hidraw_path),
            raw_hex: None,
            reason: Some("写入电量查询报文失败".into()),
            mock: None,
        };
    }

    let mut resp = [0u8; 64];
    let Ok(n) = handle.read_timeout(&mut resp, 500) else {
        return BatteryStatus {
            supported: true,
            available: false,
            level: None,
            charging: None,
            hidraw: Some(dev.hidraw_path),
            raw_hex: None,
            reason: Some("读取电量超时".into()),
            mock: None,
        };
    };
    if n == 0 {
        return BatteryStatus {
            supported: true,
            available: false,
            level: None,
            charging: None,
            hidraw: Some(dev.hidraw_path),
            raw_hex: None,
            reason: Some("键盘未响应（可能处于休眠或已关机）".into()),
            mock: None,
        };
    }

    if let Some((level, charging, raw_hex)) = parse_battery_response(&resp[..n]) {
        BatteryStatus {
            supported: true,
            available: true,
            level: Some(level),
            charging: Some(charging),
            hidraw: Some(dev.hidraw_path),
            raw_hex: Some(raw_hex),
            reason: None,
            mock: None,
        }
    } else {
        BatteryStatus {
            supported: true,
            available: false,
            level: None,
            charging: None,
            hidraw: Some(dev.hidraw_path),
            raw_hex: None,
            reason: Some("未返回有效电量数据".into()),
            mock: None,
        }
    }
}

pub struct HidApiTransport {
    device: HidDevice,
    is_24g_mode: bool,
}

impl HidApiTransport {
    pub fn open(dev: &HidDeviceInfo) -> Result<Self, String> {
        let api = HidApi::new().map_err(|e| format!("HidApi init failed: {e}"))?;
        let c_path = std::ffi::CString::new(dev.hidraw_path.as_str())
            .map_err(|e| format!("Invalid HID path: {e}"))?;
        let device = api
            .open_path(&c_path)
            .map_err(|e| format!("打开 HID 设备失败: {e}"))?;
        Ok(Self {
            device,
            is_24g_mode: dev.use_24g_protocol(),
        })
    }
}

impl HidTransport for HidApiTransport {
    fn is_24g(&self) -> bool {
        self.is_24g_mode
    }

    fn set_feature(&mut self, payload64: &[u8]) -> Result<(), String> {
        if payload64.len() != REPORT_SIZE {
            return Err(format!("Expected {REPORT_SIZE}-byte payload, got {}", payload64.len()));
        }
        let mut buf = [0u8; WIRE_SIZE];
        buf[0] = 0x00;
        buf[1..].copy_from_slice(payload64);
        self.device
            .send_feature_report(&buf)
            .map_err(|e| format!("send_feature_report failed: {e}"))
    }

    fn get_feature(&mut self) -> Result<Vec<u8>, String> {
        let mut buf = [0u8; WIRE_SIZE];
        buf[0] = 0x00;
        let n = self
            .device
            .get_feature_report(&mut buf)
            .map_err(|e| format!("get_feature_report failed: {e}"))?;
        if n <= 1 {
            return Ok(vec![0u8; REPORT_SIZE]);
        }
        Ok(buf[1..n.min(WIRE_SIZE)].to_vec())
    }

    fn send_24g_packet(&mut self, wire33: &[u8]) -> Result<Vec<u8>, String> {
        if wire33.len() != DONGLE_WIRE_SIZE {
            return Err(format!("Expected {DONGLE_WIRE_SIZE}-byte 2.4G wire packet, got {}", wire33.len()));
        }
        let mut drain = [0u8; 64];
        while matches!(self.device.read_timeout(&mut drain, 0), Ok(n) if n > 0) {}

        if self.device.write(wire33).is_err() {
            thread::sleep(Duration::from_millis(10));
            self.device
                .write(wire33)
                .map_err(|e| format!("2.4G HID write failed: {e}"))?;
        }

        thread::sleep(Duration::from_millis(5));
        let mut resp = [0u8; 64];
        for _ in 0..20 {
            if let Ok(n) = self.device.read_timeout(&mut resp, 20) {
                if n >= 3 && resp[0] == wire33[1] && resp[1] == wire33[2] && resp[2] == wire33[3] {
                    return Ok(resp[..n].to_vec());
                }
            }
            thread::sleep(Duration::from_millis(10));
        }

        Err(format!(
            "2.4G 键盘未确认命令 0x{:02X} (请确认键盘处于 2.4G 模式且未休眠)",
            wire33[1]
        ))
    }
}
