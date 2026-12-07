use crate::hid::{build_24g_packet, HidTransport, DONGLE_MAX_CHUNK, REPORT_SIZE};
use crate::layout::{parse_key_target, KeyTarget, KeyboardLayout};
use serde_json::Value;
use std::collections::HashMap;
use std::thread;
use std::time::Duration;

const CMD_END: u8 = 0x02;
const CMD_KEYMAP_BASE: u8 = 0x11;
const CMD_LIGHTING: u8 = 0x13;
const CMD_MACRO: u8 = 0x15;
const CMD_BEGIN: u8 = 0x18;
const CMD_BEGIN_MACRO: u8 = 0x19;
const CMD_PER_KEY_RGB: u8 = 0x23;
const CMD_KEYMAP_FN: u8 = 0x27;
const CMD_SETTINGS: u8 = 0x28;
const CMD_SAVE: u8 = 0xF0;

const CMD_24G_LIGHTING: u8 = 0x05;
const CMD_24G_SETTINGS: u8 = 0x07;
const CMD_24G_MACRO: u8 = 0x09;
const CMD_24G_KEYMAP_BASE: u8 = 0x10;
const CMD_24G_KEYMAP_FN: u8 = 0x12;
const CMD_24G_PER_KEY_RGB: u8 = 0x14;

const TRAILER: [u8; 2] = [0xAA, 0x55];

pub fn build_lighting_payload16(
    mode_id: u8,
    brightness: u8,
    speed: u8,
    direction: u8,
    color_rgb: [u8; 3],
    rainbow: bool,
) -> [u8; 16] {
    let mut payload = [0u8; 16];
    if mode_id == 0 {
        payload[14..16].copy_from_slice(&TRAILER);
        return payload;
    }
    payload[0] = mode_id;
    payload[1] = color_rgb[0];
    payload[2] = color_rgb[1];
    payload[3] = color_rgb[2];
    payload[8] = if rainbow { 1 } else { 0 };
    payload[9] = brightness;
    payload[10] = speed;
    payload[11] = direction;
    payload[14..16].copy_from_slice(&TRAILER);
    payload
}

pub struct BetopKeyboardClient<'a, T: HidTransport + ?Sized> {
    pub transport: &'a mut T,
    pub layout: &'a KeyboardLayout,
    pub delay_ms: u64,
    pub max_busy_retries: usize,
}

impl<'a, T: HidTransport + ?Sized> BetopKeyboardClient<'a, T> {
    pub fn new(transport: &'a mut T, layout: &'a KeyboardLayout, delay_ms: Option<u64>) -> Self {
        Self {
            transport,
            layout,
            delay_ms: delay_ms.unwrap_or(layout.device.cmd_delay_ms),
            max_busy_retries: 5,
        }
    }

    fn send_feature_with_retry(&mut self, pkt: &[u8]) -> Result<(), String> {
        for attempt in 0..=self.max_busy_retries {
            self.transport.set_feature(pkt)?;
            if self.delay_ms > 0 {
                thread::sleep(Duration::from_millis(self.delay_ms));
            }
            let ack = self.transport.get_feature()?;
            if ack.first() == Some(&0xFF) && attempt < self.max_busy_retries {
                if self.delay_ms > 0 {
                    thread::sleep(Duration::from_millis(self.delay_ms));
                }
                continue;
            }
            return Ok(());
        }
        Ok(())
    }

    fn write_transaction(&mut self, cmd: u8, pages: &[Vec<u8>], begin_cmd: u8, save: bool) -> Result<(), String> {
        let mut begin_pkt = [0u8; REPORT_SIZE];
        begin_pkt[0] = 0x04;
        begin_pkt[1] = begin_cmd;
        self.send_feature_with_retry(&begin_pkt)?;

        let mut hdr = [0u8; REPORT_SIZE];
        hdr[0] = 0x04;
        hdr[1] = cmd;
        hdr[8] = pages.len() as u8;
        self.send_feature_with_retry(&hdr)?;

        for page in pages {
            self.send_feature_with_retry(page)?;
        }

        let mut end_pkt = [0u8; REPORT_SIZE];
        end_pkt[0] = 0x04;
        end_pkt[1] = CMD_END;
        self.send_feature_with_retry(&end_pkt)?;

        if save {
            let mut save_pkt = [0u8; REPORT_SIZE];
            save_pkt[0] = 0x04;
            save_pkt[1] = CMD_SAVE;
            self.send_feature_with_retry(&save_pkt)?;
        }
        Ok(())
    }

