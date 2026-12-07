import unittest

from betop_kbd.layout import KeyboardLayout, parse_key_target


class TestLayout(unittest.TestCase):
    def setUp(self) -> None:
        self.layout = KeyboardLayout.load()

    def test_layout_counts_and_uniqueness(self) -> None:
        self.assertEqual(len(self.layout.keys), 82)
        key_indices = [k.key_index for k in self.layout.keys]
        light_indices = [k.light_index for k in self.layout.keys]
        self.assertEqual(len(key_indices), len(set(key_indices)))
        self.assertEqual(len(light_indices), len(set(light_indices)))
        self.assertEqual(len(self.layout.light_modes), 20)
        self.assertEqual(len(self.layout.debounce_tiers), 5)

    def test_key_lookup_and_target_parsing(self) -> None:
        esc = self.layout.find_key("esc")
        self.assertEqual(esc.key_index, 1)
        self.assertEqual(esc.code, 0x29)
        self.assertEqual(self.layout.resolve_light_mode("静态恒亮"), 1)
        self.assertEqual(self.layout.resolve_light_mode(0), 0)
        self.assertEqual(self.layout.resolve_light_mode("关闭背光"), 0)
        self.assertEqual(self.layout.resolve_light_mode(20), 0)

        combo = parse_key_target("CTRL+C")
        self.assertEqual(combo, {"kind": "combo", "mod_mask": 0x01, "code": 0x06})
        media = parse_key_target("MEDIA_NEXT")
        self.assertEqual(media["kind"], "consumer")
        self.assertEqual(media["code"], 0x00B5)


if __name__ == "__main__":
    unittest.main()
