"""Command-line interface for Betop Guofeng 84 keyboard driver."""

from __future__ import annotations

import argparse
import json
import sys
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
from .layout import KeyboardLayout
from .protocol import BetopKeyboardClient


def parse_hex_color(s: str) -> tuple[int, int, int]:
    """Parse '#RRGGBB' or 'RRGGBB' into (r, g, b)."""
    c = s.strip().lstrip("#")
    if len(c) != 6:
        raise ValueError(f"Invalid RGB color {s!r}, expected #RRGGBB")
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


def _open_client(dry_run: bool, delay_ms: int | None = None) -> tuple[BetopKeyboardClient, MockHidTransport | None]:
    layout = KeyboardLayout.load()
    if dry_run:
        mock = MockHidTransport()
        return BetopKeyboardClient(mock, layout, delay_ms=0 if delay_ms is None else delay_ms), mock
    dev = find_vendor_device()
    if dev is None:
        raise RuntimeError("未检测到北通国风 84 (05ac:024f, 0xFF13/0xFF60) 设备。请确认有线或 2.4G 已接入。")
    transport = LinuxHidrawTransport(
        dev.hidraw_path,
        use_output_report=not dev.has_feature,
        is_24g=dev.use_24g_protocol,
    )
    return BetopKeyboardClient(transport, layout, delay_ms=delay_ms), None


def cmd_detect(_args: argparse.Namespace) -> int:
    devices = enumerate_devices()
    fnmode = get_hid_apple_fnmode()
    sys_mode = get_system_mode_info()
    print("=== 检测到的北通国风 84 (05ac:024f) HID 接口 ===")
    if not devices:
        print("未发现 05ac:024f 设备。")
    for d in devices:
        up = f"0x{d.usage_page:04X}" if d.usage_page is not None else "unknown"
        conn = "2.4G 无线" if d.connection_mode == "2.4g" else "USB 有线"
        mode_tag = "Feature" if d.has_feature else f"Output/Input {d.report_count or 64}B"
        tag = f" [厂商配置通道 {up} · {mode_tag}]" if d.is_vendor_config else ""
        perm = "可读写" if d.accessible else "无权限 (仅 root)"
        print(f"  {d.hidraw_path}: {d.hid_name} ({conn}) | usage_page={up} | driver={d.driver} | {perm}{tag}")
    print(f"hid_apple fnmode = {fnmode if fnmode is not None else '未加载'} (推荐 fnmode=2)")
    print(f"当前系统模式: {sys_mode['label']} ({sys_mode['sublabel']}) | 硬件切换: Fn+W (Win) / Fn+E (Mac)")
    bat = query_battery_level()
    if bat.get("available"):
        chg = "充电中" if bat.get("charging") else "未充电"
        print(f"当前电量: {bat['level']}% ({chg}) · {bat['hidraw']}")
    elif bat.get("supported"):
        print(f"当前电量: 暂不可用 ({bat.get('reason')})")
    return 0


def cmd_battery(_args: argparse.Namespace) -> int:
    bat = query_battery_level()
    if bat.get("available"):
        chg = "充电中" if bat.get("charging") else "未充电"
        print(f"当前电量: {bat['level']}% ({chg}) · {bat['hidraw']}")
        return 0
    print(f"无法读取电量: {bat.get('reason', '未知原因')}")
    return 1


def cmd_light(args: argparse.Namespace) -> int:
    client, mock = _open_client(args.dry_run)
    try:
        mode: int | str = 0 if args.off else (int(args.mode) if args.mode.isdigit() else args.mode)
        rgb = parse_hex_color(args.color)
        client.set_lighting(
            mode=mode,
            brightness=args.brightness,
            speed=args.speed,
            direction=args.direction,
            color_rgb=rgb,
            rainbow=args.rainbow,
            enabled=not args.off,
        )
        if mock:
            print(f"[dry-run] 已生成 {len(mock.sent_packets)} 个 64B Feature Report:")
            for i, pkt in enumerate(mock.sent_packets):
                print(f"  [{i}] {pkt[:16].hex()} ... {pkt[-2:].hex()}")
        else:
            print("背光已关闭。" if args.off else f"灯效已下发: mode={args.mode}, brightness={args.brightness}, speed={args.speed}")
        return 0
    finally:
        client.transport.close()