    fn send_24g_chunks(&mut self, cmd: u8, blob: &[u8]) -> Result<Vec<Vec<u8>>, String> {
        let mut sent = Vec::new();
        let total = blob.len();
        let mut seq = 0u8;
        let mut off = 0usize;
        while off < total {
            let end = (off + DONGLE_MAX_CHUNK).min(total);
            let chunk = &blob[off..end];
            let wire = build_24g_packet(cmd, chunk.len() as u8, seq, chunk)?;
            self.transport.send_24g_packet(&wire)?;
            sent.push(wire.to_vec());
            seq = seq.wrapping_add(1);
            off = end;
            if self.delay_ms > 0 && off < total {
                thread::sleep(Duration::from_millis(2));
            }
        }
        Ok(sent)
    }

    pub fn set_lighting(
        &mut self,
        mode: u8,
        brightness: u8,
        speed: u8,
        direction: u8,
        color_rgb: [u8; 3],
        rainbow: bool,
        enabled: bool,
    ) -> Result<Vec<Vec<u8>>, String> {
        let mode_id = if !enabled {
            0
        } else {
            self.layout.resolve_light_mode(mode)?
        };
        if mode_id != 0 {
            let b_max = self.layout.device.light_defaults.brightness_max;
            let s_max = self.layout.device.light_defaults.speed_max;
            if brightness > b_max {
                return Err(format!("brightness must be 0..{b_max}, got {brightness}"));
            }
            if !(1..=s_max).contains(&speed) {
                return Err(format!("speed must be 1..{s_max}, got {speed}"));
            }
            if direction > 1 {
                return Err(format!("direction must be 0 or 1, got {direction}"));
            }
        }
        let payload16 = build_lighting_payload16(mode_id, brightness, speed, direction, color_rgb, rainbow);
        if self.transport.is_24g() {
            let wire = build_24g_packet(CMD_24G_LIGHTING, 16, 0x00, &payload16)?;
            self.transport.send_24g_packet(&wire)?;
            return Ok(vec![wire.to_vec()]);
        }

        let mut page = vec![0u8; REPORT_SIZE];
        page[..16].copy_from_slice(&payload16);
        self.write_transaction(CMD_LIGHTING, std::slice::from_ref(&page), CMD_BEGIN, true)?;
        Ok(vec![page])
    }

    pub fn set_per_key_rgb(&mut self, colors: &HashMap<String, [u8; 3]>) -> Result<Vec<Vec<u8>>, String> {
        let pages_count = 9usize;
        let mut buf = vec![0u8; pages_count * REPORT_SIZE];
        for slot in 0..128 {
            buf[slot * 4] = 0xFF;
        }
        for (ident, &[r, g, b]) in colors {
            let key = self.layout.find_key(ident)?;
            let slot = (key.light_index as usize).saturating_sub(1);
            if slot * 4 + 4 > buf.len() - 2 {
                return Err(format!("light_index {} exceeds 9-page buffer", key.light_index));
            }
            if r == 0 && g == 0 && b == 0 {
                buf[slot * 4..slot * 4 + 4].copy_from_slice(&[0xFF, 0, 0, 0]);
            } else {
                buf[slot * 4..slot * 4 + 4].copy_from_slice(&[key.light_index, r, g, b]);
            }
        }
        let blen = buf.len();
        buf[blen - 2..blen].copy_from_slice(&TRAILER);

        if self.transport.is_24g() {
            let mut mode_pl = [0u8; 16];
            mode_pl[0] = 0x80;
            mode_pl[14..16].copy_from_slice(&TRAILER);
            let mode_wire = build_24g_packet(CMD_24G_LIGHTING, 16, 0x00, &mode_pl)?;
            self.transport.send_24g_packet(&mode_wire)?;
            let mut res = vec![mode_wire.to_vec()];
            res.extend(self.send_24g_chunks(CMD_24G_PER_KEY_RGB, &buf)?);
            return Ok(res);
        }

        let pages: Vec<Vec<u8>> = buf.chunks(REPORT_SIZE).map(|c| c.to_vec()).collect();
        self.write_transaction(CMD_PER_KEY_RGB, &pages, CMD_BEGIN, true)?;
        Ok(pages)
    }

