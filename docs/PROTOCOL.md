# 北通国风 84 三模键盘 `0xFF13` 通信协议文档

> 本文档所有字节定义均来自对官方驱动 `DeviceDriver.exe`（V1.0.0.2）与原厂固件 `firmware_v120_sn32f290.bin`（`HFD80CP100` / `SN32F290` V1.20）的静态逆向核对。

## 1. USB / HID 传输层

- **VID / PID**：`0x05AC` / `0x024F`（USB 有线与 2.4G 接收器共用，固件 `bcdDevice = 0x0120`）
- **配置接口**：Interface 2（有线 `/dev/hidraw3`），**Usage Page `0xFF13`**，**Usage `0x0001`**
- **报告长度**：64 字节无编号 Feature Report（Linux `HIDIOCSFEATURE(65)` / `HIDIOCGFEATURE(65)` 需在首字节前置 Report ID `0x00`，共 65 字节；下文偏移均指 **64 字节有效载荷内部偏移 `0..63`**）
- **包间延时**：`cmd_delaytime = 35 ms`（来自 `rgb-keyboard.xml`）
- **忙重试**：设备返回首字节为 `0xFF` 时，延时后重试发送

## 2. 事务帧结构

所有配置写入遵循统一事务序列：

1. **Begin**：`[0x04, 0x18, 0x00, ...]`（共 64 字节，宏写入使用 `0x19`：`[0x04, 0x19, ...]`）
2. **Command Header**：`[0x04, <cmd>, <subcmd>, 0, 0, 0, 0, 0, <pages>, 0, ...]`（`byte[8]` 为后续数据页数量）
3. **Data Pages**：连续发送 `<pages>` 个 64 字节数据包；在最后一个有效数据块末尾（单页命令通常在 `offset 14..15` 或 `offset 62..63`，多页命令在 `pages * 64 - 2`）写入魔数 **`0xAA 0x55`**
4. **End**：`[0x04, 0x02, 0x00, ...]`
5. **Save / Apply**（灯光与全局配置）：`[0x04, 0xF0, 0x00, ...]`

## 3. 已验证命令表（`DeviceDriver.exe` + `firmware_v120_sn32f290.bin`）

| 命令字节 | 含义 | 页数 | 固件 Flash 目标地址 | 备注 |
| :--- | :--- | :---: | :--- | :--- |
| `0x18` / `0x19` | 事务开始（普通 / 宏） | - | RAM 状态机 | `0x19` 用于宏上传 |
| `0x02` | 事务结束 | - | - | 提交当前写入 |
| `0xF0` | 保存生效 | - | - | 写入配置后持久化 |
| `0xF5` | 回读配置 | 1 | - | 通过 `HIDIOCGFEATURE` 读取 |
| `0x13` | 全局 RGB 灯效 | 1 | `0x9800` | 20 种模式 + 亮度/速度/方向/色彩 |
| `0x23` | 单键自定义 RGB | 9 (按需) | `0x9C00` | 每灯 4 字节 `[light_idx, R, G, B]` |
| `0x10` / `0x11` | 基础层按键映射 (Base) | 9 | `0x9400` | 576 字节，覆盖 `key_index` 槽位 |
| `0x26` / `0x27` | Fn 层按键映射 (Fn Layer) | 9 | `0xAC00` | 576 字节，受 `fnlayer_disable` 约束 |
| `0x15` | 宏定义表 | 动态 | 外部/内部宏区 | 每步 4 字节动作+延时，尾标 `0xAA 0x55` |
| `0x28` | 系统设置 | 1 | - | `byte[2]=0x5A`，含防抖档位/休眠/锁 Win |
| `0x20` | 扩展键位/模式配置 | 多页 | - | 尾标 `0xAA 0x55` |
| `0x72` | 状态/同步命令 | 1 | - | 设备同步与状态查询 |

## 4. 核心负载字节布局

### 4.1 全局灯效 (`0x13` 有线 / `0x05` 2.4G, 16 字节有效区)
Header（有线）：`[0x04, 0x13, 0x00, ..., byte[8]=0x01]`
Data Page（16 字节有效区 + 0 填充，有线与 2.4G 共用）：
- `byte[0]`: `mode` (`0` = 关闭背光，`1..19` = 静态恒亮 .. 来回穿梭)
- `byte[1]`: `red` (`0..255`)
- `byte[2]`: `green` (`0..255`)
- `byte[3]`: `blue` (`0..255`)
- `byte[8]`: `rainbow` (`0` 单色 / `1` 七彩)
- `byte[9]`: `brightness` (`0..5`)
- `byte[10]`: `speed` (`1..5`)
- `byte[11]`: `direction` (`0` 或 `1`)
- `byte[14..15]`: `0xAA, 0x55`

