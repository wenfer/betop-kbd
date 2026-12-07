"""Betop Guofeng 84 0xFF13 64-byte Feature Report protocol implementation."""

from __future__ import annotations

import time
from typing import Any

from .hid_linux import DONGLE_MAX_CHUNK, REPORT_SIZE, HidTransport, build_24g_packet
from .layout import KeyboardLayout, parse_key_target

CMD_END = 0x02
CMD_KEYMAP_BASE = 0x11
CMD_LIGHTING = 0x13
CMD_MACRO = 0x15
CMD_BEGIN = 0x18
CMD_BEGIN_MACRO = 0x19
CMD_PER_KEY_RGB = 0x23
CMD_KEYMAP_FN = 0x27
CMD_SETTINGS = 0x28
CMD_SAVE = 0xF0
CMD_READ = 0xF5

# 2.4G dongle (MI_03 / 0xFF60 32B) opcodes
CMD_24G_LIGHTING = 0x05
CMD_24G_SETTINGS = 0x07
CMD_24G_MACRO = 0x09
CMD_24G_KEYMAP_BASE = 0x10
CMD_24G_KEYMAP_FN = 0x12
CMD_24G_PER_KEY_RGB = 0x14

TRAILER = b"\xAA\x55"


def _build_lighting_payload16(
    mode_id: int,
    brightness: int,
    speed: int,
    direction: int,
    color_rgb: tuple[int, int, int],
    rainbow: bool,
) -> bytes:
    """Build verified 16-byte global lighting payload shared by USB wired and 2.4G modes."""
    payload = bytearray(16)
    if mode_id == 0:
        payload[14:16] = TRAILER
        return bytes(payload)
    r, g, b = (max(0, min(255, int(c))) for c in color_rgb)
    payload[0] = mode_id & 0xFF
    payload[1] = r
    payload[2] = g
    payload[3] = b
    payload[8] = 1 if rainbow else 0
    payload[9] = brightness & 0xFF
    payload[10] = speed & 0xFF
    payload[11] = direction & 0xFF
    payload[14:16] = TRAILER
    return bytes(payload)


def make_packet(head: bytes = b"") -> bytearray:
    """Create a 64-byte zero-padded packet."""
    if len(head) > REPORT_SIZE:
        raise ValueError(f"Packet header exceeds {REPORT_SIZE} bytes")
    pkt = bytearray(REPORT_SIZE)
    pkt[: len(head)] = head
    return pkt