    pub fn set_keymap(&mut self, mappings: &HashMap<String, String>, layer: &str) -> Result<Vec<Vec<u8>>, String> {
        if layer != "base" && layer != "fn" {
            return Err(format!("layer must be 'base' or 'fn', got {layer:?}"));
        }
        let pages_count = 9usize;
        let mut buf = vec![0u8; pages_count * REPORT_SIZE];
        for k in &self.layout.keys {
            let slot = (k.key_index as usize).saturating_sub(1);
            if slot * 4 + 4 <= buf.len() - 2 {
                buf[slot * 4..slot * 4 + 4].copy_from_slice(&[0x00, 0x00, k.code, 0x00]);
            }
        }

        for (ident, spec) in mappings {
            let key = self.layout.find_key(ident)?;
            if layer == "fn" && key.fnlayer_disable {
                return Err(format!("Key {:?} has fnlayer_disable=true", key.name));
            }
            let target = parse_key_target(spec)?;
            let off = ((key.key_index as usize).saturating_sub(1)) * 4;
            let bytes = match target {
                KeyTarget::Default => [0x00, 0x00, key.code, 0x00],
                KeyTarget::Disable => [0xFF, 0x00, 0x00, 0x00],
                KeyTarget::Key(c) => [0x00, 0x00, c, 0x00],
                KeyTarget::Combo { mod_mask, code } => [0x01, mod_mask, code, 0x00],
                KeyTarget::Mouse(c) => [0x02, c, 0x00, 0x00],
                KeyTarget::Consumer(c) => [0x03, 0x00, (c & 0xFF) as u8, ((c >> 8) & 0xFF) as u8],
                KeyTarget::Macro {
                    macro_id,
                    repeat_mode,
                    repeat_count,
                } => [0x04, macro_id, repeat_mode, repeat_count],
            };
            buf[off..off + 4].copy_from_slice(&bytes);
        }
        let blen = buf.len();
        buf[blen - 2..blen].copy_from_slice(&TRAILER);

        if self.transport.is_24g() {
            let cmd = if layer == "base" {
                CMD_24G_KEYMAP_BASE
            } else {
                CMD_24G_KEYMAP_FN
            };
            return self.send_24g_chunks(cmd, &buf);
        }

        let cmd = if layer == "base" {
            CMD_KEYMAP_BASE
        } else {
            CMD_KEYMAP_FN
        };
        let pages: Vec<Vec<u8>> = buf.chunks(REPORT_SIZE).map(|c| c.to_vec()).collect();
        self.write_transaction(cmd, &pages, CMD_BEGIN, true)?;
        Ok(pages)
    }

    pub fn set_macros(&mut self, steps: &[Value], macro_id: u8) -> Result<Vec<Vec<u8>>, String> {
        let mut raw = Vec::new();
        raw.push(macro_id);
        raw.push(steps.len() as u8);
        for st in steps {
            let kind = st["type"].as_str().unwrap_or("key");
            let pressed = if st["pressed"].as_bool().unwrap_or(true) { 1u8 } else { 0u8 };
            let flags = ((if kind == "key" { 0u8 } else { 1u8 }) << 1) | pressed;
            let code = st["code"].as_u64().unwrap_or(0) as u8;
            let delay_ms = st["delay_ms"].as_u64().unwrap_or(10).min(65535) as u16;
            raw.push(flags);
            raw.push(code);
            raw.push((delay_ms & 0xFF) as u8);
            raw.push(((delay_ms >> 8) & 0xFF) as u8);
        }

        if self.transport.is_24g() {
            raw.extend_from_slice(&TRAILER);
            return self.send_24g_chunks(CMD_24G_MACRO, &raw);
        }

        let total_len = ((raw.len() + 2 + REPORT_SIZE - 1) / REPORT_SIZE) * REPORT_SIZE;
        let mut buf = vec![0u8; total_len];
        buf[..raw.len()].copy_from_slice(&raw);
        buf[total_len - 2..total_len].copy_from_slice(&TRAILER);
        let pages: Vec<Vec<u8>> = buf.chunks(REPORT_SIZE).map(|c| c.to_vec()).collect();
        self.write_transaction(CMD_MACRO, &pages, CMD_BEGIN_MACRO, true)?;
        Ok(pages)
    }

