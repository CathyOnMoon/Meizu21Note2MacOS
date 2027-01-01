# 常见问题（FAQ）

## 支持哪些机型？

只有**魅族 21 Note（m2468，型号 M468Q，SM8550 / 骁龙 8 Gen 2，512 GB，Flyme 12.7.0.0A / 1764665171）**。这是本仓库唯一验证过的设备；
256 GB 版本未验证（GPT 布局、F2FS 几何可能不同）。

## 装了会抹掉我手机的数据吗？

- 阶段 1/2（写 `boot_b`、`rawdump`）：**不会动 Flyme 数据**，只换掉测试槽的启动分区和崩溃转储区。唯一常设允许写的两个分区就是它们。
- 阶段 3（分区）：会改写 LUN 0 的主备 GPT 并把 `userdata` 的 F2FS 缩小（本机 464.146 → 208.145 GiB），**不可逆**；`userdata` 里的
  数据保留，但**必须机主逐条确认**。本机没有已验证的 9008/EDL 救砖手段，最坏情况是 `/data` 或 Flyme 起不来——原厂完整包是同版本 OTA，
  刷回可恢复手机但会清数据。动手前请备份。
- 解锁 bootloader（魅族 21 Note 无官方解锁，第三方途径）本身会**清空全部数据**。
- 验证阶段（E17）：分区完成后 Flyme 在缩小后的 `/data` 上正常启动，`/sdcard` 内容完好。但这是 2027-01-01 这台机器的实测，
  不构成对任何手机/任何时点的保证。

## 为什么不提供 macOS 系统镜像下载？

Apple 的 macOS 系统文件不能随仓库分发（Apple 许可 + 上游 UniXNU 的约束）。IPSW 在构建时由 UniXNU 从 Apple 服务器下载（三组件约 13.3 GB），
内核与根镜像由本仓库 + 你的平台种子在 CI 或本机生成。仓库里没有任何 Apple 文件、手机固件、chipid、序列号或平台种子。

## 平台种子（UNIXNU_UNIQUE_CHIP_ID）怎么来？

你手机的 chipid 经 SHA-256 取前 8 位十六进制（本机的约定），放 GitHub 仓库 Secret `UNIXNU_UNIQUE_CHIP_ID` 或本机环境变量。
**它不进仓库、不进日志、不给别人**。镜像只对应你这台手机的种子。

## 一定要改 GPT 分区吗？不分区行不行？

不行。macOS 根卷（OS 14.5 GiB + SystemOS 2.9 GiB + App 55 MiB + 3 张块表）和持久 Data 需要一整块裸分区。本机唯一放得下的空闲空间在
`userdata` 尾部，所以用上游 UniXNU 的 dual_sys 流程从尾部切一块 `unixnu` 出来（本机 256 GiB）。先只读 plan 看过布局、确认过再执行 apply。

## 为什么分区时 `apply` 会在 F2FS 缩容处失败（EAGAIN）？

本机遇到过的根因：一个 **pinned 文件**（`/data/vendor/SPay_…`，2 GiB，inode 6457，`i_inline=0x61` 含 `F2FS_PIN_FILE`）落在被切掉的尾部；
TWRP 的 android13-5.15 f2fs 在 GC 阶段遇到 pinned 文件会直接停止该段 GC。处理是清掉它的 PIN 位（`0x61 → 0x21`，只清 0x40）后重试。
完整经过与安全评估见 `docs/evidence/e17-split-2027-01-01.txt` 与 `docs/PITFALLS.md` 76/79。**不要格式化，不要改表绕过。**

## TWRP 进不去 `/data` / 一开机就卡在 `Unable to decrypt metadata encryption`？

QSEE/RPMB 启动竞态，新 TWRP 会话偶尔出现：`setprop ctl.restart vendor.qseecomd` → `setprop ctl.restart recovery`，约 10 秒后
TWRP 会自己解密并挂上 `/data`（PITFALLS 75）。`/data` 已挂载后可以继续；不要 wipe。

## 能登录 Apple 账户 / 用 App Store 吗？

这是项目的目标（阶段 5：持久化根卷 + Apple 账户 / App Store）。当前状态：阶段 3 分区已完成，阶段 D（刷根镜像首次启动）是下一步；
硬件子域（显示、触控、GPU、Wi-Fi、音频、电源）还在路线图上。**截至 2027-01-01 尚未首次启动到 macOS 桌面**。

## 怎么升级 macOS 或换内核载荷？

内核/载荷改动只重刷 `rawdump`（`boot_b` 保留固件；先回槽 a 或按 `FLASHING.md` §3 的预检确认）；根镜像只在 `unixnu` 上更新（绝不刷 `userdata`）。
每次写都按 `AGENTS.md` 规则单独确认。

## 怎么恢复回原厂 / 回 Flyme？

- 正常情况下测试结束就 `fastboot --set-active=a` + `reboot`，Flyme 在槽 a 原样可用（`boot_a` 从未被写过）。
- 若在 TWRP 会话里：刷回原厂 `recovery_a`（`ea6bba56…`）并清零 `misc`（全零 8 KiB），然后重启。
- `recovery_b` 永远不碰。原厂完整包可解出 `boot.img` / `recovery.img` / `dtbo` 等（见 E7），但不含 9008 线刷能力。

## 为什么 `fastboot boot` 不能用？

魅族 ABL 裁掉了 CmdBoot（本机 E3 实测返回 `unknown command`）。测试镜像只能刷进分区；所以才有「固件进 `boot_b`、载荷进 `rawdump`」的两段式设计。

## 为什么 UEFI 菜单不能选条目？

`ButtonsDxe` 的 DEPEX 依赖被去掉的 `PmicDxeLa` 的 PMIC 协议（魅族 21 Note 的 ABL 不配置 SPMI 总线），所以没有按键输入；
菜单只能靠倒计时进默认项。详见 PITFALLS 31/37。

## 触摸能用吗？

主线 Linux 移植在真机上的结论是触摸硬件级不通（QUP FIFO 硬件禁用、GPI DMA 后 MISO 被外部拉低）。macOS 下大概率要靠按键 / USB，
触摸在路线图上是独立子域（porting.toml 的 input 领域）。

## 文档里 E1–E17 是什么？

按时间顺序的真机阶段记录（见 `docs/STATE.md` 和 `docs/evidence/`）：E1 只读采集、E4 固件启动、E5 内核启动、E13/E14 TWRP GPT 与分区备份、
E15 F2FS 只读探测、E16 首次分区失败、E17 分区完成并验证。编号只在仓库内部使用。
