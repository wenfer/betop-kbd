"""Keyboard layout, key lookup, and HID keycode tables."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DATA_PATH = Path(__file__).resolve().parent / "data" / "betop84_layout.json"

# Standard USB HID Keyboard/Keypad Usage Page (0x07) codes
HID_KEYCODES: dict[str, int] = {
    "NONE": 0x00,
    "A": 0x04, "B": 0x05, "C": 0x06, "D": 0x07, "E": 0x08, "F": 0x09,
    "G": 0x0A, "H": 0x0B, "I": 0x0C, "J": 0x0D, "K": 0x0E, "L": 0x0F,
    "M": 0x10, "N": 0x11, "O": 0x12, "P": 0x13, "Q": 0x14, "R": 0x15,
    "S": 0x16, "T": 0x17, "U": 0x18, "V": 0x19, "W": 0x1A, "X": 0x1B,
    "Y": 0x1C, "Z": 0x1D,
    "1": 0x1E, "2": 0x1F, "3": 0x20, "4": 0x21, "5": 0x22,
    "6": 0x23, "7": 0x24, "8": 0x25, "9": 0x26, "0": 0x27,
    "ENTER": 0x28, "ESC": 0x29, "BACKSPACE": 0x2A, "TAB": 0x2B, "SPACE": 0x2C,
    "MINUS": 0x2D, "EQUAL": 0x2E, "LBRACKET": 0x2F, "RBRACKET": 0x30,
    "BACKSLASH": 0x31, "SEMICOLON": 0x33, "QUOTE": 0x34, "GRAVE": 0x35,
    "COMMA": 0x36, "DOT": 0x37, "SLASH": 0x38, "CAPSLOCK": 0x39,
    "F1": 0x3A, "F2": 0x3B, "F3": 0x3C, "F4": 0x3D, "F5": 0x3E, "F6": 0x3F,
    "F7": 0x40, "F8": 0x41, "F9": 0x42, "F10": 0x43, "F11": 0x44, "F12": 0x45,
    "PRINTSCREEN": 0x46, "SCROLLLOCK": 0x47, "PAUSE": 0x48,
    "INSERT": 0x49, "HOME": 0x4A, "PAGEUP": 0x4B,
    "DELETE": 0x4C, "END": 0x4D, "PAGEDOWN": 0x4E,
    "RIGHT": 0x4F, "LEFT": 0x50, "DOWN": 0x51, "UP": 0x52,
    "NUMLOCK": 0x53,
    "CTRL_L": 0xE0, "LCTRL": 0xE0,
    "SHIFT_L": 0xE1, "LSHIFT": 0xE1,
    "ALT_L": 0xE2, "LALT": 0xE2,
    "WIN_L": 0xE3, "LGUI": 0xE3, "META_L": 0xE3,
    "CTRL_R": 0xE4, "RCTRL": 0xE4,
    "SHIFT_R": 0xE5, "RSHIFT": 0xE5,
    "ALT_R": 0xE6, "RALT": 0xE6,
    "WIN_R": 0xE7, "RGUI": 0xE7,
    "FN": 0xAF,
}

MODIFIER_MASKS: dict[str, int] = {
    "CTRL": 0x01, "LCTRL": 0x01,
    "SHIFT": 0x02, "LSHIFT": 0x02,
    "ALT": 0x04, "LALT": 0x04,
    "WIN": 0x08, "LGUI": 0x08, "META": 0x08,
    "RCTRL": 0x10,
    "RSHIFT": 0x20,
    "RALT": 0x40,
    "RGUI": 0x80,
}

CONSUMER_CODES: dict[str, int] = {
    "MEDIA_PLAY_PAUSE": 0x00CD,
    "MEDIA_STOP": 0x00B7,
    "MEDIA_PREV": 0x00B6,
    "MEDIA_NEXT": 0x00B5,
    "VOL_UP": 0x00E9,
    "VOL_DOWN": 0x00EA,
    "VOL_MUTE": 0x00E2,
    "CALC": 0x0192,
    "MAIL": 0x018A,
    "HOME_PAGE": 0x0223,
    "BROWSER_BACK": 0x0224,
    "BROWSER_FWD": 0x0225,
    "BROWSER_STOP": 0x0226,
    "BROWSER_REFRESH": 0x0227,
    "BROWSER_BOOKMARKS": 0x022A,
    "BROWSER_SEARCH": 0x0221,
}

MOUSE_ACTIONS: dict[str, int] = {
    "MOUSE_LEFT": 0x01,
    "MOUSE_RIGHT": 0x02,
    "MOUSE_MIDDLE": 0x04,
    "MOUSE_BACK": 0x08,
    "MOUSE_FORWARD": 0x10,
    "MOUSE_WHEEL_UP": 0x20,
    "MOUSE_WHEEL_DOWN": 0x21,
}


@dataclass(frozen=True)
class KeyInfo:
    """Physical key metadata from rgb-keyboard.xml."""

    code: int
    name: str
    desc: str
    key_index: int
    light_index: int
    row: int
    col: int
    rect: dict[str, int]
    fnlayer_disable: bool


class KeyboardLayout:
    """Loaded layout and capability metadata for Betop Guofeng 84."""

    def __init__(self, raw: dict[str, Any]) -> None:
        self.raw = raw
        self.device: dict[str, Any] = raw["device"]
        self.keys: list[KeyInfo] = [
            KeyInfo(
                code=k["code"],
                name=k["name"],
                desc=k["desc"],
                key_index=k["key_index"],
                light_index=k["light_index"],
                row=k["row"],
                col=k["col"],
                rect=k["rect"],
                fnlayer_disable=bool(k["fnlayer_disable"]),
            )
            for k in raw["keys"]
        ]
        self.light_modes: list[dict[str, Any]] = raw["light_modes"]
        self.debounce_tiers: list[dict[str, Any]] = raw["debounce_tiers"]

        self._by_key_index = {k.key_index: k for k in self.keys}
        self._by_light_index = {k.light_index: k for k in self.keys}
        self._by_name: dict[str, KeyInfo] = {}
        for k in self.keys:
            self._by_name[k.name.upper()] = k
            self._by_name[k.desc.upper()] = k

    @classmethod
    def load(cls, path: Path = DATA_PATH) -> "KeyboardLayout":
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(data)

    def find_key(self, ident: str | int) -> KeyInfo:
        """Resolve a key by key_index (int or numeric str) or name/desc."""
        if isinstance(ident, int) or (isinstance(ident, str) and ident.isdigit()):
            idx = int(ident)
            if idx in self._by_key_index:
                return self._by_key_index[idx]
            raise KeyError(f"Unknown key_index: {idx}")

        norm = str(ident).strip().upper()
        aliases = {
            "↑": "↑", "UP": "↑",
            "↓": "↓", "DOWN": "↓",
            "←": "←", "LEFT": "←",
            "→": "→", "RIGHT": "→",
            "BACK": "BACKSPACE", "BS": "BACKSPACE",
            "RETURN": "ENTER", "DEL": "DELETE",
            "CAPS": "CAPSLOCK", "LCTRL": "CTRL_L", "RCTRL": "CTRL_R",
            "LSHIFT": "SHIFT_L", "RSHIFT": "SHIFT_R",
            "LALT": "ALT_L", "RALT": "ALT_R", "LWIN": "WIN_L",
        }
        norm = aliases.get(norm, norm)
        if norm in self._by_name:
            return self._by_name[norm]
        raise KeyError(f"Unknown key name: {ident!r}")

    def resolve_light_mode(self, mode: str | int) -> int:
        """Resolve lighting mode ID (0=OFF, 1..19=effects) by number or Chinese name."""
        if isinstance(mode, str) and mode.strip().lower() in ("off", "关闭背光", "关闭"):
            return 0
        if isinstance(mode, int) or (isinstance(mode, str) and mode.isdigit()):
            mid = int(mode)
            if mid in (0, 20):
                return 0
            if 1 <= mid <= len(self.light_modes) - 1:
                return mid
            raise ValueError(f"Lighting mode ID must be 0..{len(self.light_modes)}, got {mid}")

        target = str(mode).strip()
        for item in self.light_modes:
            if item["name"] == target:
                mid = int(item["id"])
                return 0 if mid == 20 else mid
        raise ValueError(f"Unknown lighting mode: {mode!r}")

    @property
    def max_key_index(self) -> int:
        return max(k.key_index for k in self.keys)

    @property
    def max_light_index(self) -> int:
        return max(k.light_index for k in self.keys)


def parse_key_target(target: str) -> dict[str, Any]:
    """Parse a human-friendly target string like 'A', 'CTRL+C', 'MEDIA_NEXT', 'DISABLE'."""
    t = target.strip().upper()
    if t in ("DEFAULT", "RESET"):
        return {"kind": "default"}
    if t in ("DISABLE", "NONE", "OFF"):
        return {"kind": "disable"}
    if t in MOUSE_ACTIONS:
        return {"kind": "mouse", "action": t, "code": MOUSE_ACTIONS[t]}
    if t in CONSUMER_CODES:
        return {"kind": "consumer", "action": t, "code": CONSUMER_CODES[t]}
    if "+" in t:
        parts = [p.strip() for p in t.split("+") if p.strip()]
        mod_mask = 0
        key_code = 0
        for p in parts:
            if p in MODIFIER_MASKS:
                mod_mask |= MODIFIER_MASKS[p]
            elif p in HID_KEYCODES:
                key_code = HID_KEYCODES[p]
            else:
                raise ValueError(f"Unknown key/modifier token in combo: {p!r}")
        return {"kind": "combo", "mod_mask": mod_mask, "code": key_code}
    if t in HID_KEYCODES:
        return {"kind": "key", "code": HID_KEYCODES[t]}
    if t.startswith("0X"):
        return {"kind": "key", "code": int(t, 16)}
    raise ValueError(f"Unsupported key target: {target!r}")
