# 风险 — 魅族 21 Note（m2468）macOS 移植

按「最坏后果」排序。每条写清：什么会坏、怎么触发、本项目怎么规避、剩余风险多大。

## 1. 持久存储：macOS 根卷放哪里（最大的未解风险）

**问题**：完整的 macOS 要数 GB 的持久分区放系统卷和 Data 卷。手机上唯一够大的空闲空间在 `userdata`（约 449 GB，F2FS），
而 `userdata` 是红线（里面是 Flyme 的全部数据）。UniXNU 官方只有一个**实验性**流程：缩小安卓 userdata、把空出来的空间给 macOS，
依赖 TWRP Recovery。21 Note 有没有能用的 TWRP：**未知**。

**后果**：若走不通，macOS 只能每次从 RAM 种子启动（`data_gib = 32`，掉电即失），装不了 App Store 应用、登录状态不能持久保存。
这不影响 Flyme，但影响最终目标。

**规避**：本项目在「阶段 7 存储」之前不动任何分区；动之前单独做可行性验证（TWRP 是否可用、缩小 userdata 是否保数据），
并由机主单独决策。若机主不接受，替代路线是 USB-C 外接 SSD / U 盘作根卷（UEFI 有 USB 栈）或接受非持久运行。

**剩余风险**：中。不危及 Flyme。

## 2. 解锁本身（已发生）

**情况**：本机引导程序原来是锁的（E1 实测），魅族 21 Note 没有官方解锁。机主 2026-12-30 先决定暂不解锁，
当天晚些时候经第三方途径自行解锁（E1b 复核：`unlocked:yes`、`Device critical unlocked: true`，分区表与解锁前一致）。

**已付出的代价**：解锁**清空了手机数据**（解锁前内部存储已用 adb 拉到电脑）；设备验证状态不再一定是 green，
部分银行 / 支付类应用可能拒绝运行；封机、失保的可能仍然存在。

**剩余风险**：已承担。后续流程不再碰解锁相关的任何东西。

## 3. 红线分区（会彻底变砖，理论上不会由本项目触发）

`boot_a`、`vendor_boot*`、`dtbo*`、`init_boot*`、`super`、`metadata`、`userdata`、`modem*`、`xbl*`、`abl`、`tz`、`persist`、
`fsc`/`fsg`、`modemst*`、`misc`、`recovery*`。本项目**永不写**这些分区，所有文档和 `AGENTS.md` 都把它们列为禁止项，
`docs/FLASHING.md` 的每条写命令都要单独确认。

**后果**：写错任何一个都可能让 Flyme 起不来或丢 IMEI；`modemst*`/`fsc`/`fsg` 损坏后射频校准丢失，只能返厂。

**剩余风险**：极低，前提是**每条命令都经你本人核对分区名**。脚本里没有任何 `fastboot flash` 调用；刷写永远是手动命令。

## 4. 槽 b 可靠性（E4 已在本机验证）

**问题**：leluo123 记录「slot b 不可靠，刷完必须 `--set-active=a`」；魅族 20 / 魅族 21 的 UniXNU 移植一直把 `boot_b` 当测试槽用，成功。

**后果**：最坏是槽 b 启动失败、黑屏或重启循环；ABL 的 7 次重试计数耗尽后**自动掉回 fastboot**（魅族 20 实测），然后 `--set-active=a` 回 Flyme。

**E4 实测（2026-12-30）**：E1 时槽 b 带的 `unbootable:yes` 在刷 `boot_b` 时被 ABL 清掉；ABL 正常启动了槽 b；固件死循环后
长按电源 + 音量下 + 电源能回 fastboot；`--set-active=a` 后回 Flyme。retry-count 7 → 5（一次启动 + 一次进 fastboot）。
**规避**：只写 `boot_b`；每轮测试后 `--set-active=a` 并让 Flyme 完整启动一次；`boot_a` 永不改动；电量 ≥ 50%；
每次刷后看一眼 `slot-unbootable:b` 是 `no` 再重启。

**剩余风险**：低。计数归零自动回 fastboot 这一条仍是魅族 20 结论，但本机已验证组合键 fastboot 可用，兜底成立。

