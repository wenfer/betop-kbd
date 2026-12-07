use super::{
    build_24g_packet, extract_descriptor_info, parse_battery_response, BatteryStatus, HidDeviceInfo,
    HidTransport, DONGLE_REPORT_SIZE, DONGLE_WIRE_SIZE, REPORT_SIZE, TARGET_PID, TARGET_VID,
    WIRE_SIZE,
};
use std::collections::HashMap;
use std::fs::{self, OpenOptions};
use std::os::unix::io::AsRawFd;
use std::path::Path;
use std::thread;
use std::time::Duration;

fn ioc(dir: u32, ioc_type: u8, nr: u8, size: u32) -> libc::Ioctl {
    (((dir) << 30) | ((size) << 16) | ((ioc_type as u32) << 8) | (nr as u32)) as libc::Ioctl
}

fn hidiocsfeature(len: usize) -> libc::Ioctl {
    ioc(3, b'H', 0x06, len as u32)
}

fn hidiocgfeature(len: usize) -> libc::Ioctl {
    ioc(3, b'H', 0x07, len as u32)
}

pub fn get_hid_apple_fnmode() -> Option<i32> {
    fs::read_to_string("/sys/module/hid_apple/parameters/fnmode")
        .ok()
        .and_then(|s| s.trim().parse::<i32>().ok())
}

pub fn get_hid_apple_swap_opt_cmd() -> Option<i32> {
    fs::read_to_string("/sys/module/hid_apple/parameters/swap_opt_cmd")
        .ok()
        .and_then(|s| s.trim().parse::<i32>().ok())
}

fn check_rw_access(path: &str) -> bool {
    let Ok(c_path) = std::ffi::CString::new(path) else {
        return false;
    };
    unsafe { libc::access(c_path.as_ptr(), libc::R_OK | libc::W_OK) == 0 }
}

pub fn enumerate_devices() -> Vec<HidDeviceInfo> {
    let mut devices = Vec::new();
    let Ok(entries) = fs::read_dir("/sys/class/hidraw") else {
        return devices;
    };
    let mut names: Vec<String> = entries
        .flatten()
        .filter_map(|e| e.file_name().into_string().ok())
        .filter(|n| n.starts_with("hidraw"))
        .collect();
    names.sort();

    for name in names {
        let dev_dir = Path::new("/sys/class/hidraw").join(&name).join("device");
        let Ok(uevent) = fs::read_to_string(dev_dir.join("uevent")) else {
            continue;
        };
        let mut kv: HashMap<&str, &str> = HashMap::new();
        for line in uevent.lines() {
            if let Some((k, v)) = line.split_once('=') {
                kv.insert(k, v);
            }
        }
        let hid_id = kv.get("HID_ID").copied().unwrap_or("");
        let parts: Vec<&str> = hid_id.split(':').collect();
        if parts.len() != 3 {
            continue;
        }
        let Ok(vid) = u16::from_str_radix(parts[1], 16) else {
            continue;
        };
        let Ok(pid) = u16::from_str_radix(parts[2], 16) else {
            continue;
        };
        if vid != TARGET_VID || pid != TARGET_PID {
            continue;
        }

        let (usage_page, usage, report_count, has_feature) =
            if let Ok(desc) = fs::read(dev_dir.join("report_descriptor")) {
                extract_descriptor_info(&desc)
            } else {
                (None, None, None, true)
            };

        let hidraw_path = format!("/dev/{name}");
        let accessible = check_rw_access(&hidraw_path);
        let hid_phys = kv.get("HID_PHYS").copied().unwrap_or("").to_string();
        let iface = hid_phys
            .rsplit("/input")
            .next()
            .and_then(|s| s.parse::<i32>().ok())
            .unwrap_or(-1);

        devices.push(HidDeviceInfo {
            hidraw_path,
            vid,
            pid,
            hid_name: kv.get("HID_NAME").copied().unwrap_or("").to_string(),
            hid_phys,
            driver: kv.get("DRIVER").copied().unwrap_or("").to_string(),
            usage_page,
            usage,
            accessible,
            report_count,
            has_feature,
            interface_number: iface,
        });
    }
    devices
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
        .find(|d| d.usage_page == Some(0xFF60) && d.report_count == Some(DONGLE_REPORT_SIZE))
    {
        return Some(d.clone());
    }
    if let Some(d) = candidates
        .iter()
        .find(|d| d.usage_page == Some(0xFF60) && d.hid_phys.ends_with("/input3"))
    {
        return Some(d.clone());
    }
    candidates.into_iter().next()
}

pub fn find_battery_device() -> Option<HidDeviceInfo> {
    let candidates: Vec<HidDeviceInfo> = enumerate_devices()
        .into_iter()
        .filter(|d| d.connection_mode() == "2.4g" && d.usage_page == Some(0xFF60))
        .collect();
    if let Some(d) = candidates.iter().find(|d| d.report_count == Some(DONGLE_REPORT_SIZE)) {
        return Some(d.clone());
    }
    candidates
        .into_iter()
        .find(|d| d.hid_phys.ends_with("/input3"))
}

