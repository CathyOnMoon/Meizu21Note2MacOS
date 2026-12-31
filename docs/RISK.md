# 风险 — 魅族 21 Note（m2468）macOS 移植

按「最坏后果」排序。每条写清：什么会坏、怎么触发、本项目怎么规避、剩余风险多大。

## 1. 持久存储：macOS 根卷放哪里（机主已选路线 A：从 userdata 划分区；动手前先做可行性验证）

**问题**：内核启动 5（2026-12-31）证实内核停在等根设备。UniXNU 的根卷是一个整体：IPSW 的 `OS` 系统镜像（压缩 10.62 GiB，解压约
15 GiB）和 `Cryptex1,SystemOS`（2.31 GiB）原样写在一个裸分区的固定偏移上（`SHNGROOT` 清单），内核经原生 UFS 适配器读取、按机主签名的
根策略校验，之后才挂 Data 种子（构建脚本里 `XNU_OWNER_DATA_MOUNT` 依赖 `XNU_OWNER_BOOT_MANIFEST`，再依赖已认证的根卷元数据）——所以
没有根卷窗口就没有 Data，不能只接一半。手机上没有能放下约 18 GiB 的空闲分区：`userdata` 464 GiB（499 GB，f2fs，加密，Flyme 全部数据）、
`super` 8 GiB、`logdump` 512 MiB、`rawdump` 256 MiB。f2fs 不能原地缩小。

**机主决定（2026-12-31）**：路线 A——从 `userdata` 末尾划出约 20 GiB（含 Data 持久存储则约 56 GiB）给 macOS，`userdata` 重新格式化变小，
Flyme 数据靠备份恢复；**明确接受改 GPT 的变砖风险**。没选的路线：USB-C 外接盘做根卷（不动分区，但要移植 USB 主机驱动并把根卷读取器
从 UFS 泛化到通用块设备，数周工作量；用 macOS 时要插着盘）、先继续调研。

**可行性调研（2026-12-31，只查资料，未碰手机）**：
- 21 Note 有非官方 TWRP（[ROM乐园](http://www.romleyuan.com/lec/read?id=1433)，`fastboot flash recovery twrp.img`；宣称可备份/恢复分区、
  刷机、救砖；[下载页](http://www.romleyuan.com/lec/read?id=97)）。它能提供改 GPT、重格式化 data 所需的 root 环境。代价：TWRP 刷进
  `recovery` 分区（本仓库原红线；可用官方卡刷包里的 recovery.img 刷回）。
- 魅族 21 系列的 EDL 救砖存在但有两道门槛：需要 9008 工程线（可自制，见 [B站 BV1BVW6efE7y](https://www.bilibili.com/video/BV1BVW6efE7y)），
  且线刷包不能跨机型（[魅族 21 的 9008 包](https://m.romjd.com/rom/detail/156077) 不能给 21 Note 用；21 Note 专用包待找）。
- 先例：魅族 21 的 iOS 移植（UniXNU-meizu21-yish1）不动分区表，把系统卷写进 `userdata` 开头（`fastboot erase userdata` + 刷镜像）——
  说明本机 ABL 的 fastboot 能直接写 userdata，但它清空安卓数据，不满足「保留 Flyme」。
- **核实结果（2026-12-31 15:33–15:50，只读；`docs/evidence/e6-stage3-layout-2026-12-31.txt`）**：
  - 分区分在 6 个 UFS LUN 上，各自一张 GPT：`userdata` 是 **LUN0（`sda`）的最后一项**（第 23 项）；xbl 在 LUN1/2，boot / recovery / abl / tz
    等整条启动链在 LUN4（`sde`）。**只改 LUN0 的 GPT 碰不到启动链**：最坏情况是 Flyme 找不到 /data 或 super，fastboot 仍在，备份 GPT 可写回。
  - Flyme 的 /data：f2fs + 元数据加密（`metadata_encryption`，挂在 dm-57 上），内核 **Linux 5.15.119**。UniXNU 官方的双系统分区工具
    （`scripts/dual_sys/partition.py`）靠在线缩小 f2fs（`F2FS_IOC_RESIZE_FS`，主线 6.6 才有），本机内核没有 → 无损缩小走不通，
    路线 A = 改 GPT + Flyme 恢复出厂（/data 重格式化），数据从备份恢复。
  - TWRP（ROM乐园包，机主下载）离线拆包：m2468 专用（2025-08-10 构建）、带 sgdisk / busybox、adb 直接 root，fstab 记录了本机的加密方案；
    但 recovery 镜像**不含内核**，要用当前槽 `boot` 分区里的内核——在槽 b（`boot_b` 是本移植的 UEFI）跑不起来。不碰槽 a 的做法：
    `boot_b` 临时放回 Flyme 原厂 boot.img、TWRP 刷进 `recovery_b`、在槽 b 进 recovery；两样原厂镜像都要从 **Flyme 官方完整包**提取。
  - Flyme 官方完整包已拆开（16:21；`docs/evidence/e7-flyme-package-2026-12-31.txt`）：与机上是同一版本；原厂 boot.img（96 MiB）、
    recovery.img（100 MiB）等 7 个启动链镜像提取并核对，**原厂 recovery 同样不含内核**，上面的做法成立。boot / recovery 是链式 vbmeta
    分区：原厂 boot.img 放到 boot_b 校验照常通过；TWRP 的 vbmeta 没签名，校验会报错，但解锁的引导程序照常启动（前五轮刷进 boot_b 的
    UEFI 也是这样启动的）。这个包同时是 fastboot 还在时的恢复来源：boot / recovery / init_boot / vendor_boot / dtbo / vbmeta 和整套
    固件分区都能从里面逐个刷回。
  - UniXNU 的 UFS 驱动写死在 LUN0 找名为 `userdata` 的分区：新分区要配一个板级补丁改名字。
  - 机主 2026-12-31：9008 工程线和 21 Note 专用包都没有，决定暂不准备（只是救砖用）；改 GPT 那一轮再提醒一次。
- 还没核实的：ABL fastboot 能否刷写新分区名（改表后用 `getvar partition-size:<新名>` 试，不行就从 TWRP 用 dd 写根卷）；
  LUN0 的逻辑块大小和 LBA 顺序（要读原始 GPT）。

**后果**：走通则 macOS 与 Flyme 共存、各自持久；走不通则退回 USB-C 路线或非持久运行。

**规避**（路线 A 的执行纪律）：每一步单独一轮确认并写明变砖风险；改表前把主/备两份 GPT 原样备份到 Mac 和 `rawdump`；在 TWRP 里先做
只读演练（ parted / sgdisk 的 `--print` 与模拟）；改表后先确认 Flyme 能正常启动、恢复数据，再写 macOS 根卷；写 GPT 前确认 9008 救砖条件
（工程线 + 21 Note 专用包）是否已具备，不具备则把这一步的风险等级如实告知机主后再决定是否继续（机主 2026-12-31 已知情并选择暂不准备，改表那轮再确认）。
  底线不变：不变砖、不损硬件。

**剩余风险**：中高（GPT 写错且无 9008 救砖 = 变砖；不改 `xbl*`/`abl` 等底层，硬件不会损坏）。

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
| 1 | 持久存储：路线 A 要改 GPT、重格式化 userdata（机主 2026-12-31 已选） | 改表写错 = 变砖（无 9008 救砖则不可恢复）；Flyme 数据清空需恢复 | **是**（仅改表那一步） | 中高 |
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