### 4.2 单键自定义 RGB (`0x23`, 9 页 = 576 字节)
Header：`[0x04, 0x23, 0x00, ..., byte[8]=pages]`
Payload（按 `light_index` 槽位，每键 4 字节）：
- 点亮：`[light_index & 0xFF, R, G, B]`
- 熄灭：`[0xFF, 0x00, 0x00, 0x00]`
- 末尾（`pages * 64 - 2`）：`0xAA, 0x55`

### 4.3 按键映射 (`0x11` Base 层 / `0x27` Fn 层, 9 页 = 576 字节)
Header：`[0x04, 0x11_or_0x27, 0x00, ..., byte[8]=0x09]`
Payload（每键 4 字节，按 `key_index` 偏移 `(key_index - 1) * 4` 排列）：
- **普通按键**：`[0x00, 0x00, hid_usage, 0x00]`（修饰键如 Ctrl/Shift 放在 `byte[1]` 位掩码）
- **组合键**：`[0x01, mod_mask, hid_usage, 0x00]`
- **多媒体**：`[0x03, 0x00, usage_lo, usage_hi]`
- **鼠标功能**：`[0x02, btn_or_wheel, 0x00, 0x00]`
- **绑定宏**：`[0x04, macro_id, repeat_mode, repeat_count]`
- **禁用按键**：`[0xFF, 0x00, 0x00, 0x00]`
- 末尾（`574..575`）：`0xAA, 0x55`

### 4.4 宏数据 (`0x15`, 动态页数)
Begin 使用 `0x04 0x19`；Header `[0x04, 0x15, 0x00, ..., byte[8]=pages]`。
每个动作 4 字节：`[flags_and_type, key_or_btn, delay_lo, delay_hi]`（`flags_and_type` 高位编码按下/松开与键盘/鼠标类型，延时单位 ms），数据末尾 `pages * 64 - 2` 处写 `0xAA, 0x55`。

### 4.5 系统设置 (`0x28`, 1 页)
Header：`[0x04, 0x28, 0x00, ..., byte[8]=0x01]`
Data Page：
- `byte[0]`: `0x00`
- `byte[1]`: `profile_id` (`0..3`)
- `byte[2]`: `0x5A`（固定标识）
- `byte[3]`: `win_lock` (`0`/`1`)
- `byte[4]`: `debounce_level` (`1..5`，对应 2ms..21ms 五档防抖)
- `byte[5]`: `sleep_minutes_or_tier`
- `byte[62..63]`: `0xAA, 0x55`

### 4.6 2.4G 无线接收器 33 字节协议 (`MI_03` / `/dev/hidraw4`, `0xFF60`)
- **接口**：2.4G 接收器 `Usage Page 0xFF60` 的 **32 字节** Output/Input 通道（`/dev/hidraw4`，`input3`），而非 64 字节的 `/dev/hidraw5`
- **线缆帧格式（33 字节 `os.write`）**：
  - `wire[0] = 0x00`（Report ID）
  - `wire[1] = cmd`，`wire[2] = payload_len`，`wire[3] = sub_or_chunk_seq`
  - `wire[4..31]`：最多 28 字节有效载荷（不足补 `0x00`）
  - `wire[32] = sum(wire[0:32]) & 0xFF`（8 位校验和）
- **应答确认（ACK）**：轮询 `os.read` 直到 `resp[0:3] == wire[1:4]`
- **2.4G 命令表**：
  - `0x05`（`len=0x10`, `sub=0x00`）：全局灯效（16 字节载荷同 4.1；`mode=0x80` 切入自定义单键模式）
  - `0x14`（`len=28/16`, `seq=0..20`）：单键自定义 RGB（576 字节按 28 字节分 21 片）
  - `0x10` / `0x12`（`len=28/16`, `seq=0..20`）：Base / Fn 层按键映射（576 字节分 21 片）
  - `0x09`（`len<=28`, `seq=0..N`）：宏数据分片上传
  - `0x07`（`len=0x10`, `sub=0x00`）：系统设置（`[0]=0x00, [1]=0x01, [2]=win_lock, [6]=sleep_min, [8]=debounce, [14..15]=0xAA 0x55`）
  - `0x20`（`len=0x01`, `sub=0x00`）：实时电量查询（`resp[2]=charging`, `resp[3]=level%`）

## 5. 实机验证边界说明
- 有线 `0xFF13` 与 2.4G `0xFF60`（`MI_03` 32B 协议）均已在 `DeviceDriver.exe` 反汇编中核实；2.4G 电量查询 `0x20 0x01` 与灯效写入 `0x05` 已在 `/dev/hidraw4` 实机通道验证。
