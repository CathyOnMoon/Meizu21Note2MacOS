# 风险 — 魅族 21 Note（m2468）macOS 移植

按「最坏后果」排序。每条写清：什么会坏、怎么触发、本项目怎么规避、剩余风险多大。

## 1. 持久存储：macOS 根卷放哪里（机主已选路线 A：从 userdata 划分区；动手前先做可行性验证）

**问题**：内核启动 5（2026-12-31）证实内核停在等根设备。UniXNU 的根卷是一个整体：IPSW 的 `OS` 系统镜像（压缩 10.62 GiB，解压约
15 GiB）和 `Cryptex1,SystemOS`（2.31 GiB）原样写在一个裸分区的固定偏移上（`SHNGROOT` 清单），内核经原生 UFS 适配器读取、按机主签名的
根策略校验，之后才挂 Data 种子（构建脚本里 `XNU_OWNER_DATA_MOUNT` 依赖 `XNU_OWNER_BOOT_MANIFEST`，再依赖已认证的根卷元数据）——所以
没有根卷窗口就没有 Data，不能只接一半。手机上没有能放下约 18 GiB 的空闲分区：`userdata` 464 GiB（499 GB，f2fs，加密，Flyme 全部数据）、
`super` 8 GiB、`logdump` 512 MiB、`rawdump` 256 MiB。仅缩短 GPT 里的 `userdata` 不会同步缩小 F2FS，会把文件系统尾部截断。

**机主决定（2026-12-31）**：先研究路线 A——从 `userdata` 末尾划出约 20 GiB（含 Data 持久存储则需更多）给 macOS。机主知悉改表的变砖和数据丢失风险；
**选择路线不等于授权改表、格式化或写 `recovery_b`**。没选的路线：USB-C 外接盘做根卷（不动分区，但要移植 USB 主机驱动并把根卷读取器
从 UFS 泛化到通用块设备，数周工作量；用 macOS 时要插着盘）、先继续调研。

