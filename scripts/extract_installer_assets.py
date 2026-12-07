#!/usr/bin/env python3
"""Extract reference binaries and configs from the official Betop installer."""

from __future__ import annotations

import json
import lzma
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

DEFAULT_INSTALLER = Path.home() / "Downloads" / "北通国风键盘助手 Driver-1.0.0.2.exe"
REPO_ROOT = Path(__file__).resolve().parent.parent
REVERSE_DIR = REPO_ROOT / "reverse"
LAYOUT_JSON_PATH = REPO_ROOT / "betop_kbd" / "data" / "betop84_layout.json"

SETUP1_START = 0xCDE00
SETUP1_END = 0x6C43AA

SLICE_SPECS = {
    "DeviceDriver.exe": (0x0, 0x1B8E00),
    "config.xml": (0x1B8E00, 901),
    "firmware_updater_v120.exe": (0x8C56E3, 0x221800),
}


def decompress_setup1(installer_path: Path) -> bytes:
    """Decompress the Inno Setup Setup1 LZMA solid stream."""
    data = installer_path.read_bytes()
    if data[SETUP1_START : SETUP1_START + 4] != b"zlb\x1a":
        raise ValueError("Unexpected Setup1 stream signature")
    props = data[SETUP1_START + 4 : SETUP1_START + 9]
    filters = [
        {
            "id": lzma.FILTER_LZMA1,
            "lc": props[0] % 9,
            "lp": (props[0] // 9) % 5,
            "pb": props[0] // 45,
            "dict_size": struct.unpack_from("<I", props, 1)[0],
        }
    ]
    return lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=filters).decompress(
        data[SETUP1_START + 9 : SETUP1_END]
    )


def extract_all(installer_path: Path = DEFAULT_INSTALLER) -> None:
    """Extract reference binaries, XMLs, language file, and build layout JSON."""
    REVERSE_DIR.mkdir(parents=True, exist_ok=True)
    dec = decompress_setup1(installer_path)

    for name, (off, length) in SLICE_SPECS.items():
        (REVERSE_DIR / name).write_bytes(dec[off : off + length])

    fw_exe = dec[0x8C56E3 : 0x8C56E3 + 0x221800]
    (REVERSE_DIR / "firmware_v120_sn32f290.bin").write_bytes(
        fw_exe[0x1B964C : 0x1B964C + 0x40000]
    )

    lan_bytes = dec[0xBC5A37 + 2 : 0xBC7CA3]
    lan_text = lan_bytes.decode("utf-16le", errors="replace")
    (REVERSE_DIR / "2052.lan").write_text(lan_text, encoding="utf-8")

    xml_end = dec.find(b"</device.info>", 0xBC7CA3) + len(b"</device.info>")
    xml_bytes = dec[0xBC7CA3:xml_end]
    xml_text = xml_bytes.decode("utf-8", errors="replace")
    (REVERSE_DIR / "rgb-keyboard.xml").write_text(xml_text, encoding="utf-8")

    build_layout_json(xml_text, lan_text, LAYOUT_JSON_PATH)


def build_layout_json(xml_text: str, lan_text: str, out_path: Path) -> dict:
    """Parse rgb-keyboard.xml and 2052.lan into betop84_layout.json."""
    lan_map: dict[int, str] = {}
    for line in lan_text.splitlines():
        m = re.match(r"^\s*(\d+)=(.*)$", line)
        if m:
            lan_map[int(m.group(1))] = m.group(2).strip()

    root = ET.fromstring(xml_text)
    menu = root.find("menu").attrib
    func = root.find("function").attrib
    fw = root.find("firmware").attrib
    delay_ms = int(root.find("cmd_delaytime").attrib["value"])
    light_cfg = root.find("light").attrib
    kbd_el = root.find("Keyboard")

    keys = []
    for key_el in kbd_el.find("KeyItems").findall("key"):
        a = key_el.attrib
        row_s, col_s = a["row_col"].split("#")
        keys.append(
            {
                "code": int(a["code"], 16),
                "code_hex": a["code"],
                "name": a["name"],
                "desc": a["desc"],
                "key_index": int(a["key_index"]),
                "light_index": int(a["light_index"]),
                "row": int(row_s),
                "col": int(col_s),
                "rect": {
                    "left": int(a["rect_left"]),
                    "top": int(a["rect_top"]),
                    "width": int(a["rect_width"]),
                    "height": int(a["rect_height"]),
                },
                "fnlayer_disable": int(a.get("fnlayer_disable", "0")) == 1,
            }
        )

    # 2052.lan entries 521..540 map to the 20 standard lighting modes (1..20)
    light_modes = []
    for idx, lan_id in enumerate(range(521, 541), start=1):
        light_modes.append(
            {
                "id": idx,
                "lan_id": lan_id,
                "name": lan_map.get(lan_id, f"Mode {idx}"),
            }
        )

    # 2052.lan entries 600..624 describe the 5 key response/debounce tiers
    debounce_tiers = []
    for tier in range(1, 6):
        base = 600 + (tier - 1) * 5
        debounce_tiers.append(
            {
                "level": tier,
                "title": lan_map.get(base, f"Tier {tier}"),
                "summary": lan_map.get(base + 1, ""),
            }
        )

    payload = {
        "device": {
            "name": "北通国风机械键盘 84",
            "vid": 0x05AC,
            "pid": 0x024F,
            "usage_page": 0xFF13,
            "usage": 0x0001,
            "firmware_version": int(fw["version"]),
            "cmd_delay_ms": delay_ms,
            "rows": int(kbd_el.attrib["row_count"]),
            "cols": int(kbd_el.attrib["col_count"]),
            "canvas": {
                "width": int(kbd_el.attrib["width"]),
                "height": int(kbd_el.attrib["height"]),
            },
            "features": {
                "fn_layer": int(func["fn_layer"]) == 1,
                "sleep_time": int(func["sleep_time"]) == 1,
                "key_respondtime": int(func["key_respondtime"]) == 1,
                "macro": int(menu["macro"]) == 1,
                "light_mode": int(menu["light_mode"]) == 1,
                "user_light": int(menu["user_light"]) == 1,
                "custom_light": int(menu["custom_light"]) == 1,
                "music": int(menu["music"]) == 1,
                "screen": int(menu["screen"]) == 1,
            },
            "light_defaults": {
                "mode": int(light_cfg["default_mode"]),
                "brightness": int(light_cfg["default_brightness"]),
                "speed": int(light_cfg["default_speed"]),
                "brightness_max": int(light_cfg["brightness_max"]),
                "speed_max": int(light_cfg["speed_max"]),
            },
        },
        "keys": keys,
        "light_modes": light_modes,
        "debounce_tiers": debounce_tiers,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


if __name__ == "__main__":
    extract_all()
    print(f"Extracted assets to {REVERSE_DIR} and wrote {LAYOUT_JSON_PATH}")