## 5. ESP 被破坏（rawdump 分区的本性）

**问题**：`rawdump` 是高通的崩溃转储分区。leluo123 在 21 Note 上两次遇到 ESP 内容莫名损坏（黑屏无端口，fastboot 仍正常），
推断是 Flyme 崩溃时写了这个分区。

**后果**：macOS 载荷丢失，UEFI 起来但找不到内核。**不影响 Flyme**（Flyme 自己不用这个分区的旧内容）。

**规避**：重刷 `esp.img` 即修复。ESP 上的 `Payloads/scratch-data.img` 是首次安装的 Data 种子（`installation-seed-macos` 产物，与 CI 缓存里的一份逐字节相同，
本地另存在 `images/kernel-run-<run>/installation-seed/`）；它坏了就重刷，macOS 这一侧还没有任何用户数据。平台种子本身在 CI secret 里，不在 ESP 上。

**剩余风险**：中（会发生），但可恢复。

## 6. 面板「坏状态」

**问题**：leluo123 记录黑屏无端口、和 ESP 损坏表现一样，修复要刷原厂三件套进 recovery 让原厂驱动复位面板。

**后果**：屏幕不亮，但 fastboot 可能仍在。**这一条是唯一可能逼你动 `recovery_a` 的情况**——那是红线，属于机主决策，不是本项目流程。

**规避**：先重刷 ESP 排除；UEFI 阶段不动面板初始化（沿用 bootloader 已点亮的帧缓冲，PcdFrameBuffer 1264×2780），
面板完整初始化序列（天马 ILI7838E）只在真正需要重新点屏时才移植。

**实测补充**（E4 启动 3，2026-12-30）：UEFI 的图形控制台（GOP）在 bootloader 帧缓冲上正常画出了 UniXNU 菜单和「找不到系统」画面，这条路径成立。

**剩余风险**：低（初期不碰面板），升到中当我们开始做面板初始化。

## 7. 触摸可能永远不可用

**问题**：leluo123 的主线 Linux 移植里，Goodix Berlin 触摸（QUP SE4 SPI + GPI DMA）始终读不到数据：MISO 被外部持续拉低，
上拉测试证明该线被硬件拉死 → 判定硬件级故障（可能是个体）。

**后果**：macOS 下没有触摸输入。操作要靠按键（音量上/下、电源）和 USB 键鼠。

**实测补充**（E4 启动 3）：UEFI 阶段的按键输入也还没接上（`[Bds] Connect ConIn failed – Not Found!!!`），菜单目前只能靠倒计时进默认项；不影响自动启动，但影响选菜单项。

**规避**：`board.toml` 的 `[adt.buttons]` 已声明 hold/voldown/volup；UEFI 阶段只需按键 reboot。触摸驱动在「阶段 5 输入」再做，
到时先用你的机器实测，不要预设它能用。

**剩余风险**：高（若你的机器也是同样硬件状态）。只影响体验，不影响能否启动。

## 8. 内存图未核实

**问题**：UEFI 内存图沿用魅族 20 的 `MemoryMapLib`。魅族 20 的图里列了三块 no-map 区（ADSP MHI 0x81f00000、Global Sync 0x82600000、
TZ Stat 0x82700000），21 Note 的运行时设备树里**没有**这三块。

**后果**：若 21 Note 也有这些区域但没列进 UEFI 内存图，EFI 内存分配可能撞到 XPU 围栏页 → 启动时硬件错误 → 直接回 fastboot。

**规避**：E1 用 `fastboot getvar all` 和 FdtBlob DTB 核对保留区；首次启动先看 UEFI 是否过 SEC。

**剩余风险**：中。表现是早期崩溃，不影响 Flyme。

## 9. Meizu ABL 结论全是魅族 20 的

`fastboot boot` 不可用、忽略 ramdisk、83.5 MiB gunzip 上限、不追加 DTB、7 次重试、`ENABLE_SECUREBOOT=0`——全部来自魅族 20 的移植记录。
21 Note 的 ABL 版本不同。**本机已实测**：`fastboot boot` 被裁（E3）；接受 v4 头 + gzip 内核 + 5 字节 ramdisk 的镜像并启动（E4）；
刷写 / 切槽复位槽位元数据、计数递减（E4）。**仍待验证**：gunzip 上限（目前镜像只有 1.2 MB）、计数归零回 fastboot。

