# 北通国风 84（HFD80CP100 / SN32F290）V1.20 固件分析与 QMK 移植评估报告

> 本文档基于对官方安装包提取的 `reverse/firmware_v120_sn32f290.bin`（256 KB）与 `reverse/firmware_updater_v120.exe` 的静态分析结果。

## 1. 主控与 Bootloader 信息

- **主控芯片**：丝印/官方命名 **`HFD80CP100`**，在 Sonix ISP 更新工具中识别为 **`SN32F290`**（ARM Cortex-M0 内核，32 位 Thumb 指令集），与社区已移植 QMK 的 **Ajazz AK820 Pro（`HFD80CP100` / `SN32F299`）** 同属一套芯片家族。
- **固件版本号**：`V1.20`（`2024-01-11`，工具链标识 `SI-2195-1.14 F98 Pro 5040135 4000mAh_HFD80CP100_V1.20_20240111_0x4ACA.exe`）。
- **ISP Bootloader 参数**（来自 `firmware_updater_v120.exe`）：
  - ISP USB VID/PID：**`0x0C45:0x800A`**
  - ISP 校验密码字符串：`12345678`（连接配置串 `123456780C45800ASN32F290`）
  - 固件镜像为**未加密明文 ARM Cortex-M0 二进制**，可直接反汇编分析与备份恢复。

## 2. `V1.20` 固件二进制结构实测

### 2.1 中断向量表与入口
- **固件大小**：`262,144` 字节（`256 KB`，`0x00000..0x3FFFF`）
- **初始栈指针 (SP)**：`0x20002D90`（位于 SRAM 区 `0x20000000+`）
- **复位向量 (Reset_Handler)**：`0x00013195`（Thumb 模式）
- **活跃中断向量**：共 38 个非零向量，涵盖 SysTick (`vec[15]=0x1220d`)、HardFault (`0x0999`) 及多个外部外设 IRQ（`0x0981`, `0x0f43`, `0x12897`, `0x129cd` 等）。

### 2.2 Flash 空间分布
| 地址范围 | 用途（实测） |
| :--- | :--- |
| `0x00000 .. 0x07FFF` | 主程序代码、USB/HID 描述符（`0x13668` 处含 `0xFF13` 报告描述符） |
| `0x08000 .. 0x0BFFF` | 用户配置存储区（含 `0x8F80`、`0x9400` Base 键位、`0x9800` 灯效、`0x9C00` 单键 RGB、`0xAC00` Fn 键位） |
| `0x0C000 .. 0x19277` | 主控制逻辑、表数据与字面量池 |
| `0x1A000 .. 0x3EFFF` | 全 `0xFF` 空闲 Flash（约 148 KB） |
| `0x3FFFC .. 0x3FFFF` | 尾部校验标记 `55 55 AA AA` |

### 2.3 外设寄存器引用（Thumb 字面量池统计）
| 外设基址页 | 引用次数 | 对应 SN32F290 模块 |
| :--- | :---: | :--- |
| `0x40044000` / `0x40046000` / `0x40048000` / `0x4004A000` | 114 | GPIO P0 / P1 / P2 / P3（6×20 矩阵行列、RGB 通道、旋钮编码器） |
| `0x4005C000` / `0x4005E000` | 60 | USB SIE / 系统时钟控制 |
| `0x40000000 .. 0x4001C000` | 69 | 定时器 (CT16B/CT32B)、SPI / UART（无线模组通信与灯控时序） |
| `0xE000E000` | 30 | Cortex-M0 NVIC / SysTick |

## 3. QMK / Vial 移植可行性评估

### 3.1 结论：**技术上可行，但当前阶段不建议直接刷机，应先硬件测绘**
- **有利条件**：
  1. 同款 `HFD80CP100`（`SN32F299`）已有开源 QMK/ChibiOS 移植先例（如 GitHub `fpb/ajazz-ak820-pro`），ChibiOS 启动代码与 USB 驱动可高度复用。
  2. 你拥有完整的原厂 `V1.20` 256 KB 固件镜像，可随时用于对照分析或恢复。
- **关键限制与风险**：
  1. **三模无线失效**：社区 `SN32F299` / `SonixQMK` 移植通常只实现 **USB 有线模式**；一旦刷入标准 QMK，2.4G 与蓝牙模块通信协议未被开源实现，键盘将退化为纯有线键盘。
  2. **PCB 引脚未测绘**：虽然软件 XML 已给出 `6×20` 逻辑矩阵（82 键），但物理 GPIO 引脚（P0/P1/P2/P3 哪几个脚接行、哪几个脚接列、RGB 控制脚、EC11 旋钮 A/B 相脚及拨动开关引脚）必须拆壳并用万用表核实后，才能编写 `config.h` 和 `keyboard.json`；**绝对禁止直接刷入 Ajazz AK820 Pro 的现成二进制固件**。
  3. **救砖前提**：刷机前必须先确认在本地可通过 `0C45:800A` ISP 模式（短接 PCB BOOT 触点上电）刷回 `reverse/firmware_v120_sn32f290.bin` 或通过 Windows 下运行 `reverse/firmware_updater_v120.exe` 恢复原厂固件。

## 4. 后续如果决定移植 QMK 的标准路线图

1. **阶段 A（不断电、零风险）**：先使用本项目的自维护 Python 驱动 + Web UI 满足日常改键、宏与 RGB 需求，保留完整三模功能。
2. **阶段 B（硬件测绘）**：拆开键盘底壳，对照 `HFD80CP100` 封装引脚定义，用万用表蜂鸣档记录：
   - 6 根 Row 线与 20 根 Col 线的对应 GPIO；
   - 旋钮 EC11 A/B/SW 三个引脚的对应 GPIO；
   - RGB 灯珠数据线（或行列驱动 IC）引脚；
   - BOOT 短接触点位置（验证能否稳定进入 `0C45:800A`）。
3. **阶段 C（基于 `fpb/ajazz-ak820-pro` 适配编译）**：Fork `fpb/ajazz-ak820-pro`，新建 `keyboards/betop/guofeng84/`，填入实测 `matrix_pins`、`encoder`、`ws2812`/`rgb_matrix` 映射表，开启 `VIA_ENABLE = yes` 或 `VIAL_ENABLE = yes`，使用 `SonixFlasherC` 刷写并验证。