**可行性调研（2026-12-31，只查资料，未碰手机）**：
- 21 Note 有非官方 TWRP（[ROM乐园](http://www.romleyuan.com/lec/read?id=1433)、[下载页](http://www.romleyuan.com/lec/read?id=97)）。来源页面宣称可备份/恢复分区。`recovery_b` 仍是红线；`recovery_a` + `misc` 只在机主逐轮批准的 TWRP 会话里写（2027-01-01 E13/E14/E15 已实测三次，会后均恢复）。
- 魅族 21 系列的 EDL 救砖存在但有两道门槛：需要 9008 工程线（可自制，见 [B站 BV1BVW6efE7y](https://www.bilibili.com/video/BV1BVW6efE7y)），
  且线刷包不能跨机型（[魅族 21 的 9008 包](https://m.romjd.com/rom/detail/156077) 不能给 21 Note 用；21 Note 专用包待找）。
- 先例：魅族 21 的 iOS 移植（UniXNU-meizu21-yish1）把系统卷写进 `userdata` 开头。这不是 21 Note 的实测，并且会清空安卓数据，不满足「保留 Flyme」。
- **核实结果（2026-12-31 15:33–15:50，只读；`docs/evidence/e6-stage3-layout-2026-12-31.txt`）**：
  - `userdata` 是 `sda23`，分区号最大，LBA 顺序待查。xbl 在其他盘，`boot` / `recovery` / `abl` / `tz` 在 `sde`，但 `sda` 也有 `misc`、`super`、`vbmeta_system_a/b` 和 `metadata`。盘符不是 LUN 身份；坏表可能影响引导或访问分区，不能保证 fastboot 还在或能恢复。
  - `/data` 是元数据加密下的 F2FS（dm-57）。**更正：**[Linux 5.15.119 已支持在线缩容](https://github.com/gregkh/linux/blob/v5.15.119/fs/f2fs/gc.c#L1995-L2094)，UniXNU 指南引用 6.6 是讲取整，不是版本门槛。原厂内核有相关字串。**E15 已核实（2027-01-01）**：TWRP 3.7.1 自己解密并挂载 `/data`（`dm-10` 只覆盖 `sda23`，与分区等长 498,373,046,272 字节）；F2FS 4096 块、每段 512 块、每 section 1 段、单设备、非 zoned，`block_count` 121,673,107 = 分区；原厂 fstab 带 `checkpoint=fs,resize`；运行中的 5.15.119 内核有 `f2fs_resize_fs`；上游 `f2fs-shrink probe` 与 `partition.py plan --size-gib 64` 在真机上通过（`FLASHING.md` 第 9 节）。仍未验证的只剩真正的缩容调用本身。不要用实际缩容试探，不可读时不要格式化。
  - 第三方 TWRP 配置为免授权 root ADB，带分区工具。即使采集命令只读，也不能保证它启动时不自动挂载或写日志。必须限定可信主机并核实来源。与原厂 recovery 一样，镜像头 `kernel_size=0`。**2027-01-01 实测**：把 TWRP 写进 `recovery_a`、`misc` 写入 `boot-recovery` 命令后，它用 `boot_a` 的原厂内核从槽 a 启动；它把 `/metadata` 挂为读写存放自己的文件，`/data` 未挂载、未解密。E15：没人在手机上操作时，它自动解密并把 `/data` 挂为读写（先跑 `fsck.f2fs`，无报错）——一次 TWRP 会话不等于「数据分区没动过」，挂载本身是正常的文件系统状态变化。
  - 原厂包 7 份镜像与 OTA 清单相符，启动元数据与槽 a 一致（`docs/evidence/e7-flyme-package-2026-12-31.txt`）。不能据此判断槽 b 的原内容、ABL 对未签名 recovery 的处理或恢复能力。该包不是 9008 线刷包，也不是全盘备份。
  - [E8](evidence/e8-fastboot-readiness-2026-12-31.txt)：引导程序 fastboot 未见 Recovery 菜单，未报告 `max-fetch-size`。原始 `recovery_b` 备份与读回方法未核实。只查到了分区容量和状态，不能依此放行写入。
  - UniXNU 的 UFS 驱动写死在 LUN0 找名为 `userdata` 的分区：新分区要配一个板级补丁改名字。
  - 机主 2026-12-31：9008 工程线和 21 Note 专用包都没有，决定暂不准备（只是救砖用）；改 GPT 那一轮再提醒一次。
- **已核实（2027-01-01 E13/E14，TWRP root 只读导出）**：六个 LUN 均 4096 字节逻辑块；LUN 0 = 124,010,496 块（473.06 GiB），32 个表项用了 23 个；`userdata` 是 LBA 2,337,384–124,010,490（464.146 GiB），按 LBA 顺序是最后一个，结束于最后一个可用 LBA；六盘主备 GPT 全部常规，唯一特殊项是 LUN 1–5 的 `last_parti` 标记。64 GiB 离线预览：`unixnu` LBA 107,233,024–124,010,239。快照和 97 个分区镜像只在本机。
- **E15 已核实（2027-01-01，第三次 TWRP 会话，只读）**：`/data` 的 F2FS 几何与加密映射、上游 dual_sys 工具链的只读部分（`inspect`、`plan`）在真机上通过；64 GiB 方案要移走 16,777,728 块，空闲 119,184,573 块。
- 还没核实的：真正的 `F2FS_IOC_RESIZE_FS` 缩容行为（耗时未知）、目标分区写入后的可访问性、中断后的恢复路径、分区后 Flyme 的启动。内核侧对 `unixnu` 的识别已本地编译并核对（按名查找、无 `userdata` 回退），但**未上机**。

**UEFI 备份的额外限制（E8 源码复核）**：现有固件在加载 FAT 卷上的应用前就可能枚举分区。Mu Basecore `cfb93724` 的 `PartitionDxe/Gpt.c:146–184` 在仅一份表通过校验时尝试修复，`GptLib/Gpt.c:331,360` 会调用 `WriteDisk`。本机没有观察到实际修复。即使采集应用只读，也不能据此重用这套固件做严格只读采集；需先排除自动写回，验证物理 LUN 身份和异常路径。屏幕导出的原始 GPT 同样是私有材料。

**容量不是写入许可**：根镜像现为 `SHNGROOT v2` 17,603,493,888 字节（三窗口 + 三张 `.vroot` 块表）。按 4 MiB 间隔、1 GiB 日志、32 GiB Data、1,052,672 字节头和位图：20 GiB 差 29.4 GiB 放不下；64 GiB 余 14.60 GiB；**机主选的 256 GiB 余 206.6 GiB**。**绝不执行上游构建报告默认写 Android `userdata` 的命令**，镜像只刷 `unixnu`，且用 sparse 版本。

**机主 2027-01-01 已决定执行真正分区（256 GiB，不再备份），并已被告知：本机没有 9008/EDL 救砖手段；F2FS 缩容和 GPT 改写不可逆；最坏情况是 `/data` 损坏、Flyme 起不来，刷原厂完整包可恢复手机但清数据；引导链分区（`boot`/`recovery`/`super`/`abl`/`xbl`/`tz`/`modem`/`metadata`）都不碰，变砖概率低但不是零。** 分区本身仍要在会话里逐条确认（`AGENTS.md` 规则 1）。`gpt-write.sh` 原型不处理 F2FS，**不在手机上运行**；真正分区只用上游 `partition.py apply`（先缩容、卸载、再先备份 GPT 后主 GPT，每步读回）。**E16 尝试（2027-01-01 17:24）：F2FS 缩容在 GC 阶段失败（`resize_fs failed, should run fsck to repair!`，errno=11 EAGAIN）；GPT 与 F2FS 均未改，`/data` 完好，已恢复原厂 recovery 并回 Flyme 槽 a（`docs/evidence/e16-split-2027-01-01.txt`）。** **E17（2027-01-01 17:44–19:27）：查清并被 pinned 文件（`/data/vendor/SPay_…` inode 6457，2 GiB，`i_inline 0x61`）挡住 GC，经机主确认清 PIN 位（`i_inline 0x61→0x21`）后 F2FS 缩容成功（121,673,107→54,563,731 块），主备 GPT 写入并读回校验，`partition.py verify` PASS；`userdata` 208.145 GiB、`unixnu` 256.000 GiB；已恢复原厂 recovery/misc，Flyme 槽 a 正常启动（`docs/evidence/e17-split-2027-01-01.txt`）。**

**改表前的必要条件**：机主逐项授权、明确变砖及数据丢失风险；具备可验证的数据恢复方案和断电恢复演练。主备 GPT 必须在 Mac 留存并有独立副本；原定 `rawdump` 副本同盘且会与 ESP 冲突，不能代替独立备份，写它本身也须另行确认。GPT 不保存文件内容或加密密钥；原始分区级恢复还需匹配的 `userdata` 与 `metadata` 备份。改表后必须先验证 Flyme 和原有数据，才考虑写 macOS 根卷。

**剩余风险**：中高。改表失败后 fastboot 是否可用没有保证——ABL/fastboot 不依赖 LUN 0 的 GPT 条目 23/24 之外的东西，上游流程也不碰引导分区，但这是推断不是实测。按上游的中断表处理（`FLASHING.md` §9 第 4 条），Data 读不出来不要格式化。

## 2. 解锁本身（已发生）

**情况**：本机引导程序原来是锁的（E1 实测），魅族 21 Note 没有官方解锁。机主 2026-12-30 先决定暂不解锁，
当天晚些时候经第三方途径自行解锁（E1b 复核：`unlocked:yes`、`Device critical unlocked: true`，分区表与解锁前一致）。

**已付出的代价**：解锁**清空了手机数据**（解锁前内部存储已用 adb 拉到电脑）；设备验证状态不再一定是 green，
部分银行 / 支付类应用可能拒绝运行；封机、失保的可能仍然存在。

**剩余风险**：已承担。后续流程不再碰解锁相关的任何东西。

## 3. 红线分区（会彻底变砖，理论上不会由本项目触发）

`boot_a`、`vendor_boot*`、`dtbo*`、`init_boot*`、`super`、`metadata`、`userdata`、`modem*`、`xbl*`、`abl`、`tz`、`persist`、
`fsc`/`fsg`、`modemst*`、`recovery_b`。本项目**不写**这些分区（`misc` 和 `recovery_a` 只在机主逐轮批准的 TWRP 会话里写，会后恢复），所有文档和 `AGENTS.md` 都把它们列为禁止项，
`docs/FLASHING.md` 的每条写命令都要单独确认。

**后果**：写错任何一个都可能让 Flyme 起不来或丢 IMEI；`modemst*`/`fsc`/`fsg` 损坏后射频校准丢失，只能返厂。

**剩余风险**：极低，前提是**每条命令都经你本人核对分区名**。脚本里没有任何 `fastboot flash` 调用；刷写永远是手动命令。

## 4. 槽 b 可靠性（E4 已在本机验证）

**问题**：leluo123 记录「slot b 不可靠，刷完必须 `--set-active=a`」；魅族 20 / 魅族 21 的 UniXNU 移植一直把 `boot_b` 当测试槽用，成功。

**后果**：槽 b 可能启动失败、黑屏或重启循环。计数耗尽后自动回 fastboot 是魅族 20 的记录，不能当作本机恢复保证。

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

`disable_gunyah_watchdog = true` 必须设；内核参数 `autoreset=<秒>` 仅对 panic 路径有效，不保证回到 fastboot。固件卡住或内核等待根卷时不会自动结束（启动 7）。只有在未进行写盘的启动测试中才用长按电源结束。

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
种子不一致可能改变 macOS 识别到的设备身份并触发重新设置；不靠更换种子来恢复系统。

## 风险总表

| # | 风险 | 最坏后果 | 危及 Flyme？ | 等级 |
|---|---|---|---|---|
| 1 | 持久存储：路线 A 已完成（E17）：256 GiB `unixnu` 分区已建立并验证（删掉 `/data/vendor/SPay_…` 的 pinned 位后 F2FS 缩容成功，主备 GPT 读回校验），手机已回 Flyme 槽 a；剩阶段 D 刷根镜像 | 错误缩容或改表可能导致数据丢失、无法引导；没有验证过的 9008 恢复路径 | **是** | 中低（已过最险一步） |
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
