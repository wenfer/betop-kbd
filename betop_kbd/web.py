"""Pure-stdlib local Web UI and REST API server for Betop Guofeng 84."""

from __future__ import annotations

import json
import mimetypes
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .hid_linux import (
    LinuxHidrawTransport,
    MockHidTransport,
    enumerate_devices,
    find_vendor_device,
    get_hid_apple_fnmode,
    get_system_mode_info,
    query_battery_level,
)
from .layout import CONSUMER_CODES, HID_KEYCODES, MOUSE_ACTIONS, KeyboardLayout
from .protocol import BetopKeyboardClient

STATIC_DIR = Path(__file__).resolve().parent / "static"


class AppState:
    """Thread-safe shared state for the Web UI server."""

    def __init__(self, force_mock: bool = False) -> None:
        self.layout = KeyboardLayout.load()
        self.force_mock = force_mock
        self.lock = threading.Lock()
        self._battery_cache: dict[str, Any] | None = None
        self._battery_cache_ts: float = 0.0
        self.profile: dict[str, Any] = {
            "lighting": {
                "enabled": True,
                "mode": self.layout.device["light_defaults"]["mode"],
                "brightness": self.layout.device["light_defaults"]["brightness"],
                "speed": self.layout.device["light_defaults"]["speed"],
                "direction": 0,
                "color": [255, 128, 0],
                "rainbow": False,
            },
            "per_key": {},
            "keymap": {"base": {}, "fn": {}},
            "macros": [],
            "settings": {
                "debounce": 2,
                "sleep_minutes": 5,
                "win_lock": False,
                "profile_id": 0,
                "os_mode": "auto",
            },
        }

    def resolved_system_mode(self) -> dict[str, Any]:
        info = get_system_mode_info()
        override = self.profile.get("settings", {}).get("os_mode", "auto")
        if override in ("win", "mac"):
            effective = override
            label = "Win 模式" if override == "win" else "Mac 模式"
            sublabel = f"手动指定 ({info['host_os']})"
        else:
            effective = "mac" if info["mode"] == "mac" else ("mac_hijacked" if info["mode"] == "mac_hijacked" else "win")
            label = info["label"]
            sublabel = info["sublabel"]
        return {
            **info,
            "override": override,
            "effective_mode": effective,
            "display_label": label,
            "display_sublabel": sublabel,
        }

    def battery_payload(self, force_refresh: bool = False) -> dict[str, Any]:
        if self.force_mock:
            return {"supported": True, "available": True, "level": 80, "charging": False, "mock": True}
        now = time.monotonic()
        if not force_refresh and self._battery_cache is not None and (now - self._battery_cache_ts) < 10.0:
            return self._battery_cache
        with self.lock:
            res = query_battery_level()
            self._battery_cache = res
            self._battery_cache_ts = time.monotonic()
            return res

    def status_payload(self) -> dict[str, Any]:
        devices = enumerate_devices()
        vendor = find_vendor_device()
        mock_mode = self.force_mock or vendor is None or not vendor.accessible
        conn_mode = vendor.connection_mode if vendor else (devices[0].connection_mode if devices else "none")
        conn_label = {"2.4g": "2.4G 无线", "usb": "USB 有线"}.get(conn_mode, "未连接")
        return {
            "device_name": self.layout.device["name"],
            "firmware_version": self.layout.device["firmware_version"],
            "connected": vendor is not None,
            "accessible": bool(vendor and vendor.accessible),
            "mock_mode": mock_mode,
            "connection_mode": conn_mode,
            "connection_label": conn_label,
            "vendor_hidraw": vendor.hidraw_path if vendor else None,
            "hid_apple_fnmode": get_hid_apple_fnmode(),
            "system_mode": self.resolved_system_mode(),
            "battery": self.battery_payload(),
            "interfaces": [
                {
                    "hidraw": d.hidraw_path,
                    "name": d.hid_name,
                    "usage_page": f"0x{d.usage_page:04X}" if d.usage_page is not None else None,
                    "driver": d.driver,
                    "accessible": d.accessible,
                    "is_vendor_config": d.is_vendor_config,
                    "connection_mode": d.connection_mode,
                }
                for d in devices
            ],
        }

    def execute(self, action_fn: Any) -> dict[str, Any]:
        with self.lock:
            vendor = None if self.force_mock else find_vendor_device()
            if vendor is not None and vendor.accessible and not self.force_mock:
                with LinuxHidrawTransport(
                    vendor.hidraw_path,
                    use_output_report=not vendor.has_feature,
                    is_24g=vendor.use_24g_protocol,
                ) as tr:
                    client = BetopKeyboardClient(tr, self.layout)
                    action_fn(client)
                return {
                    "ok": True,
                    "mode": "hardware",
                    "protocol": "2.4g" if vendor.use_24g_protocol else "usb",
                    "hidraw": vendor.hidraw_path,
                }

            mock = MockHidTransport()
            client = BetopKeyboardClient(mock, self.layout, delay_ms=0)
            action_fn(client)
            return {
                "ok": True,
                "mode": "mock",
                "packet_count": len(mock.sent_packets),
                "packets_preview": [p[:16].hex() for p in mock.sent_packets[:6]],
            }