def cmd_per_key(args: argparse.Namespace) -> int:
    client, mock = _open_client(args.dry_run)
    try:
        cmap: dict[int | str, tuple[int, int, int]] = {}
        if args.all:
            base_rgb = parse_hex_color(args.all)
            for k in client.layout.keys:
                cmap[k.key_index] = base_rgb
        for item in args.set or []:
            if "=" not in item:
                raise ValueError(f"Invalid --set format {item!r}, expected KEY=#RRGGBB")
            k_name, col = item.split("=", 1)
            cmap[k_name] = parse_hex_color(col)
        client.set_per_key_rgb(cmap)
        if mock:
            print(f"[dry-run] 单键 RGB 已生成 {len(mock.sent_packets)} 个数据包 (设置 {len(cmap)} 键)")
        else:
            print(f"单键 RGB 已下发 ({len(cmap)} 键)")
        return 0
    finally:
        client.transport.close()


def cmd_remap(args: argparse.Namespace) -> int:
    client, mock = _open_client(args.dry_run)
    try:
        client.set_keymap({args.key: args.to}, layer=args.layer)
        if mock:
            print(f"[dry-run] {args.layer} 层改键 {args.key} -> {args.to}: {len(mock.sent_packets)} 包")
        else:
            print(f"已写入 {args.layer} 层改键: {args.key} -> {args.to}")
        return 0
    finally:
        client.transport.close()


def cmd_macro(args: argparse.Namespace) -> int:
    steps = json.loads(Path(args.file).read_text(encoding="utf-8"))
    client, mock = _open_client(args.dry_run)
    try:
        client.set_macros(steps, macro_id=args.id)
        if mock:
            print(f"[dry-run] 宏 #{args.id} ({len(steps)} 步): {len(mock.sent_packets)} 包")
        else:
            print(f"宏 #{args.id} 已写入 ({len(steps)} 步)")
        return 0
    finally:
        client.transport.close()


def cmd_settings(args: argparse.Namespace) -> int:
    client, mock = _open_client(args.dry_run)
    try:
        client.set_settings(debounce=args.debounce, sleep_minutes=args.sleep, win_lock=args.win_lock)
        if mock:
            print(f"[dry-run] 系统设置已生成 {len(mock.sent_packets)} 包 (debounce={args.debounce}, sleep={args.sleep}m)")
        else:
            print(f"系统设置已下发 (debounce={args.debounce}, sleep={args.sleep}m)")
        return 0
    finally:
        client.transport.close()


