#!/usr/bin/env python3
"""Build a standalone Linux .deb package for the Betop Guofeng 84 Tauri desktop app."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TAURI_DIR = REPO_ROOT / "desktop" / "src-tauri"
BIN_PATH = TAURI_DIR / "target" / "release" / "betop-kbd"
DIST_DIR = REPO_ROOT / "dist"


def dpkg_arch() -> str:
    return subprocess.check_output(["dpkg", "--print-architecture"], text=True).strip()


def main() -> None:
    if not BIN_PATH.exists():
        subprocess.run(
            ["cargo", "build", "--release", "--manifest-path", str(TAURI_DIR / "Cargo.toml")],
            check=True,
        )

    arch = dpkg_arch()
    version = "0.1.0"
    pkg_name = f"betop-kbd_{version}_{arch}"
    stage = DIST_DIR / f"{pkg_name}_staging"
    if stage.exists():
        shutil.rmtree(stage)

    # 1. Binary
    bin_dir = stage / "usr" / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(BIN_PATH, bin_dir / "betop-kbd")
    os.chmod(bin_dir / "betop-kbd", 0o755)

    # 2. Desktop entry & icons
    apps_dir = stage / "usr" / "share" / "applications"
    apps_dir.mkdir(parents=True, exist_ok=True)
    (apps_dir / "betop-kbd.desktop").write_text(
        "[Desktop Entry]\n"
        "Categories=Utility;HardwareSettings;\n"
        "Comment=北通国风 84 三模机械键盘控制台 (USB / 2.4G)\n"
        "Exec=betop-kbd\n"
        "Icon=betop-kbd\n"
        "Name=北通国风 84 键盘控制台\n"
        "Name[en]=Betop Guofeng 84 Console\n"
        "Terminal=false\n"
        "Type=Application\n",
        encoding="utf-8",
    )

    icon_map = [
        ("32x32.png", "32x32"),
        ("128x128.png", "128x128"),
        ("128x128@2x.png", "256x256"),
    ]
    for src_name, dim in icon_map:
        dst_dir = stage / "usr" / "share" / "icons" / "hicolor" / dim / "apps"
        dst_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(TAURI_DIR / "icons" / src_name, dst_dir / "betop-kbd.png")
    svg_dir = stage / "usr" / "share" / "icons" / "hicolor" / "scalable" / "apps"
    svg_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(TAURI_DIR / "icons" / "icon.svg", svg_dir / "betop-kbd.svg")

    # 3. udev rules & hid_apple fnmode=2
    udev_dir = stage / "usr" / "lib" / "udev" / "rules.d"
    udev_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO_ROOT / "linux" / "99-betop-guofeng-kbd.rules", udev_dir / "60-betop-guofeng-kbd.rules")

    mod_dir = stage / "usr" / "lib" / "modprobe.d"
    mod_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO_ROOT / "linux" / "hid_apple-betop.conf", mod_dir / "hid_apple-betop.conf")

    # 4. DEBIAN control + maintainer scripts + md5sums
    deb_dir = stage / "DEBIAN"
    deb_dir.mkdir(parents=True, exist_ok=True)
    installed_kb = sum(p.stat().st_size for p in stage.rglob("*") if p.is_file()) // 1024
    (deb_dir / "control").write_text(
        f"Package: betop-kbd\n"
        f"Version: {version}\n"
        f"Architecture: {arch}\n"
        f"Maintainer: betop-kbd contributors\n"
        f"Section: utils\n"
        f"Priority: optional\n"
        f"Installed-Size: {installed_kb}\n"
        f"Depends: libwebkit2gtk-4.1-0, libgtk-3-0\n"
        f"Recommends: udev\n"
        f"Description: Betop Guofeng 84 tri-mode mechanical keyboard driver and console\n"
        f" Native Tauri desktop console with USB (0xFF13) and 2.4G (0xFF60) HID\n"
        f" support, plus udev hidraw permissions and hid_apple fnmode=2 fix.\n",
        encoding="utf-8",
    )

    for script_name in ("postinst", "postrm"):
        dst = deb_dir / script_name
        shutil.copy2(TAURI_DIR / "debian" / script_name, dst)
        os.chmod(dst, 0o755)

    md5_lines = []
    for p in sorted(stage.rglob("*")):
        if p.is_file() and deb_dir not in p.parents:
            rel = p.relative_to(stage).as_posix()
            digest = hashlib.md5(p.read_bytes()).hexdigest()
            md5_lines.append(f"{digest}  {rel}")
    (deb_dir / "md5sums").write_text("\n".join(md5_lines) + "\n", encoding="utf-8")

    DIST_DIR.mkdir(parents=True, exist_ok=True)
    out_deb = DIST_DIR / f"{pkg_name}.deb"
    subprocess.run(["dpkg-deb", "--root-owner-group", "--build", str(stage), str(out_deb)], check=True)
    shutil.rmtree(stage)
    print(f"Built {out_deb}")


if __name__ == "__main__":
    main()
