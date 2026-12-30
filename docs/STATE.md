# 状态 — Meizu21Note2MacOS

> 每次构建、每次真机启动后更新本页。状态只升到证据支持的那一级（`AGENTS.md` 规则 5）。

**当前：阶段 E4 —— 固件在真机上已经跑完整张驱动启动顺序表（UFS、分区、FAT、USB、按键、显示、BDS 的驱动都执行了），
停在 leluo123 的一个调试探针上。去掉它的第三份镜像（`uefi-m2468` `b20169d`）正在云端编译，等启动 3。**
**引导程序已由机主解锁**（2026-12-30，第三方途径），`fastboot getvar unlocked` = `yes`。Flyme 在槽 a，每次测试后都回槽 a。

仓库：<https://github.com/CathyOnMoon/Meizu21Note2MacOS>（本仓库，topic `unixnu`）、
<https://github.com/CathyOnMoon/uefi-m2468>（固件，`UniXNU/uefi-sheng` 的 fork，默认分支 `m2468`）。

## 三次启动一路解决的问题

| 启动 | 镜像 / 固件 | 走到哪 | 停在哪 | 处理 |
|---|---|---|---|---|
| 1（20:02） | run 52681280841 / `0ae400d` | SEC、DXE 核心、屏幕出字 | `PmicDxeLa` → `SPMIDxe` 同步异常（`0xC46BD840`），死循环 | 去掉 `PmicDxeLa`（`7d93e91`） |
| 2（20:50） | run 52751123951 / `7d93e91` | 启动顺序表 83 项全部跑完 | 调试探针 `SpmiResetDxe` 读 SPMI 通道寄存器 `0xC500008` → **external abort**，死循环 | 去掉 `SpmiResetDxe`（`b20169d`） |
| 3 | 待编（`b20169d`） | 预期：其余驱动 → BDS → UniXNU 菜单 / 报找不到配置 | — | — |

- **根因已实锤**：21 Note 的 ABL 交接时没有配置 SPMI 总线。leluo123 `04_突破报告` 记录的是同一现象；启动 2 的探针
  更直接——SPMI 核心寄存器能读，通道区域一读就中止（ESR 0x96000010）。魅族 20 同一组驱动开着 `PmicDxeLa` 能启动，差别在 ABL。
  在固件自己把 arbiter 配好之前，任何碰 SPMI 通道区的驱动都不能进固件。
- **代价**：UEFI 里暂时没有 `PmicGpioProtocol`。启动 2 证明 `ButtonsDxe` 不依赖它也不崩（leluo123 那条备注已过时）。
- **对手机无害**：固件只跑在 RAM 里、不写闪存（FD 没有可写变量区）；它没有温度管理，所以每次测试控制在 3 分钟内、
  人守着，到时由你长按电源结束。两次测试都在 3 分钟内结束，没有发热。

## 已完成

