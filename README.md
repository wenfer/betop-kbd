# 北通国风 84 三模机械键盘 — 跨平台开源驱动

针对 **北通国风 84 三模机械键盘**（`05ac:024f`，支持 **USB 有线** 与 **2.4G 无线**）的跨平台开源驱动与可视化控制台，提供零依赖 Python CLI / Web 面板与原生 Tauri v2 桌面客户端。

## 功能特性

- **双模完整驱动支持**：同时支持 USB 有线（`0xFF13` 64 字节 Feature Report）与 2.4G 无线接收器（`0xFF60` 33 字节协议），支持 **2.4G 实时电量读取**。
- **可视化控制台（支持灯效热重载）**：82 键物理布局画布，支持 20 种灯效（含背光开关与参数实时热重载）、单键 RGB 上色、Base/Fn 双层改键、宏编辑、5 档防抖延迟与配置 JSON 导入导出。
- **跨平台原生客户端 (Tauri v2 + Rust)**：一套前端界面同时驱动 Linux（原生 `/dev/hidraw`）、Windows 与 macOS（`hidapi`），并提供开箱即用的 Linux `.deb` 安装包。
- **Linux 生态集成**：自动部署非 root `udev` 权限规则与 `hid_apple fnmode=2` 修复配置（解决 2.4G 下 F1–F12/Fn 错乱）。
- **通信协议文档**：[USB & 2.4G HID 通信协议文档](docs/PROTOCOL.md)

## 快速开始

### 1. 检测键盘状态
```bash
python3 -m betop_kbd detect
```

### 2. 安装 Linux 权限规则与 Fn 修复（一次性）
```bash
sudo bash scripts/install_linux_rules.sh
```

### 3. CLI 常用命令（加 `--dry-run` 可安全预览报文）
```bash
# 设置灯效（模式 11，亮度 5，速度 3，橙色）
python3 -m betop_kbd light --mode 11 --brightness 5 --speed 3 --color '#FF8000' --dry-run

# 单键 RGB
python3 -m betop_kbd per-key --all '#102030' --set ESC='#FF0000' --dry-run

# 基础层 / Fn 层改键
python3 -m betop_kbd remap --layer fn --key F1 --to MEDIA_PREV --dry-run

# 防抖档位 (1..5) 与休眠时间
python3 -m betop_kbd settings --debounce 1 --sleep 10 --dry-run
```

### 4. 启动本地 Web 配置界面
```bash
python3 -m betop_kbd serve --port 8765
# 浏览器打开 http://127.0.0.1:8765
```

## 跨平台原生桌面客户端 (Tauri v2 + Rust，支持 Linux / Windows / macOS)

`desktop/` 目录提供与 Web 界面共享同一套 UI 的原生桌面客户端（Linux 走原生 `/dev/hidraw`，Windows 与 macOS 走 `hidapi`）：

```bash
cd desktop
npm install
npm run build:deb   # Linux 下直接打包 .deb（自动附带 udev 与 hid_apple fnmode=2 规则）
```

- **Linux**：安装生成的 `.deb` 包后自动配置 `udev` 非 root 权限与 `hid_apple fnmode=2`（无需手动执行安装脚本）。
- **Windows**：免装驱动，可直接通过 GitHub Actions（[.github/workflows/release.yml](.github/workflows/release.yml)）构建 `.msi` / `.exe`。
- **macOS**：构建 `.dmg` 后首次运行请在「系统设置 → 隐私与安全性 → 输入监控」中允许应用访问 HID 设备。

## 运行测试
```bash
python3 -m unittest discover -s tests -v
cargo test --manifest-path desktop/src-tauri/Cargo.toml
```