class BetopKeyboardClient:
    """High-level protocol client for Betop Guofeng 84."""

    def __init__(
        self,
        transport: HidTransport,
        layout: KeyboardLayout,
        delay_ms: int | None = None,
        max_busy_retries: int = 5,
    ) -> None:
        self.transport = transport
        self.layout = layout
        self.delay_s = (layout.device["cmd_delay_ms"] if delay_ms is None else delay_ms) / 1000.0
        self.max_busy_retries = max_busy_retries

    def _send(self, pkt: bytes | bytearray) -> None:
        raw = bytes(pkt)
        for attempt in range(self.max_busy_retries + 1):
            self.transport.set_feature(raw)
            if self.delay_s > 0:
                time.sleep(self.delay_s)
            ack = self.transport.get_feature()
            if ack and ack[0] == 0xFF and attempt < self.max_busy_retries:
                if self.delay_s > 0:
                    time.sleep(self.delay_s)
                continue
            return

    def _begin(self, cmd: int = CMD_BEGIN) -> None:
        self._send(make_packet(bytes([0x04, cmd])))

    def _header(self, cmd: int, pages: int, subcmd: int = 0x00) -> None:
        pkt = make_packet(bytes([0x04, cmd, subcmd]))
        pkt[8] = pages & 0xFF
        self._send(pkt)

    def _end(self) -> None:
        self._send(make_packet(bytes([0x04, CMD_END])))

    def _save(self) -> None:
        self._send(make_packet(bytes([0x04, CMD_SAVE])))

    def _write_transaction(
        self,
        cmd: int,
        pages: list[bytes],
        *,
        begin_cmd: int = CMD_BEGIN,
        subcmd: int = 0x00,
        save: bool = True,
    ) -> None:
        self._begin(begin_cmd)
        self._header(cmd, len(pages), subcmd=subcmd)
        for page in pages:
            self._send(page)
        self._end()
        if save:
            self._save()

    def _send_24g_chunks(self, cmd: int, blob: bytes) -> list[bytes]:
        """Split a config blob into <=28B 2.4G chunks and send with sequential index."""
        sent: list[bytes] = []
        total = len(blob)
        seq = 0
        for off in range(0, total, DONGLE_MAX_CHUNK):
            chunk = blob[off : off + DONGLE_MAX_CHUNK]
            wire = build_24g_packet(cmd, len(chunk), seq, chunk)
            self.transport.send_24g_packet(wire)
            sent.append(wire)
            seq += 1
            if self.delay_s > 0 and off + DONGLE_MAX_CHUNK < total:
                time.sleep(0.002)
        return sent

    def set_lighting(
        self,
        mode: int | str = 11,
        brightness: int = 5,
        speed: int = 3,
        direction: int = 0,
        color_rgb: tuple[int, int, int] = (255, 128, 0),
        rainbow: bool = False,
        enabled: bool = True,
    ) -> list[bytes]:
        """Configure global RGB lighting mode (or mode=0 / enabled=False for OFF)."""
        mode_id = 0 if not enabled else self.layout.resolve_light_mode(mode)
        if mode_id != 0:
            b_max = self.layout.device["light_defaults"]["brightness_max"]
            s_max = self.layout.device["light_defaults"]["speed_max"]
            if not 0 <= brightness <= b_max:
                raise ValueError(f"brightness must be 0..{b_max}, got {brightness}")
            if not 1 <= speed <= s_max:
                raise ValueError(f"speed must be 1..{s_max}, got {speed}")
            if direction not in (0, 1):
                raise ValueError(f"direction must be 0 or 1, got {direction}")

        payload16 = _build_lighting_payload16(mode_id, brightness, speed, direction, color_rgb, rainbow)
        if self.transport.is_24g:
            wire = build_24g_packet(CMD_24G_LIGHTING, len(payload16), 0x00, payload16)
            self.transport.send_24g_packet(wire)
            return [wire]

        page = make_packet(payload16)
        self._write_transaction(CMD_LIGHTING, [bytes(page)], save=True)
        return [bytes(page)]

    def set_per_key_rgb(self, color_map: dict[int | str, tuple[int, int, int]]) -> list[bytes]:
        """Upload per-key RGB colors (9 pages = 576 bytes, 4 bytes per light_index)."""
        pages_count = 9
        buf = bytearray(pages_count * REPORT_SIZE)
        # Initialize all slots as off (0xFF)
        for slot in range(128):
            buf[slot * 4] = 0xFF

        for key_ident, rgb in color_map.items():
            key_info = self.layout.find_key(key_ident)
            slot = key_info.light_index - 1
            if slot * 4 + 4 > len(buf) - 2:
                raise ValueError(f"light_index {key_info.light_index} exceeds 9-page buffer")
            r, g, b = (max(0, min(255, int(c))) for c in rgb)
            if r == 0 and g == 0 and b == 0:
                buf[slot * 4 : slot * 4 + 4] = b"\xFF\x00\x00\x00"
            else:
                buf[slot * 4] = key_info.light_index & 0xFF
                buf[slot * 4 + 1] = r
                buf[slot * 4 + 2] = g
                buf[slot * 4 + 3] = b

        buf[-2:] = TRAILER
        if self.transport.is_24g:
            mode_pl = bytearray(16)
            mode_pl[0] = 0x80
            mode_pl[14:16] = TRAILER
            mode_wire = build_24g_packet(CMD_24G_LIGHTING, len(mode_pl), 0x00, bytes(mode_pl))
            self.transport.send_24g_packet(mode_wire)
            chunks = self._send_24g_chunks(CMD_24G_PER_KEY_RGB, bytes(buf))
            return [mode_wire, *chunks]

        pages = [bytes(buf[i * REPORT_SIZE : (i + 1) * REPORT_SIZE]) for i in range(pages_count)]
        self._write_transaction(CMD_PER_KEY_RGB, pages, save=True)
        return pages

    def set_keymap(
        self,
        mappings: dict[int | str, str | dict[str, Any]],
        layer: str = "base",
    ) -> list[bytes]:
        """Configure Base or Fn keymap layer (576 bytes)."""
        if layer not in ("base", "fn"):
            raise ValueError(f"layer must be 'base' or 'fn', got {layer!r}")
        cmd = CMD_KEYMAP_BASE if layer == "base" else CMD_KEYMAP_FN
        pages_count = 9
        buf = bytearray(pages_count * REPORT_SIZE)

        # Fill defaults from layout
        for k in self.layout.keys:
            slot = k.key_index - 1
            if slot * 4 + 4 <= len(buf) - 2:
                buf[slot * 4 : slot * 4 + 4] = bytes([0x00, 0x00, k.code & 0xFF, 0x00])

        for key_ident, spec in mappings.items():
            key_info = self.layout.find_key(key_ident)
            if layer == "fn" and key_info.fnlayer_disable:
                raise ValueError(f"Key {key_info.name!r} has fnlayer_disable=true")
            parsed = parse_key_target(spec) if isinstance(spec, str) else spec
            slot = key_info.key_index - 1
            off = slot * 4
            kind = parsed["kind"]
            if kind == "default":
                buf[off : off + 4] = bytes([0x00, 0x00, key_info.code & 0xFF, 0x00])
            elif kind == "disable":
                buf[off : off + 4] = b"\xFF\x00\x00\x00"
            elif kind == "key":
                buf[off : off + 4] = bytes([0x00, 0x00, int(parsed["code"]) & 0xFF, 0x00])
            elif kind == "combo":
                buf[off : off + 4] = bytes(
                    [0x01, int(parsed["mod_mask"]) & 0xFF, int(parsed["code"]) & 0xFF, 0x00]
                )
            elif kind == "mouse":
                buf[off : off + 4] = bytes([0x02, int(parsed["code"]) & 0xFF, 0x00, 0x00])
            elif kind == "consumer":
                code = int(parsed["code"])
                buf[off : off + 4] = bytes([0x03, 0x00, code & 0xFF, (code >> 8) & 0xFF])
            elif kind == "macro":
                buf[off : off + 4] = bytes(
                    [
                        0x04,
                        int(parsed["macro_id"]) & 0xFF,
                        int(parsed.get("repeat_mode", 0)) & 0xFF,
                        int(parsed.get("repeat_count", 1)) & 0xFF,
                    ]
                )
            else:
                raise ValueError(f"Unsupported keymap entry kind: {kind!r}")

        buf[-2:] = TRAILER
        if self.transport.is_24g:
            cmd_24g = CMD_24G_KEYMAP_BASE if layer == "base" else CMD_24G_KEYMAP_FN
            return self._send_24g_chunks(cmd_24g, bytes(buf))

        pages = [bytes(buf[i * REPORT_SIZE : (i + 1) * REPORT_SIZE]) for i in range(pages_count)]
        self._write_transaction(cmd, pages, save=True)
        return pages

    def set_macros(self, steps: list[dict[str, Any]], macro_id: int = 0) -> list[bytes]:
        """Upload macro step sequence via USB 0x19+0x15 or 2.4G 0x09."""
        raw = bytearray()
        raw.append(macro_id & 0xFF)
        raw.append(len(steps) & 0xFF)
        for st in steps:
            kind = st.get("type", "key")
            pressed = 1 if st.get("pressed", True) else 0
            flags = ((0x00 if kind == "key" else 0x01) << 1) | pressed
            code = int(st["code"]) & 0xFF
            delay_ms = max(0, min(65535, int(st.get("delay_ms", 10))))
            raw.extend(bytes([flags, code, delay_ms & 0xFF, (delay_ms >> 8) & 0xFF]))

        if self.transport.is_24g:
            return self._send_24g_chunks(CMD_24G_MACRO, bytes(raw) + TRAILER)

        # Pad to multiple of 64 bytes with room for 2-byte AA 55 trailer
        total_len = ((len(raw) + 2 + REPORT_SIZE - 1) // REPORT_SIZE) * REPORT_SIZE
        buf = bytearray(total_len)
        buf[: len(raw)] = raw
        buf[-2:] = TRAILER
        pages = [bytes(buf[i * REPORT_SIZE : (i + 1) * REPORT_SIZE]) for i in range(total_len // REPORT_SIZE)]
        self._write_transaction(CMD_MACRO, pages, begin_cmd=CMD_BEGIN_MACRO, save=True)
        return pages

    def set_settings(
        self,
        debounce: int = 2,
        sleep_minutes: int = 5,
        win_lock: bool = False,
        profile_id: int = 0,
    ) -> list[bytes]:
        """Configure system settings (debounce 1..5, sleep timer, win lock)."""
        if not 1 <= debounce <= 5:
            raise ValueError(f"debounce must be 1..5, got {debounce}")
        if self.transport.is_24g:
            pl = bytearray(16)
            pl[0] = 0x00
            pl[1] = 0x01
            pl[2] = 1 if win_lock else 0
            pl[6] = max(0, min(255, int(sleep_minutes)))
            pl[8] = debounce & 0xFF
            pl[14:16] = TRAILER
            wire = build_24g_packet(CMD_24G_SETTINGS, len(pl), 0x00, bytes(pl))
            self.transport.send_24g_packet(wire)
            return [wire]

        page = make_packet()
        page[0] = 0x00
        page[1] = profile_id & 0x03
        page[2] = 0x5A
        page[3] = 1 if win_lock else 0
        page[4] = debounce & 0xFF
        page[5] = max(0, min(255, int(sleep_minutes)))
        page[62:64] = TRAILER
        self._write_transaction(CMD_SETTINGS, [bytes(page)], save=True)
        return [bytes(page)]

    def read_config_block(self, block_id: int = 0) -> bytes:
        """Read a 64-byte config block via 0xF5."""
        self._begin(CMD_BEGIN)
        pkt = make_packet(bytes([0x04, CMD_READ]))
        pkt[8] = block_id & 0xFF
        self._send(pkt)
        data = self.transport.get_feature()
        self._end()
        return data

    def apply_profile(self, profile: dict[str, Any]) -> dict[str, Any]:
        """Apply a complete JSON profile (lighting, per_key, keymap, settings)."""
        applied: dict[str, Any] = {}
        if "lighting" in profile:
            lg = profile["lighting"]
            self.set_lighting(
                mode=lg.get("mode", 11),
                brightness=lg.get("brightness", 5),
                speed=lg.get("speed", 3),
                direction=lg.get("direction", 0),
                color_rgb=tuple(lg.get("color", [255, 128, 0])),
                rainbow=bool(lg.get("rainbow", False)),
                enabled=bool(lg.get("enabled", True)),
            )
            applied["lighting"] = True
        if "per_key" in profile and profile["per_key"]:
            cmap = {k: tuple(v) for k, v in profile["per_key"].items()}
            self.set_per_key_rgb(cmap)
            applied["per_key"] = len(cmap)
        if "keymap" in profile:
            for layer_name in ("base", "fn"):
                layer_map = profile["keymap"].get(layer_name)
                if layer_map:
                    self.set_keymap(layer_map, layer=layer_name)
                    applied[f"keymap_{layer_name}"] = len(layer_map)
        if "settings" in profile:
            st = profile["settings"]
            self.set_settings(
                debounce=st.get("debounce", 2),
                sleep_minutes=st.get("sleep_minutes", 5),
                win_lock=bool(st.get("win_lock", False)),
                profile_id=st.get("profile_id", 0),
            )
            applied["settings"] = True
        return applied