def make_handler(state: AppState) -> type[BaseHTTPRequestHandler]:
    """Create HTTP request handler bound to AppState."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def _send_json(self, code: int, data: Any) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            return json.loads(raw.decode("utf-8"))

        def do_GET(self) -> None:
            path, _, query = self.path.partition("?")
            if path == "/api/status":
                return self._send_json(HTTPStatus.OK, state.status_payload())
            if path == "/api/battery":
                return self._send_json(HTTPStatus.OK, state.battery_payload(force_refresh="refresh=1" in query))
            if path == "/api/layout":
                return self._send_json(
                    HTTPStatus.OK,
                    {
                        **state.layout.raw,
                        "keycodes": sorted(HID_KEYCODES.keys()),
                        "consumer_codes": sorted(CONSUMER_CODES.keys()),
                        "mouse_actions": sorted(MOUSE_ACTIONS.keys()),
                    },
                )
            if path == "/api/profile":
                return self._send_json(HTTPStatus.OK, state.profile)
            if path == "/api/profile/export":
                body = json.dumps(state.profile, ensure_ascii=False, indent=2).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="betop84-profile.json"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            rel = "index.html" if path == "/" else path.lstrip("/")
            target = (STATIC_DIR / rel).resolve()
            if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            ctype, _ = mimetypes.guess_type(str(target))
            raw = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self) -> None:
            path = self.path.split("?", 1)[0]
            try:
                body = self._read_json()
                if path == "/api/light":
                    req_mode = int(body.get("mode", state.profile["lighting"].get("mode", 11)))
                    enabled = bool(body.get("enabled", True)) and req_mode not in (0, 20)
                    active_mode = req_mode if req_mode not in (0, 20) else state.profile["lighting"].get("mode", 11)
                    state.profile["lighting"] = {
                        "enabled": enabled,
                        "mode": active_mode,
                        "brightness": int(body.get("brightness", state.profile["lighting"].get("brightness", 5))),
                        "speed": int(body.get("speed", state.profile["lighting"].get("speed", 3))),
                        "direction": int(body.get("direction", state.profile["lighting"].get("direction", 0))),
                        "color": body.get("color", state.profile["lighting"].get("color", [255, 128, 0])),
                        "rainbow": bool(body.get("rainbow", state.profile["lighting"].get("rainbow", False))),
                    }
                    lg = state.profile["lighting"]
                    res = state.execute(
                        lambda c: c.set_lighting(
                            mode=lg["mode"] if lg["enabled"] else 0,
                            brightness=lg["brightness"],
                            speed=lg["speed"],
                            direction=lg["direction"],
                            color_rgb=tuple(lg["color"]),
                            rainbow=lg["rainbow"],
                            enabled=lg["enabled"],
                        )
                    )
                    res["lighting"] = state.profile["lighting"]
                    return self._send_json(HTTPStatus.OK, res)

                if path == "/api/per-key":
                    cmap = {k: tuple(v) for k, v in body.get("colors", {}).items()}
                    state.profile["per_key"] = {k: list(v) for k, v in cmap.items()}
                    res = state.execute(lambda c: c.set_per_key_rgb(cmap))
                    return self._send_json(HTTPStatus.OK, res)

                if path == "/api/keymap":
                    layer = body.get("layer", "base")
                    mappings = body.get("mappings", {})
                    state.profile["keymap"][layer] = mappings
                    res = state.execute(lambda c: c.set_keymap(mappings, layer=layer))
                    return self._send_json(HTTPStatus.OK, res)

                if path == "/api/macro":
                    macro_id = int(body.get("macro_id", 0))
                    steps = body.get("steps", [])
                    res = state.execute(lambda c: c.set_macros(steps, macro_id=macro_id))
                    return self._send_json(HTTPStatus.OK, res)

                if path == "/api/settings":
                    os_mode = body.get("os_mode", state.profile["settings"].get("os_mode", "auto"))
                    if os_mode not in ("auto", "win", "mac"):
                        os_mode = "auto"
                    state.profile["settings"] = {**body, "os_mode": os_mode}
                    res = state.execute(
                        lambda c: c.set_settings(
                            debounce=int(body.get("debounce", 2)),
                            sleep_minutes=int(body.get("sleep_minutes", 5)),
                            win_lock=bool(body.get("win_lock", False)),
                            profile_id=int(body.get("profile_id", 0)),
                        )
                    )
                    res["system_mode"] = state.resolved_system_mode()
                    return self._send_json(HTTPStatus.OK, res)

                if path == "/api/profile/import":
                    state.profile.update(body)
                    res = state.execute(lambda c: c.apply_profile(state.profile))
                    return self._send_json(HTTPStatus.OK, res)

                if path == "/api/reset":
                    state.profile["lighting"] = {
                        "enabled": True,
                        "mode": state.layout.device["light_defaults"]["mode"],
                        "brightness": state.layout.device["light_defaults"]["brightness"],
                        "speed": state.layout.device["light_defaults"]["speed"],
                        "direction": 0,
                        "color": [255, 128, 0],
                        "rainbow": False,
                    }
                    res = state.execute(
                        lambda c: c.set_lighting(
                            mode=state.layout.device["light_defaults"]["mode"],
                            brightness=state.layout.device["light_defaults"]["brightness"],
                            speed=state.layout.device["light_defaults"]["speed"],
                            enabled=True,
                        )
                    )
                    res["lighting"] = state.profile["lighting"]
                    return self._send_json(HTTPStatus.OK, res)

                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": f"Unknown endpoint {path}"})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})

    return Handler


def create_server(host: str = "127.0.0.1", port: int = 8765, force_mock: bool = False) -> ThreadingHTTPServer:
    """Create configured ThreadingHTTPServer instance."""
    state = AppState(force_mock=force_mock)
    return ThreadingHTTPServer((host, port), make_handler(state))


def serve_web_ui(host: str = "127.0.0.1", port: int = 8765, force_mock: bool = False) -> None:
    """Run local Web UI server until interrupted."""
    server = create_server(host=host, port=port, force_mock=force_mock)
    actual_port = server.server_address[1]
    print(f"北通国风 84 驱动面板已启动: http://{host}:{actual_port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止服务。")
    finally:
        server.server_close()