fn poll_read_fd(fd: libc::c_int, timeout_ms: i32) -> Option<Vec<u8>> {
    let mut pfd = libc::pollfd {
        fd,
        events: libc::POLLIN,
        revents: 0,
    };
    let rc = unsafe { libc::poll(&mut pfd, 1, timeout_ms) };
    if rc > 0 && (pfd.revents & libc::POLLIN) != 0 {
        let mut buf = vec![0u8; 64];
        let n = unsafe { libc::read(fd, buf.as_mut_ptr() as *mut libc::c_void, buf.len()) };
        if n > 0 {
            buf.truncate(n as usize);
            return Some(buf);
        }
    }
    None
}

pub fn query_battery_level() -> BatteryStatus {
    let Some(dev) = find_battery_device() else {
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
    if !dev.accessible {
        return BatteryStatus {
            supported: true,
            available: false,
            level: None,
            charging: None,
            hidraw: Some(dev.hidraw_path),
            raw_hex: None,
            reason: Some("无权限读取 hidraw".into()),
            mock: None,
        };
    }

    let Ok(file) = OpenOptions::new().read(true).write(true).open(&dev.hidraw_path) else {
        return BatteryStatus {
            supported: true,
            available: false,
            level: None,
            charging: None,
            hidraw: Some(dev.hidraw_path),
            raw_hex: None,
            reason: Some("打开 hidraw 失败".into()),
            mock: None,
        };
    };

    let fd = file.as_raw_fd();
    let req = match build_24g_packet(0x20, 0x01, 0x00, &[]) {
        Ok(p) => p,
        Err(e) => {
            return BatteryStatus {
                supported: true,
                available: false,
                level: None,
                charging: None,
                hidraw: Some(dev.hidraw_path),
                raw_hex: None,
                reason: Some(e),
                mock: None,
            };
        }
    };
    let written = unsafe { libc::write(fd, req.as_ptr() as *const libc::c_void, req.len()) };
    if written < 0 {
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

    let Some(resp) = poll_read_fd(fd, 500) else {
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
    };

    if let Some((level, charging, raw_hex)) = parse_battery_response(&resp) {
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

pub struct LinuxHidrawTransport {
    file: std::fs::File,
    use_output_report: bool,
    is_24g_mode: bool,
}

impl LinuxHidrawTransport {
    pub fn open(dev: &HidDeviceInfo) -> Result<Self, String> {
        let file = OpenOptions::new()
            .read(true)
            .write(true)
            .open(&dev.hidraw_path)
            .map_err(|e| {
                format!(
                    "无法打开 {}: {}（请安装 .deb 或运行 scripts/install_linux_rules.sh）",
                    dev.hidraw_path, e
                )
            })?;
        Ok(Self {
            file,
            use_output_report: !dev.has_feature,
            is_24g_mode: dev.use_24g_protocol(),
        })
    }
}

impl HidTransport for LinuxHidrawTransport {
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
        let fd = self.file.as_raw_fd();
        if self.use_output_report {
            let n = unsafe { libc::write(fd, buf.as_ptr() as *const libc::c_void, buf.len()) };
            if n < 0 {
                return Err(format!("hidraw write failed: {}", std::io::Error::last_os_error()));
            }
        } else {
            let rc = unsafe { libc::ioctl(fd, hidiocsfeature(WIRE_SIZE), buf.as_mut_ptr()) };
            if rc < 0 {
                return Err(format!("HIDIOCSFEATURE failed: {}", std::io::Error::last_os_error()));
            }
        }
        Ok(())
    }

    fn get_feature(&mut self) -> Result<Vec<u8>, String> {
        let fd = self.file.as_raw_fd();
        if self.use_output_report {
            if let Some(mut data) = poll_read_fd(fd, 120) {
                data.resize(REPORT_SIZE, 0);
                return Ok(data);
            }
            return Ok(vec![0u8; REPORT_SIZE]);
        }
        let mut buf = [0u8; WIRE_SIZE];
        buf[0] = 0x00;
        let rc = unsafe { libc::ioctl(fd, hidiocgfeature(WIRE_SIZE), buf.as_mut_ptr()) };
        if rc < 0 {
            return Err(format!("HIDIOCGFEATURE failed: {}", std::io::Error::last_os_error()));
        }
        Ok(buf[1..].to_vec())
    }

    fn send_24g_packet(&mut self, wire33: &[u8]) -> Result<Vec<u8>, String> {
        if wire33.len() != DONGLE_WIRE_SIZE {
            return Err(format!("Expected {DONGLE_WIRE_SIZE}-byte 2.4G wire packet, got {}", wire33.len()));
        }
        let fd = self.file.as_raw_fd();
        while poll_read_fd(fd, 0).is_some() {}

        let mut rc = unsafe { libc::write(fd, wire33.as_ptr() as *const libc::c_void, wire33.len()) };
        if rc < 0 {
            thread::sleep(Duration::from_millis(10));
            rc = unsafe { libc::write(fd, wire33.as_ptr() as *const libc::c_void, wire33.len()) };
            if rc < 0 {
                return Err(format!("2.4G write failed: {}", std::io::Error::last_os_error()));
            }
        }

        thread::sleep(Duration::from_millis(5));
        for _ in 0..20 {
            if let Some(resp) = poll_read_fd(fd, 20) {
                if resp.len() >= 3 && resp[0] == wire33[1] && resp[1] == wire33[2] && resp[2] == wire33[3] {
                    return Ok(resp);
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