    pub fn set_settings(&mut self, debounce: u8, sleep_minutes: u8, win_lock: bool, profile_id: u8) -> Result<Vec<Vec<u8>>, String> {
        if !(1..=5).contains(&debounce) {
            return Err(format!("debounce must be 1..5, got {debounce}"));
        }
        if self.transport.is_24g() {
            let mut pl = [0u8; 16];
            pl[0] = 0x00;
            pl[1] = 0x01;
            pl[2] = if win_lock { 1 } else { 0 };
            pl[6] = sleep_minutes;
            pl[8] = debounce;
            pl[14..16].copy_from_slice(&TRAILER);
            let wire = build_24g_packet(CMD_24G_SETTINGS, 16, 0x00, &pl)?;
            self.transport.send_24g_packet(&wire)?;
            return Ok(vec![wire.to_vec()]);
        }

        let mut page = vec![0u8; REPORT_SIZE];
        page[0] = 0x00;
        page[1] = profile_id & 0x03;
        page[2] = 0x5A;
        page[3] = if win_lock { 1 } else { 0 };
        page[4] = debounce;
        page[5] = sleep_minutes;
        page[62..64].copy_from_slice(&TRAILER);
        self.write_transaction(CMD_SETTINGS, std::slice::from_ref(&page), CMD_BEGIN, true)?;
        Ok(vec![page])
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::hid::{extract_descriptor_info, parse_battery_response, MockHidTransport};

    #[test]
    fn test_usb_and_24g_lighting_payloads() {
        let layout = KeyboardLayout::load().unwrap();

        let mut mock_usb = MockHidTransport::new(1, false);
        let mut client_usb = BetopKeyboardClient::new(&mut mock_usb, &layout, Some(0));
        client_usb
            .set_lighting(11, 5, 3, 1, [0x12, 0x34, 0x56], true, true)
            .unwrap();
        assert_eq!(mock_usb.sent_packets.len(), 6);
        let data = &mock_usb.sent_packets[3];
        assert_eq!(&data[0..4], &[11, 0x12, 0x34, 0x56]);
        assert_eq!(&data[8..12], &[1, 5, 3, 1]);
        assert_eq!(&data[14..16], &[0xAA, 0x55]);

        let mut mock_24g = MockHidTransport::new(0, true);
        let mut client_24g = BetopKeyboardClient::new(&mut mock_24g, &layout, Some(0));
        let wires = client_24g
            .set_lighting(11, 5, 3, 1, [0x12, 0x34, 0x56], true, true)
            .unwrap();
        assert_eq!(wires.len(), 1);
        let w = &wires[0];
        assert_eq!(w.len(), 33);
        assert_eq!(&w[0..4], &[0x00, 0x05, 0x10, 0x00]);
        assert_eq!(&w[4..8], &[11, 0x12, 0x34, 0x56]);
        assert_eq!(&w[12..16], &[1, 5, 3, 1]);
        let expected_sum: u8 = (w[..32].iter().map(|&b| b as u32).sum::<u32>() & 0xFF) as u8;
        assert_eq!(w[32], expected_sum);

        let off = client_24g
            .set_lighting(11, 5, 3, 0, [255, 0, 0], false, false)
            .unwrap();
        assert_eq!(&off[0][0..5], &[0x00, 0x05, 0x10, 0x00, 0x00]);
    }

    #[test]
    fn test_24g_per_key_keymap_macro_settings() {
        let layout = KeyboardLayout::load().unwrap();
        let mut mock = MockHidTransport::new(0, true);
        let mut client = BetopKeyboardClient::new(&mut mock, &layout, Some(0));

        let mut cmap = HashMap::new();
        cmap.insert("ESC".into(), [255, 0, 128]);
        let pk = client.set_per_key_rgb(&cmap).unwrap();
        assert_eq!(pk.len(), 22);
        assert_eq!(&pk[0][1..5], &[0x05, 0x10, 0x00, 0x80]);
        assert_eq!(&pk[1][1..4], &[0x14, 28, 0]);
        assert_eq!(&pk[21][1..4], &[0x14, 16, 20]);

        let mut km = HashMap::new();
        km.insert("ESC".into(), "CTRL+C".into());
        let k_base = client.set_keymap(&km, "base").unwrap();
        assert_eq!(k_base.len(), 21);
        assert_eq!(&k_base[0][1..4], &[0x10, 28, 0]);

        let mut km_fn = HashMap::new();
        km_fn.insert("F1".into(), "DISABLE".into());
        let k_fn = client.set_keymap(&km_fn, "fn").unwrap();
        assert_eq!(&k_fn[0][1..4], &[0x12, 28, 0]);

        let steps = vec![serde_json::json!({"type":"key","code":4,"pressed":true,"delay_ms":25})];
        let mc = client.set_macros(&steps, 2).unwrap();
        assert_eq!(mc.len(), 1);
        assert_eq!(&mc[0][1..4], &[0x09, 8, 0]);

        let st = client.set_settings(3, 15, true, 0).unwrap();
        assert_eq!(st.len(), 1);
        assert_eq!(&st[0][1..7], &[0x07, 0x10, 0x00, 0x00, 0x01, 0x01]);
        assert_eq!(st[0][10], 15);
        assert_eq!(st[0][12], 3);
    }

    #[test]
    fn test_descriptor_and_battery_parser() {
        let dongle_desc = [
            0x06, 0x60, 0xFF, 0x09, 0x61, 0xA1, 0x01, 0x09, 0x62, 0x15, 0x00, 0x26, 0xFF, 0x00,
            0x95, 0x20, 0x75, 0x08, 0x81, 0x02, 0xC0,
        ];
        let (up, usage, rc, feat) = extract_descriptor_info(&dongle_desc);
        assert_eq!(up, Some(0xFF60));
        assert_eq!(usage, Some(0x61));
        assert_eq!(rc, Some(32));
        assert!(!feat);

        assert_eq!(
            parse_battery_response(&[0x20, 0x01, 0x00, 0x46, 0x00]),
            Some((70, false, "2001004600".into()))
        );
        assert_eq!(parse_battery_response(&[0x0F, 0x01, 0x00, 0x46]), None);
    }
}