def cmd_profile(args: argparse.Namespace) -> int:
    path = Path(args.path)
    if args.action == "show":
        print(path.read_text(encoding="utf-8"))
        return 0
    if args.action == "save":
        default_profile: dict[str, Any] = {
            "lighting": {"mode": 11, "brightness": 5, "speed": 3, "direction": 0, "color": [255, 128, 0], "rainbow": False},
            "per_key": {},
            "keymap": {"base": {}, "fn": {}},
            "settings": {"debounce": 2, "sleep_minutes": 5, "win_lock": False, "profile_id": 0},
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(default_profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"已生成默认配置模板: {path}")
        return 0
    if args.action == "load":
        profile = json.loads(path.read_text(encoding="utf-8"))
        client, mock = _open_client(args.dry_run)
        try:
            res = client.apply_profile(profile)
            print(f"{'[dry-run] ' if mock else ''}配置应用完成: {res}")
            return 0
        finally:
            client.transport.close()
    raise ValueError(f"Unknown profile action: {args.action}")


def cmd_serve(args: argparse.Namespace) -> int:
    from .web import serve_web_ui

    serve_web_ui(host=args.host, port=args.port, force_mock=args.mock)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="betop-kbd", description="北通国风 84 三模键盘自维护驱动工具")
    sub = p.add_subparsers(dest="subcmd", required=True)

    s_det = sub.add_parser("detect", help="检测键盘 HID 接口与权限状态")
    s_det.set_defaults(func=cmd_detect)

    s_bat = sub.add_parser("battery", help="读取 2.4G 无线模式下的键盘当前电量")
    s_bat.set_defaults(func=cmd_battery)

    s_lg = sub.add_parser("light", help="设置全局 RGB 灯效")
    s_lg.add_argument("--mode", default="11", help="灯效编号(0=关, 1..19)或中文名")
    s_lg.add_argument("--off", action="store_true", help="关闭键盘背光 (mode=0)")
    s_lg.add_argument("--brightness", type=int, default=5, help="亮度 0..5")
    s_lg.add_argument("--speed", type=int, default=3, help="速度 1..5")
    s_lg.add_argument("--direction", type=int, default=0, choices=[0, 1], help="方向 0 或 1")
    s_lg.add_argument("--color", default="#FF8000", help="RGB 颜色 #RRGGBB")
    s_lg.add_argument("--rainbow", action="store_true", help="开启七彩模式")
    s_lg.add_argument("--dry-run", action="store_true", help="仅生成报文不写入硬件")
    s_lg.set_defaults(func=cmd_light)

    s_pk = sub.add_parser("per-key", help="设置单键自定义 RGB")
    s_pk.add_argument("--all", help="统一填充颜色 #RRGGBB")
    s_pk.add_argument("--set", action="append", help="指定单键颜色 KEY=#RRGGBB")
    s_pk.add_argument("--dry-run", action="store_true")
    s_pk.set_defaults(func=cmd_per_key)

    s_rm = sub.add_parser("remap", help="单键映射 (Base/Fn 层)")
    s_rm.add_argument("--layer", choices=["base", "fn"], default="base")
    s_rm.add_argument("--key", required=True, help="物理按键名或 key_index")
    s_rm.add_argument("--to", required=True, help="目标键值，如 A, CTRL+C, MEDIA_NEXT, DISABLE")
    s_rm.add_argument("--dry-run", action="store_true")
    s_rm.set_defaults(func=cmd_remap)

    s_mc = sub.add_parser("macro", help="上传 JSON 宏定义")
    s_mc.add_argument("--id", type=int, default=0)
    s_mc.add_argument("--file", required=True)
    s_mc.add_argument("--dry-run", action="store_true")
    s_mc.set_defaults(func=cmd_macro)

    s_st = sub.add_parser("settings", help="设置按键防抖档位、休眠与锁 Win")
    s_st.add_argument("--debounce", type=int, default=2, choices=[1, 2, 3, 4, 5])
    s_st.add_argument("--sleep", type=int, default=5, help="休眠时间(分钟)")
    s_st.add_argument("--win-lock", action="store_true")
    s_st.add_argument("--dry-run", action="store_true")
    s_st.set_defaults(func=cmd_settings)

    s_pf = sub.add_parser("profile", help="配置文件管理 (save/load/show)")
    s_pf.add_argument("action", choices=["save", "load", "show"])
    s_pf.add_argument("path")
    s_pf.add_argument("--dry-run", action="store_true")
    s_pf.set_defaults(func=cmd_profile)

    s_sv = sub.add_parser("serve", help="启动本地 Web 配置界面")
    s_sv.add_argument("--host", default="127.0.0.1")
    s_sv.add_argument("--port", type=int, default=8765)
    s_sv.add_argument("--mock", action="store_true", help="强制使用模拟设备模式")
    s_sv.set_defaults(func=cmd_serve)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1
