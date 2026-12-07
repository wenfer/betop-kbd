#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"

if [[ $EUID -ne 0 ]]; then
  echo "请使用 sudo 运行此脚本：sudo bash $0"
  exit 1
fi

install -m 0644 "$REPO_ROOT/linux/99-betop-guofeng-kbd.rules" /etc/udev/rules.d/99-betop-guofeng-kbd.rules
install -m 0644 "$REPO_ROOT/linux/hid_apple-betop.conf" /etc/modprobe.d/hid_apple-betop.conf

udevadm control --reload-rules
udevadm trigger --subsystem-match=hidraw

if [[ -w /sys/module/hid_apple/parameters/fnmode ]]; then
  echo 2 > /sys/module/hid_apple/parameters/fnmode
fi

if command -v update-initramfs >/dev/null 2>&1; then
  update-initramfs -u
fi

echo "完成！已安装 udev 规则与 hid_apple fnmode=2。可运行 'python3 -m betop_kbd detect' 验证权限。"
