"""Linux hidraw enumeration, HIDIOCSFEATURE/HIDIOCGFEATURE transport, and mock transport."""

from __future__ import annotations

import fcntl
import glob
import os
import platform
import select
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any

TARGET_VID = 0x05AC
TARGET_PID = 0x024F
TARGET_USAGE_PAGE = 0xFF13
TARGET_USAGE_PAGES = (0xFF13, 0xFF60)
REPORT_SIZE = 64
WIRE_SIZE = 65  # 1-byte Report ID (0x00) + 64-byte payload
DONGLE_REPORT_SIZE = 32
DONGLE_WIRE_SIZE = 33  # 1-byte Report ID (0x00) + 32-byte payload (with checksum at [32])
DONGLE_MAX_CHUNK = 28  # 32B payload = 3B header (cmd, len, sub) + 28B data + 1B checksum


def _ioc(direction: int, ioc_type: int, nr: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (ioc_type << 8) | nr


def hidiocsfeature(length: int) -> int:
    """Compute Linux HIDIOCSFEATURE(length) ioctl number."""
    return _ioc(3, ord("H"), 0x06, length)


def hidiocgfeature(length: int) -> int:
    """Compute Linux HIDIOCGFEATURE(length) ioctl number."""
    return _ioc(3, ord("H"), 0x07, length)


def extract_descriptor_info(desc: bytes) -> tuple[int | None, int | None, int | None, bool]:
    """Parse top-level Usage Page, Usage, max Report Count, and Feature flag."""
    i = 0
    usage_page: int | None = None
    usage: int | None = None
    max_report_count: int | None = None
    has_feature = False
    while i < len(desc):
        b = desc[i]
        i += 1
        if b == 0xFE:
            if i >= len(desc):
                break
            sz = desc[i]
            i += 2 + sz
            continue
        size = b & 3
        if size == 3:
            size = 4
        btype = (b >> 2) & 3
        btag = (b >> 4) & 0xF
        val = int.from_bytes(desc[i : i + size], "little") if size and i + size <= len(desc) else 0
        i += size
        if btype == 0 and btag == 0xB:
            has_feature = True
        elif btype == 1 and btag == 0 and usage_page is None:
            usage_page = val
        elif btype == 2 and btag == 0 and usage is None:
            usage = val
        elif btype == 1 and btag == 9:
            max_report_count = val if max_report_count is None else max(max_report_count, val)
    return usage_page, usage, max_report_count, has_feature


def extract_usage_page_and_usage(desc: bytes) -> tuple[int | None, int | None]:
    """Parse top-level Usage Page and Usage from a raw HID report descriptor."""
    usage_page, usage, _, _ = extract_descriptor_info(desc)
    return usage_page, usage


@dataclass(frozen=True)
class HidDeviceInfo:
    """Detected HID interface metadata from /sys/class/hidraw."""

    hidraw_path: str
    vid: int
    pid: int
    hid_name: str
    hid_phys: str
    driver: str
    usage_page: int | None
    usage: int | None
    accessible: bool
    report_count: int | None = None
    has_feature: bool = True

    @property
    def connection_mode(self) -> str:
        return "2.4g" if "2.4g" in self.hid_name.lower() else "usb"

    @property
    def is_vendor_config(self) -> bool:
        return self.vid == TARGET_VID and self.pid == TARGET_PID and self.usage_page in TARGET_USAGE_PAGES

    @property
    def use_24g_protocol(self) -> bool:
        return bool(
            self.usage_page == 0xFF60
            and (self.report_count == DONGLE_REPORT_SIZE or self.connection_mode == "2.4g")
        )


def build_24g_packet(cmd: int, length: int, sub: int, payload: bytes = b"") -> bytes:
    """Build a 33-byte 2.4G dongle wire packet with 8-bit checksum at byte 32."""
    if len(payload) > DONGLE_MAX_CHUNK:
        raise ValueError(f"2.4G payload exceeds {DONGLE_MAX_CHUNK} bytes: got {len(payload)}")
    buf = bytearray(DONGLE_WIRE_SIZE)
    buf[0] = 0x00
    buf[1] = cmd & 0xFF
    buf[2] = length & 0xFF
    buf[3] = sub & 0xFF
    buf[4 : 4 + len(payload)] = payload
    buf[32] = sum(buf[:32]) & 0xFF
    return bytes(buf)


def enumerate_devices(sys_hidraw_glob: str = "/sys/class/hidraw/hidraw*") -> list[HidDeviceInfo]:
    """Enumerate all Linux hidraw interfaces matching the target VID/PID."""
    devices: list[HidDeviceInfo] = []
    for sys_dir in sorted(glob.glob(sys_hidraw_glob)):
        name = os.path.basename(sys_dir)
        dev_dir = Path(sys_dir) / "device"
        uevent_path = dev_dir / "uevent"
        desc_path = dev_dir / "report_descriptor"
        if not uevent_path.exists():
            continue

        kv: dict[str, str] = {}
        for line in uevent_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                kv[k] = v

        hid_id = kv.get("HID_ID", "")
        parts = hid_id.split(":")
        if len(parts) != 3:
            continue
        vid = int(parts[1], 16)
        pid = int(parts[2], 16)
        if vid != TARGET_VID or pid != TARGET_PID:
            continue

        usage_page, usage, report_count, has_feature = (None, None, None, True)
        if desc_path.exists():
            usage_page, usage, report_count, has_feature = extract_descriptor_info(desc_path.read_bytes())

        hidraw_path = f"/dev/{name}"
        accessible = os.access(hidraw_path, os.R_OK | os.W_OK)
        devices.append(
            HidDeviceInfo(
                hidraw_path=hidraw_path,
                vid=vid,
                pid=pid,
                hid_name=kv.get("HID_NAME", ""),
                hid_phys=kv.get("HID_PHYS", ""),
                driver=kv.get("DRIVER", ""),
                usage_page=usage_page,
                usage=usage,
                accessible=accessible,
                report_count=report_count,
                has_feature=has_feature,
            )
        )
    return devices


def find_vendor_device(sys_hidraw_glob: str = "/sys/class/hidraw/hidraw*") -> HidDeviceInfo | None:
    """Find the vendor configuration hidraw interface (0xFF13 wired or 32B 0xFF60 MI_03 2.4G)."""
    candidates = [d for d in enumerate_devices(sys_hidraw_glob) if d.is_vendor_config]
    for d in candidates:
        if d.usage_page == 0xFF13:
            return d
    for d in candidates:
        if d.usage_page == 0xFF60 and d.report_count == DONGLE_REPORT_SIZE:
            return d
    for d in candidates:
        if d.usage_page == 0xFF60 and d.hid_phys.endswith("/input3"):
            return d
    return candidates[0] if candidates else None


def find_battery_device(sys_hidraw_glob: str = "/sys/class/hidraw/hidraw*") -> HidDeviceInfo | None:
    """Find the 2.4G dongle 32-byte 0xFF60 interface used for battery polling."""
    candidates = [d for d in enumerate_devices(sys_hidraw_glob) if d.connection_mode == "2.4g" and d.usage_page == 0xFF60]
    for d in candidates:
        if d.report_count == 32:
            return d
    for d in candidates:
        if d.hid_phys.endswith("/input3"):
            return d
    return None


def parse_battery_response(resp: bytes) -> dict[str, Any] | None:
    """Parse a 32B/64B response from 2.4G battery query (0x20 0x01)."""
    if len(resp) < 4 or resp[0] != 0x20 or resp[3] == 0:
        return None
    return {
        "level": min(100, int(resp[3])),
        "charging": bool(resp[2] == 1),
        "raw_hex": resp[:8].hex(),
    }


def query_battery_level(dev: HidDeviceInfo | None = None, timeout_s: float = 0.5) -> dict[str, Any]:
    """Query live battery percentage on 2.4G wireless mode via 0x20 0x01."""
    if dev is None:
        dev = find_battery_device()
    if dev is None:
        return {
            "supported": False,
            "available": False,
            "level": None,
            "charging": None,
            "reason": "仅 2.4G 无线模式下支持读取电量",
        }
    if not dev.accessible:
        return {
            "supported": True,
            "available": False,
            "level": None,
            "charging": None,
            "hidraw": dev.hidraw_path,
            "reason": "无权限读取 hidraw",
        }

    pkt_len = (dev.report_count or DONGLE_REPORT_SIZE) + 1
    if pkt_len == DONGLE_WIRE_SIZE:
        req_bytes = build_24g_packet(0x20, 0x01, 0x00)
    else:
        req = bytearray(pkt_len)
        req[0] = 0x00
        req[1] = 0x20
        req[2] = 0x01
        req_bytes = bytes(req)
    fd: int | None = None
    try:
        fd = os.open(dev.hidraw_path, os.O_RDWR)
        os.write(fd, req_bytes)
        ready, _, _ = select.select([fd], [], [], timeout_s)
        if not ready:
            return {
                "supported": True,
                "available": False,
                "level": None,
                "charging": None,
                "hidraw": dev.hidraw_path,
                "reason": "键盘未响应（可能处于休眠或已关机）",
            }
        resp = os.read(fd, 64)
        parsed = parse_battery_response(resp)
        if parsed is None:
            return {
                "supported": True,
                "available": False,
                "level": None,
                "charging": None,
                "hidraw": dev.hidraw_path,
                "reason": f"未返回有效电量数据 ({resp[:8].hex()})",
            }
        return {"supported": True, "available": True, "hidraw": dev.hidraw_path, **parsed}
    except OSError as exc:
        return {
            "supported": True,
            "available": False,
            "level": None,
            "charging": None,
            "hidraw": dev.hidraw_path,
            "reason": str(exc),
        }
    finally:
        if fd is not None:
            os.close(fd)


def get_hid_apple_fnmode() -> int | None:
    """Read /sys/module/hid_apple/parameters/fnmode if loaded."""
    p = Path("/sys/module/hid_apple/parameters/fnmode")
    if not p.exists():
        return None
    try:
        return int(p.read_text(encoding="utf-8").strip())
    except ValueError:
        return None


def get_hid_apple_swap_opt_cmd() -> int | None:
    """Read /sys/module/hid_apple/parameters/swap_opt_cmd if loaded."""
    p = Path("/sys/module/hid_apple/parameters/swap_opt_cmd")
    if not p.exists():
        return None
    try:
        return int(p.read_text(encoding="utf-8").strip())
    except ValueError:
        return None


def get_system_mode_info(
    host_os: str | None = None,
    fnmode: int | None = None,
    swap_opt_cmd: int | None = None,
) -> dict[str, Any]:
    """Determine effective Win/Mac system mode; Linux maps to Win mode when fnmode is 0 or 2."""
    os_name = host_os if host_os is not None else platform.system()
    if fnmode is None and os_name == "Linux":
        fnmode = get_hid_apple_fnmode()
    if swap_opt_cmd is None and os_name == "Linux":
        swap_opt_cmd = get_hid_apple_swap_opt_cmd()

    if os_name == "Darwin":
        mode, label, sublabel = "mac", "Mac 模式", "macOS 布局"
    elif os_name == "Linux":
        if fnmode in (1, 3):
            mode = "mac_hijacked"
            label = "Mac 映射异常"
            sublabel = "Linux (hid_apple 劫持了 F1–F12，建议设为 Win 模式)"
        elif swap_opt_cmd in (1, 2):
            mode = "mac"
            label = "Mac 键位"
            sublabel = "Linux (swap_opt_cmd 已启用)"
        else:
            mode = "win"
            label = "Win 模式"
            sublabel = "Linux 适用"
    else:
        mode, label, sublabel = "win", "Win 模式", "Windows 适用"

    return {
        "mode": mode,
        "label": label,
        "sublabel": sublabel,
        "host_os": os_name,
        "fnmode": fnmode,
        "swap_opt_cmd": swap_opt_cmd,
        "hardware_shortcuts": {"win": "Fn + W", "mac": "Fn + E"},
    }


class HidTransport(ABC):
    """Abstract 64-byte USB / 33-byte 2.4G HID transport."""

    is_24g: bool = False

    @abstractmethod
    def set_feature(self, payload64: bytes) -> None:
        """Send a 64-byte unnumbered feature report."""

    @abstractmethod
    def get_feature(self) -> bytes:
        """Read a 64-byte unnumbered feature report."""

    def send_24g_packet(self, wire33: bytes) -> bytes:
        """Send a 33-byte 2.4G dongle packet and wait for matching ACK."""
        raise NotImplementedError("2.4G packet transport is not supported by this transport")

    def close(self) -> None:
        """Release any open file descriptors."""


class LinuxHidrawTransport(HidTransport):
    """Direct Linux /dev/hidrawX transport (Feature Report for 0xFF13, 33B Output/Input for 2.4G 0xFF60)."""

    def __init__(self, hidraw_path: str, use_output_report: bool = False, is_24g: bool = False) -> None:
        self.hidraw_path = hidraw_path
        self.use_output_report = use_output_report
        self.is_24g = is_24g
        try:
            self._fd = os.open(hidraw_path, os.O_RDWR)
        except PermissionError as exc:
            raise PermissionError(
                f"Permission denied opening {hidraw_path}. "
                "Install linux/99-betop-guofeng-kbd.rules via scripts/install_linux_rules.sh."
            ) from exc

    def set_feature(self, payload64: bytes) -> None:
        if len(payload64) != REPORT_SIZE:
            raise ValueError(f"Expected {REPORT_SIZE}-byte payload, got {len(payload64)}")
        buf = bytearray(WIRE_SIZE)
        buf[0] = 0x00
        buf[1:] = payload64
        if self.use_output_report:
            os.write(self._fd, bytes(buf))
        else:
            fcntl.ioctl(self._fd, hidiocsfeature(WIRE_SIZE), buf, True)

    def get_feature(self) -> bytes:
        if self.use_output_report:
            ready, _, _ = select.select([self._fd], [], [], 0.12)
            if ready:
                data = os.read(self._fd, REPORT_SIZE)
                return data[:REPORT_SIZE].ljust(REPORT_SIZE, b"\x00")
            return bytes(REPORT_SIZE)
        buf = bytearray(WIRE_SIZE)
        buf[0] = 0x00
        fcntl.ioctl(self._fd, hidiocgfeature(WIRE_SIZE), buf, True)
        return bytes(buf[1:])

    def send_24g_packet(self, wire33: bytes) -> bytes:
        if len(wire33) != DONGLE_WIRE_SIZE:
            raise ValueError(f"Expected {DONGLE_WIRE_SIZE}-byte 2.4G wire packet, got {len(wire33)}")
        # Drain any stale buffered input (e.g. an earlier battery response) before writing.
        while True:
            ready, _, _ = select.select([self._fd], [], [], 0.0)
            if not ready:
                break
            os.read(self._fd, 64)

        try:
            os.write(self._fd, wire33)
        except OSError:
            time.sleep(0.01)
            os.write(self._fd, wire33)

        time.sleep(0.005)
        for _ in range(20):
            ready, _, _ = select.select([self._fd], [], [], 0.02)
            if ready:
                resp = os.read(self._fd, 64)
                if len(resp) >= 3 and resp[0] == wire33[1] and resp[1] == wire33[2] and resp[2] == wire33[3]:
                    return resp
            time.sleep(0.01)

        raise TimeoutError(
            f"2.4G 键盘未确认命令 0x{wire33[1]:02X} (请确认键盘处于 2.4G 模式且未休眠)"
        )

    def close(self) -> None:
        if getattr(self, "_fd", None) is not None:
            os.close(self._fd)
            self._fd = None  # type: ignore[assignment]

    def __enter__(self) -> "LinuxHidrawTransport":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class MockHidTransport(HidTransport):
    """In-memory transport for --dry-run, tests, and Web UI preview mode."""

    def __init__(self, busy_responses: int = 0, is_24g: bool = False) -> None:
        self.sent_packets: list[bytes] = []
        self._busy_remaining = busy_responses
        self.is_24g = is_24g

    def set_feature(self, payload64: bytes) -> None:
        if len(payload64) != REPORT_SIZE:
            raise ValueError(f"Expected {REPORT_SIZE}-byte payload, got {len(payload64)}")
        self.sent_packets.append(bytes(payload64))

    def get_feature(self) -> bytes:
        resp = bytearray(REPORT_SIZE)
        if self._busy_remaining > 0:
            self._busy_remaining -= 1
            resp[0] = 0xFF
        else:
            resp[0] = 0x00
        return bytes(resp)

    def send_24g_packet(self, wire33: bytes) -> bytes:
        if len(wire33) != DONGLE_WIRE_SIZE:
            raise ValueError(f"Expected {DONGLE_WIRE_SIZE}-byte 2.4G wire packet, got {len(wire33)}")
        self.sent_packets.append(bytes(wire33))
        return wire33[1:4] + bytes(DONGLE_REPORT_SIZE - 3)