| 项 | 状态 | 证据 |
|---|---|---|
| 设备仓库（UniXNU schema 2） | 文件齐全 | `unixnu defconfig` / `status` / `tree` 通过；`porting-record.py check` 本地与 CI 各通过 |
| 板级配置 `board.toml` | 已填完，`example = false` | 7 个组件、126 条有序补丁；arm64e / SM8550 / macOS 27.3（26C5035r）；载荷卷按实测 256 MiB |
| 固件板级包 `uefi-m2468` | `b20169d` | `Platforms/Meizu/m2468Pkg/`、`Resources/Configs/m2468.toml`；与魅族 20 的 m2381Pkg 逐行对比；`Binaries` 钉 `036ba9f7`；`7d93e91` 去掉 `PmicDxeLa`，`b20169d` 去掉 `SpmiResetDxe` |
| CI 固件档 | ✅ 两轮通过 | 启动 1 的镜像 [run 52681280841](https://github.com/CathyOnMoon/Meizu21Note2MacOS/actions/runs/52681280841)；启动 2 的镜像 [run 52751123951](https://github.com/CathyOnMoon/Meizu21Note2MacOS/actions/runs/52751123951)（3 分 32 秒；第一次派发 52748544682 排队 15 分钟没拿到 macOS runner，被 GitHub 放弃） |
| 启动 2 的镜像 | `boot.img` 1,232,896 字节 | sha256 `37a20b65…`；FD sha256 `ace53acc…`；109 个模块（少了 `PmicDxe`），启动顺序表其余不变（`scripts/check-images.py`）。本地副本 `~/Projects/m2468/images/firmware-run4/` |
| **E1 / E1b 只读采集** | ✅ 2026-12-30 | `docs/HARDWARE.md`「存储分区」「引导程序状态」；脱敏副本 `docs/evidence/e1-…`、`e1b-…` |
| **E3 `fastboot boot`** | ✅ 2026-12-30 | 下载 OKAY，`Booting` → `unknown command`：本机 ABL 裁掉了 CmdBoot |
| **E2 备份** | ✅ 内部存储 | 40 GB / 约 5.8 万文件拉到 `~/Projects/m2468/backup/sdcard-2026-12-30/`（`Android/data` 8 个包因不可读缓存文件部分缺）；Flyme 自带备份与应用数据由机主自己做 |
| **E4 启动 1** | ✅ 到 DXE 核心 | 固件被 ABL 启动、屏幕出调试文字；崩在 `PmicDxeLa`；`docs/evidence/e4-boot1-…` |
| **E4 启动 2** | 🔶 驱动启动顺序表跑完 | 无异常跑完 83 项；停在调试探针的外部中止；`docs/evidence/e4-boot2-…` |
| 回槽 a | ✅ 两次 | 每次都 `--set-active=a` + `reboot`，经机主确认；Flyme 都正常启动（adb `sys.boot_completed=1`、槽 `_a`） |
| 文档 | README / AGENTS / HARDWARE / PITFALLS / FLASHING / RISK / 本页 | — |

## 真机实测的 ABL 行为（21 Note，本机）

- `fastboot boot` → `unknown command`（E3）。
- 刷某个槽的 `boot_<槽>` → 该槽元数据复位：`unbootable:no`、`successful:no`、`retry-count:7`。槽 b 原先的
  `unbootable:yes` 就是刷 `boot_b` 时清掉的（E4）。
- `--set-active=<槽>` → 目标槽元数据同样复位，ABL 会启动它（E4：槽 b 被启动了两次，boot.img 的 v4 头、
  gzip 内核字段、5 字节 ramdisk 都被接受）。
- 重试计数：一次失败启动 + 一次组合键进 fastboot = 7 → 5（两次启动都是这样）；再刷一次复位回 7。
- 回到槽 a 后，槽 a 也变成 `successful:no`、`retry-count:7`——Flyme 完整启动一次后系统会重新标记（启动 2 之前
  `getvar` 已读到 `successful:a: yes`）。**所以回槽 a 之后要让手机正常开一次机，不要马上断电。**
- 组合键（音量下 + 电源）进 fastboot 在固件死循环后可用（E4 实测三次）。

## 读屏幕日志

屏幕日志是一个**环**：Silicium 的 `FrameBufferSerialPortLib` 写满一屏后回到顶部覆盖最旧的行，新旧行之间留一个空行。
读照片：先从空行下面读到底边（旧），再从顶边读到空行（新）。一屏约 115 行 × 70 列。拍照要分上下两张、稍微重叠。
启动 2 的照片只拍了下面约 60%，RscDxe 到异常之间的那一小段没有拍到。

## 未验证 / 未知（按重要程度）

1. **启动 3**：其余驱动（DarwinBoot、UniXNU、DtPlatform、RamManager 等）能否过；BDS 能否起来；UEFI 能否通过 UFS 读到 rawdump；
   UniXNU 菜单或「找不到配置」能否显示。菜单一旦出现，固件领域就可以升为 device-verified。
2. **按键输入**：`ButtonsDxe` 没崩，但按键是否真的有效（没有 `PmicGpioProtocol`）未测。
3. **ABL 的另两条仍是魅族 20 结论**：83.5 MiB gunzip 上限、retry-count 归零自动回 fastboot（本机只测到 7 → 5）。
4. **UEFI 内存图**：沿用魅族 20；21 Note 运行时设备树里没有 ADSP MHI / Global Sync / TZ Stat 三块 no-map 区，待核对。
5. **面板**：沿用 bootloader 点亮的帧缓冲——调试文字已证明能显示；UEFI 控制台（GOP）能否显示等启动 3。
6. **触摸**：主线 Linux 移植里不通（硬件级）。macOS 下大概率靠按键 / USB。
7. **持久存储**：macOS 根卷放哪里未解（`RISK.md` 第 1 条）。
8. **内核**：XNU 源码本机没拉下来，内核档只干跑过。

## 下一步

| 步骤 | 谁做 | 内容 |
|---|---|---|
| 启动 3 的镜像 | 代理 | `b20169d` 的固件档 CI 编完后下载、`check-images.py` 核对（`SpmiResetDxe`、`PmicDxe` 都不在）、记入 `porting.toml` |
| 启动 3 | 你 + 代理 | 手机进 fastboot → 逐条确认：刷 `boot_b` → 切槽 b → 重启 → **3 分钟内**分上下两张拍全屏幕 → 长按电源 → 音量下 + 电源进 fastboot → 回槽 a |
| 若再崩 | 代理 | 按环形读日志，找出模块名，把它去掉或修掉，重编 |
| 菜单出现后 | 代理 | 固件领域升 device-verified；开始内核档 CI（先设置仓库 secret `UNIXNU_UNIQUE_CHIP_ID`）和 rawdump 载荷 |

## 证据目录约定

每次启动一个 `evidence/<日期-序号>/`（本机，不入仓库）：照片、固件日志、镜像提交号与 sha256、内核参数、结果。
脱敏后的摘要提交到 `docs/evidence/`，并写进 `porting.toml` 对应领域。

## 变更记录

- **2026-12-30** 建仓库。两段式镜像方案定稿（`boot_b` 固件 + `rawdump` 载荷）；`ENABLE_SECUREBOOT=0`；占位 ramdisk；DTB 只编进固件。
- **2026-12-30** 发布两个仓库；CI 第 1 轮修 `defconfig` 文件名，第 2 轮把 `uefi-m2468` 的 `Binaries` 钉到 `036ba9f7`。
- **2026-12-30** CI 第 3 轮通过：第一份 `boot.img`。`porting.toml` 的 firmware / packaging 升为 host-verified。
- **2026-12-30** E1 + E3：引导程序锁定、槽 b 不可启动标记、`rawdump` 256 MiB、`fastboot boot` 被裁。载荷卷改 256 MiB。
- **2026-12-30** 机主经第三方途径解锁；E1b 复核 `unlocked:yes`、分区表不变。E2 内部存储备份完成。
- **2026-12-30** E4 启动 1（20:02）：固件跑到 DXE 核心、屏幕出字，崩在 `PmicDxeLa` → `SPMIDxe`。20:11 回 fastboot，
  20:12 回槽 a，Flyme 正常。`uefi-m2468` `7d93e91` 去掉 `PmicDxeLa`，`configs/companion-pins.toml` 跟着更新。
- **2026-12-30** 20:43 启动 2 的镜像编出（run 52751123951，第一次派发因 GitHub runner 容量被放弃）；`scripts/check-images.py` 核对
  `PmicDxe` 已不在固件和启动顺序表里。
- **2026-12-30** E4 启动 2（20:50）：整张驱动启动顺序表无异常跑完；停在调试探针 `SpmiResetDxe` 的 external abort。20:53 回 fastboot，
  20:57 回槽 a，Flyme 正常。弄清屏幕日志是环形的。`uefi-m2468` `b20169d` 删掉 `SpmiResetDxe`。
