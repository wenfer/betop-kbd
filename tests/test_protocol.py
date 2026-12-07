import unittest

from betop_kbd.hid_linux import MockHidTransport
from betop_kbd.layout import KeyboardLayout
from betop_kbd.protocol import BetopKeyboardClient


class TestProtocol(unittest.TestCase):
    def setUp(self) -> None:
        self.layout = KeyboardLayout.load()

    def test_lighting_packet_framing_and_busy_retry(self) -> None:
        mock = MockHidTransport(busy_responses=1)
        client = BetopKeyboardClient(mock, self.layout, delay_ms=0)
        client.set_lighting(mode=11, brightness=5, speed=3, direction=1, color_rgb=(0x12, 0x34, 0x56), rainbow=True)

        # First packet retried once due to busy response -> 6 total transmissions
        self.assertEqual(len(mock.sent_packets), 6)
        self.assertEqual(mock.sent_packets[0][:2], b"\x04\x18")
        self.assertEqual(mock.sent_packets[1][:2], b"\x04\x18")
        self.assertEqual(mock.sent_packets[2][:2], b"\x04\x13")
        self.assertEqual(mock.sent_packets[2][8], 1)

        data = mock.sent_packets[3]
        self.assertEqual(data[:4], bytes([11, 0x12, 0x34, 0x56]))
        self.assertEqual(data[8:12], bytes([1, 5, 3, 1]))
        self.assertEqual(data[14:16], b"\xaa\x55")
        self.assertEqual(mock.sent_packets[4][:2], b"\x04\x02")
        self.assertEqual(mock.sent_packets[5][:2], b"\x04\xf0")

    def test_per_key_and_keymap_and_settings(self) -> None:
        mock = MockHidTransport()
        client = BetopKeyboardClient(mock, self.layout, delay_ms=0)

        pages = client.set_per_key_rgb({"ESC": (255, 0, 128), "F1": (0, 0, 0)})
        self.assertEqual(len(pages), 9)
        self.assertEqual(pages[0][0:4], bytes([1, 255, 0, 128]))
        self.assertEqual(pages[0][4:8], bytes([0xFF, 0, 0, 0]))
        self.assertEqual(pages[-1][-2:], b"\xaa\x55")

        kpages = client.set_keymap({"ESC": "CTRL+C", "F1": "DISABLE"}, layer="fn")
        self.assertEqual(len(kpages), 9)
        self.assertEqual(kpages[0][0:4], bytes([0x01, 0x01, 0x06, 0x00]))
        self.assertEqual(kpages[0][4:8], bytes([0xFF, 0x00, 0x00, 0x00]))
        self.assertEqual(kpages[-1][-2:], b"\xaa\x55")

        spages = client.set_settings(debounce=1, sleep_minutes=10, win_lock=True, profile_id=2)
        self.assertEqual(spages[0][1:6], bytes([2, 0x5A, 1, 1, 10]))
        self.assertEqual(spages[0][62:64], b"\xaa\x55")

    def test_macro_packet(self) -> None:
        mock = MockHidTransport()
        client = BetopKeyboardClient(mock, self.layout, delay_ms=0)
        pages = client.set_macros(
            [{"type": "key", "code": 0x04, "pressed": True, "delay_ms": 25}],
            macro_id=3,
        )
        self.assertEqual(len(pages), 1)
        self.assertEqual(mock.sent_packets[0][:2], b"\x04\x19")
        self.assertEqual(mock.sent_packets[1][:2], b"\x04\x15")
        self.assertEqual(pages[0][:6], bytes([3, 1, 0x01, 0x04, 25, 0]))
        self.assertEqual(pages[0][-2:], b"\xaa\x55")

    def test_lighting_off_packet(self) -> None:
        mock = MockHidTransport()
        client = BetopKeyboardClient(mock, self.layout, delay_ms=0)
        pages = client.set_lighting(mode=11, enabled=False)
        self.assertEqual(len(pages), 1)
        self.assertEqual(pages[0][:14], bytes(14))
        self.assertEqual(pages[0][14:16], b"\xaa\x55")

    def test_24g_protocol_packets_and_checksums(self) -> None:
        mock = MockHidTransport(is_24g=True)
        client = BetopKeyboardClient(mock, self.layout, delay_ms=0)

        # Global lighting ON
        wires = client.set_lighting(mode=11, brightness=5, speed=3, direction=1, color_rgb=(0x12, 0x34, 0x56), rainbow=True)
        self.assertEqual(len(wires), 1)
        w = wires[0]
        self.assertEqual(len(w), 33)
        self.assertEqual(w[0:4], bytes([0x00, 0x05, 0x10, 0x00]))
        self.assertEqual(w[4:8], bytes([11, 0x12, 0x34, 0x56]))
        self.assertEqual(w[12:16], bytes([1, 5, 3, 1]))
        self.assertEqual(w[18:20], b"\xaa\x55")
        self.assertEqual(w[32], sum(w[:32]) & 0xFF)

        # Global lighting OFF
        off_wires = client.set_lighting(mode=11, enabled=False)
        self.assertEqual(off_wires[0][0:5], bytes([0x00, 0x05, 0x10, 0x00, 0x00]))
        self.assertEqual(off_wires[0][18:20], b"\xaa\x55")
        self.assertEqual(off_wires[0][32], sum(off_wires[0][:32]) & 0xFF)

        # Per-key RGB: 1 mode switch (0x05, mode=0x80) + 21 chunks (0x14, seq=0..20)
        pk_wires = client.set_per_key_rgb({"ESC": (255, 0, 128)})
        self.assertEqual(len(pk_wires), 22)
        self.assertEqual(pk_wires[0][1:5], bytes([0x05, 0x10, 0x00, 0x80]))
        self.assertEqual(pk_wires[1][1:4], bytes([0x14, 28, 0]))
        self.assertEqual(pk_wires[-1][1:4], bytes([0x14, 16, 20]))
        self.assertEqual(pk_wires[-1][4 + 14 : 4 + 16], b"\xaa\x55")

        # Keymap Base (0x10) & Fn (0x12)
        km_base = client.set_keymap({"ESC": "CTRL+C"}, layer="base")
        self.assertEqual(len(km_base), 21)
        self.assertEqual(km_base[0][1:4], bytes([0x10, 28, 0]))
        km_fn = client.set_keymap({"F1": "DISABLE"}, layer="fn")
        self.assertEqual(km_fn[0][1:4], bytes([0x12, 28, 0]))

        # Macro (0x09)
        mc = client.set_macros([{"type": "key", "code": 0x04, "pressed": True, "delay_ms": 25}], macro_id=2)
        self.assertEqual(len(mc), 1)
        self.assertEqual(mc[0][1:4], bytes([0x09, 8, 0]))
        self.assertEqual(mc[0][4:12], bytes([2, 1, 0x01, 0x04, 25, 0, 0xAA, 0x55]))

        # Settings (0x07)
        st = client.set_settings(debounce=3, sleep_minutes=15, win_lock=True)
        self.assertEqual(len(st), 1)
        self.assertEqual(st[0][1:7], bytes([0x07, 0x10, 0x00, 0x00, 0x01, 0x01]))
        self.assertEqual(st[0][10], 15)
        self.assertEqual(st[0][12], 3)
        self.assertEqual(st[0][18:20], b"\xaa\x55")


if __name__ == "__main__":
    unittest.main()