**后果**：若 21 Note 的 ABL 支持更多（比如支持 `fastboot boot`），流程可以简化；若更严（比如校验 ramdisk 非空、或 gunzip 窗口更小），流程要改。

**规避**：每换一种镜像形状先只读核对分区大小；失败表现都是「回 fastboot」或停在日志上，由人长按电源结束。

**剩余风险**：低到中。已测部分与魅族 20 一致。

## 10. 电量与供电

leluo123：电量不到 25% 刷机会黑屏（要 3.70V 才拉得起来）。本项目要求 ≥ 50%。MX 电源域不能钉高档位，performance governor 锁频会随机重启。

## 11. 看门狗

`disable_gunyah_watchdog = true` 必须设；内核参数带 `autoreset=<秒>`，到时自己回 fastboot。固件本身没有自动复位——固件卡住要长按电源。

## 12. macOS 本身能不能起来

这是移植项目，不是安装教程。到内核入口之后还有：显示（DPU 扫描输出 / GOP）、输入、GPU（Adreno 740 + NativeMetal）、UFS 存储驱动、
Wi-Fi（WCN7850）、电源音频。每一步都可能在真机上卡住。**同芯片的小米平板 6S Pro（sheng）已跑通 macOS 27.3**，
所以芯片级驱动是现成的，剩下的是板级差异（面板、触摸、PMIC 配置、内存表）。

## 13. 法律与服务条款

- macOS 的许可协议只允许在 Apple 硬件上运行。本项目不提供、不分发任何 Apple 系统文件；IPSW 在构建时由你自己的 Apple ID 下载。
- 用 Apple ID 登录非 Apple 硬件违反服务条款；Apple 可以封禁账户或撤销设备的 Apple 服务访问。**用一个专门的账户，不要用主账户。**
- 项目以 BSD-2-Clause-Patent 发布，只含本项目自己的代码和配置；引用的 GPL 板级源码（leluo123 主线 DTS）只借鉴数值，DTB 在构建时拉取、不入库。

## 14. 开机密钥 / 设备身份

macOS 的「设备身份」由平台种子（从 chipid 推算）和 ADT 里的 chip-id 决定。本项目不公开 chipid 和种子（CI secret / 本地环境变量）。
种子错了不会变砖，只是 macOS 认为这不是「同一台 Mac」，可能触发重新设置。

## 风险总表

| # | 风险 | 最坏后果 | 危及 Flyme？ | 等级 |
|---|---|---|---|---|
| 1 | 持久存储没有落点 | macOS 只能非持久运行 | 否（不动分区前） | 中 |
| 2 | 解锁（第三方途径，**2026-12-30 已完成**） | 数据清空 / 硬砖 / 封机 | **是** | 已承担 |
| 3 | 误写红线分区 | 变砖 / 丢 IMEI | **是** | 极低（流程规避） |
| 4 | 槽 b 不可靠 | 黑屏重启循环 | 否 | 低（E4 实测可用） |
| 5 | ESP 被破坏 | 载荷丢失 | 否 | 中（可恢复） |
| 6 | 面板坏状态 | 黑屏 | 否（除非动 recovery） | 低（E4：GOP 出画面正常） |
| 7 | 触摸不可用；UEFI 按键输入未接通 | 没有触摸 / 菜单不能选 | 否 | 高（体验） |
| 8 | 内存图未核实 | 早期崩溃 | 否 | 中 |
| 9 | ABL 结论来自魅族 20 | 流程要改 | 否 | 中 |
| 10 | 电量 | 黑屏 | 否 | 低（要求 ≥ 50%） |
| 11 | 看门狗 | 卡住 | 否 | 低 |
| 12 | macOS 起不来 | 移植失败 | 否 | 未知 |
| 13 | 固件死循环（无温度管理） | 发热、耗电 | 否 | 低（每次 ≤ 3 分钟，人在旁边） |
| 13 | 法律 / 服务条款 | 账户被封 | 否 | 由你判断 |
| 14 | 设备身份 | 重新设置 | 否 | 低 |
