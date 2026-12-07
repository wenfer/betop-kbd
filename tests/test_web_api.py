import json
import threading
import unittest
import urllib.request

from betop_kbd.web import create_server


class TestWebApi(unittest.TestCase):
    def setUp(self) -> None:
        self.server = create_server(host="127.0.0.1", port=0, force_mock=True)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def _get(self, path: str) -> dict:
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}") as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _post(self, path: str, payload: dict) -> dict:
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_status_layout_and_write_endpoints(self) -> None:
        status = self._get("/api/status")
        self.assertTrue(status["mock_mode"])
        self.assertEqual(status["firmware_version"], 120)
        self.assertIn("system_mode", status)
        self.assertEqual(status["system_mode"]["effective_mode"], "win")
        self.assertIn("connection_mode", status)
        self.assertIn("battery", status)
        self.assertTrue(status["battery"]["available"])

        bat = self._get("/api/battery?refresh=1")
        self.assertTrue(bat["available"])
        self.assertEqual(bat["level"], 80)

        layout = self._get("/api/layout")
        self.assertEqual(len(layout["keys"]), 82)

        res_light = self._post("/api/light", {"mode": 11, "brightness": 4, "speed": 2, "color": [255, 0, 0]})
        self.assertTrue(res_light["ok"])
        self.assertEqual(res_light["mode"], "mock")
        self.assertEqual(res_light["packet_count"], 5)
        self.assertTrue(res_light["lighting"]["enabled"])

        res_hot = self._post("/api/light", {"enabled": True, "mode": 1, "brightness": 2, "speed": 4, "color": [0, 255, 128]})
        self.assertTrue(res_hot["ok"])
        self.assertTrue(res_hot["lighting"]["enabled"])
        self.assertEqual(res_hot["lighting"]["mode"], 1)
        self.assertEqual(res_hot["lighting"]["brightness"], 2)

        res_off = self._post("/api/light", {"enabled": False, "mode": 0})
        self.assertTrue(res_off["ok"])
        self.assertFalse(res_off["lighting"]["enabled"])
        self.assertEqual(res_off["lighting"]["mode"], 1)

        res_pk = self._post("/api/per-key", {"colors": {"1": [0, 255, 0]}})
        self.assertTrue(res_pk["ok"])

        res_km = self._post("/api/keymap", {"layer": "base", "mappings": {"1": "ESC"}})
        self.assertTrue(res_km["ok"])

        res_st = self._post("/api/settings", {"debounce": 1, "sleep_minutes": 10, "win_lock": False, "os_mode": "mac"})
        self.assertTrue(res_st["ok"])
        self.assertEqual(res_st["system_mode"]["effective_mode"], "mac")

        res_st2 = self._post("/api/settings", {"debounce": 1, "sleep_minutes": 10, "win_lock": False, "os_mode": "auto"})
        self.assertTrue(res_st2["ok"])
        self.assertEqual(res_st2["system_mode"]["effective_mode"], "win")

    def test_static_assets_and_hig_markers(self) -> None:
        for path, marker in [
            ("/", 'role="tablist"'),
            ("/", 'aria-live="polite"'),
            ("/", 'id="light-enabled"'),
            ("/", 'id="battery-pill"'),
            ("/style.css", "prefers-color-scheme: dark"),
            ("/style.css", "prefers-reduced-motion: reduce"),
            ("/style.css", "prefers-contrast: more"),
            ("/app.js", "renderMacroBuilder"),
            ("/app.js", "scheduleLightHotReload"),
        ]:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}") as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
                body = resp.read().decode("utf-8")
                self.assertIn(marker, body)
                if path == "/":
                    self.assertNotIn('id="btn-stage-light-toggle"', body)


if __name__ == "__main__":
    unittest.main()
