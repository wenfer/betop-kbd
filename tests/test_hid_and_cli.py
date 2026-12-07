import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from betop_kbd.cli import main
from betop_kbd.hid_linux import (
    DONGLE_REPORT_SIZE,
    DONGLE_WIRE_SIZE,
    build_24g_packet,
    extract_descriptor_info,
    find_battery_device,
    find_vendor_device,
    get_system_mode_info,
    hidiocgfeature,
    hidiocsfeature,
    parse_battery_response,
    query_battery_level,
)


class TestHidAndCli(unittest.TestCase):
    def test_ioctl_constants(self) -> None:
        self.assertEqual(hidiocsfeature(65), 0xC0414806)
        self.assertEqual(hidiocgfeature(65), 0xC0414807)

    def test_live_sysfs_vendor_detection(self) -> None:
        dev = find_vendor_device()
        self.assertIsNotNone(dev)
        assert dev is not None
        self.assertEqual(dev.vid, 0x05AC)
        self.assertEqual(dev.pid, 0x024F)
        self.assertIn(dev.usage_page, (0xFF13, 0xFF60))
        self.assertIn(dev.connection_mode, ("usb", "2.4g"))
        if dev.connection_mode == "2.4g":
            self.assertEqual(dev.report_count, DONGLE_REPORT_SIZE)
            self.assertTrue(dev.use_24g_protocol)

    def test_build_24g_packet_checksum(self) -> None:
        pkt = build_24g_packet(0x20, 0x01, 0x00)
        self.assertEqual(len(pkt), DONGLE_WIRE_SIZE)
        self.assertEqual(pkt[:4], b"\x00\x20\x01\x00")
        self.assertEqual(pkt[32], 0x21)
        with self.assertRaises(ValueError):
            build_24g_packet(0x05, 29, 0, bytes(29))

    def test_descriptor_has_feature_detection(self) -> None:
        # 0xFF13 wired descriptor (with Feature 0xB1)
        wired_desc = bytes.fromhex("0613ff0901a101150026ff007508954009028102090391020a00ffb102c0")
        up1, _, rc1, feat1 = extract_descriptor_info(wired_desc)
        self.assertEqual(up1, 0xFF13)
        self.assertEqual(rc1, 64)
        self.assertTrue(feat1)

        # 0xFF60 2.4G descriptor (Input+Output only, no Feature)
        dongle_desc = bytes.fromhex("0660ff0961a1010962150026ff009540750881020963150026ff00954075089102c0")
        up2, _, rc2, feat2 = extract_descriptor_info(dongle_desc)
        self.assertEqual(up2, 0xFF60)
        self.assertEqual(rc2, 64)
        self.assertFalse(feat2)

    def test_system_mode_detection(self) -> None:
        self.assertEqual(get_system_mode_info("Linux", fnmode=2, swap_opt_cmd=0)["mode"], "win")
        self.assertEqual(get_system_mode_info("Linux", fnmode=0, swap_opt_cmd=0)["mode"], "win")
        self.assertEqual(get_system_mode_info("Linux", fnmode=3, swap_opt_cmd=0)["mode"], "mac_hijacked")
        self.assertEqual(get_system_mode_info("Windows")["mode"], "win")
        self.assertEqual(get_system_mode_info("Darwin")["mode"], "mac")

    def test_battery_parser_and_live_query(self) -> None:
        self.assertEqual(
            parse_battery_response(bytes.fromhex("2001004600000000")),
            {"level": 70, "charging": False, "raw_hex": "2001004600000000"},
        )
        self.assertEqual(
            parse_battery_response(bytes.fromhex("2001017800000000")),
            {"level": 100, "charging": True, "raw_hex": "2001017800000000"},
        )
        self.assertIsNone(parse_battery_response(bytes.fromhex("0f010046")))
        self.assertIsNone(parse_battery_response(bytes.fromhex("20010000")))

        bat_dev = find_battery_device()
        if bat_dev is not None and bat_dev.accessible:
            res = query_battery_level(bat_dev)
            self.assertTrue(res["available"])
            self.assertGreaterEqual(res["level"], 1)
            self.assertLessEqual(res["level"], 100)

    def test_cli_dry_run_commands(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["light", "--mode", "11", "--brightness", "5", "--speed", "3", "--dry-run"])
        self.assertEqual(rc, 0)
        self.assertIn("dry-run", buf.getvalue())

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "profile.json"
            self.assertEqual(main(["profile", "save", str(p)]), 0)
            self.assertTrue(p.exists())
            data = json.loads(p.read_text(encoding="utf-8"))
            self.assertIn("lighting", data)
            self.assertEqual(main(["profile", "load", str(p), "--dry-run"]), 0)


if __name__ == "__main__":
    unittest.main()
