# 状态 — Meizu21Note2MacOS

> 每次构建、每次真机启动后更新本页。状态只升到证据支持的那一级（`AGENTS.md` 规则 5）。

**当前：阶段 E —— 第一份固件镜像已编出；真机 E1/E3 完成；卡在引导程序锁定上。**
**机主 2026-12-30 决定暂不解锁**，项目停在这里，直到解锁方案定下来。

仓库：<https://github.com/CathyOnMoon/Meizu21Note2MacOS>（本仓库，topic `unixnu`）、
<https://github.com/CathyOnMoon/uefi-m2468>（固件，`UniXNU/uefi-sheng` 的 fork，默认分支 `m2468`）。

## 卡点：引导程序是锁的

E1 实测（`fastboot getvar all`、`fastboot oem device-info`、`adb shell getprop`）：

```
lock_state:locked   unlocked:no   secure:yes   Device unlocked: false
Device critical unlocked: false   Verity mode: true
ro.boot.flash.locked=1   verifiedbootstate green   vbmeta.device_state locked
```

锁定状态下 `fastboot flash` 一律被拒，E4 做不了。**魅族 21 Note 没有官方解锁**，只有第三方途径
（`PITFALLS.md` 第 28 条、`RISK.md` 第 2 条）：9008 改 `frp` 后 `fastboot flashing unlock`，或付费代解。
两条都会清空数据，都有封机 / 硬砖 / 失保的风险。解锁与否由机主决定。

## 已完成

| 项 | 状态 | 证据 |
|---|---|---|
| 设备仓库（UniXNU schema 2） | 文件齐全 | `unixnu defconfig` / `status` / `tree` 通过；`porting-record.py check` 本地与 CI 各通过 |
| 板级配置 `board.toml` | 已填完，`example = false` | 7 个组件、126 条有序补丁；arm64e / SM8550 / macOS 27.3（26C5035r）；载荷卷按实测改为 256 MiB |
| 固件板级包 `uefi-m2468` | `0ae400d` | `Platforms/Meizu/m2468Pkg/`、`Resources/Configs/m2468.toml`；与魅族 20 的 m2381Pkg 逐行对比；`Binaries` 钉 `036ba9f7` |
| CI 固件档 | ✅ 第 3 轮通过 | [run 52681280841](https://github.com/CathyOnMoon/Meizu21Note2MacOS/actions/runs/52681280841)，3 分 14 秒 |
| 第一份启动镜像 | `boot.img` 1,286,144 字节 | boot v4，gzip(BootShim 336 B + FD 3,145,728 B)，ramdisk 5 字节 `dummy`，无 DTB；sha256 `9f969f49…`。FD 的 FVMAIN 解压后确认有 UFS/Partition/FAT、UniXNU 三个模块、DarwinBoot、高通驱动和本机 DTB。本地副本 `~/Projects/m2468/images/firmware-run3/` |
| **E1 只读采集** | ✅ 2026-12-30 | `docs/HARDWARE.md`「存储分区」「引导程序状态」；脱敏副本 `docs/evidence/` |
| **E3 `fastboot boot`** | ✅ 2026-12-30 | 下载 OKAY，`Booting` → `unknown command`：本机 ABL 裁掉了 CmdBoot（与魅族 20 一致，不再只是继承的假设） |
| E2 备份 | 🔄 进行中 | adb 拉取内部存储到 `~/Projects/m2468/backup/sdcard-2026-12-30/`（只读手机）；Flyme 自带备份与应用数据仍需机主自己做 |
| 文档 | README / AGENTS / HARDWARE / PITFALLS / FLASHING / RISK / 本页 | — |

## E1 实测要点

- `boot_a` / `boot_b` 各 **96 MiB**；`rawdump` **256 MiB**（leluo123 只用了前 128 MB）；`recovery_a/b` 各 100 MiB。
- `current-slot: a`，槽 a 正常；**槽 b `unbootable: yes`**（同时 `successful: yes`，retry-count 6）。
- 电量电压 4352 mV；存储 UFS，`userdata` 499 GB f2fs 加密；Flyme 12.7.0.0A，Android 16。
- 原始输出（含序列号、chipid）只在本机 `~/Projects/m2468/evidence/device/`，不入仓库。

## 未验证 / 未知（按重要程度）

1. **解锁路径**：没有官方途径。ODM 类（9008 可读分区、改 `frp`）还是 OEM 类（只能付费）——本机属于哪类未确认。
2. **固件能否点亮**：编译已过（host-verified），SEC、内存图、帧缓冲、UFS 读 rawdump 一步都没在真机上跑过。
3. **槽 b 的不可启动标记**：`--set-active=b` 会不会清掉它、ABL 会不会启动槽 b——解锁后第一个要试的事；没清掉就 `--set-active=a` 回去。
4. **ABL 其余结论来自魅族 20**：忽略 ramdisk、83.5 MiB gunzip 上限、不追加 DTB、7 次重试自动回 fastboot——21 Note 上只有「裁掉 CmdBoot」一条已实测。
5. **UEFI 内存图**：沿用魅族 20；21 Note 运行时设备树里没有 ADSP MHI / Global Sync / TZ Stat 三块 no-map 区，待核对。
6. **面板**：沿用 bootloader 点亮的帧缓冲（1264×2780 @ 0xb8000000），不碰面板初始化；能否显示待实测。
7. **触摸**：主线 Linux 移植里不通（硬件级）。macOS 下大概率靠按键 / USB。
8. **持久存储**：macOS 根卷放哪里未解（`RISK.md` 第 1 条）。
9. **内核**：XNU 源码本机没拉下来，内核档只干跑过。

## 下一步

| 步骤 | 谁做 | 内容 |
|---|---|---|
| E2 备份 | 代理 + 你 | adb 拉取进行中；Flyme 自带备份、微信 / QQ 聊天记录、应用数据要你自己导出。 |
| 解锁决策 | **你** | 三选一：(a) 自己 9008 改 `frp`（需 Windows + QPST + 本机引导文件）；(b) 付费代解；(c) 继续等。定了之后再往下。 |
| 解锁后验证 | 代理 | `fastboot getvar unlocked` 必须是 `yes`；重做一遍 E1 记录槽位状态变化。 |
| E4 刷 `boot_b` | 你 + 代理 | 每条命令单独确认；先看 `--set-active=b` 是否清掉不可启动标记；拍照存证；回槽 a。见 `FLASHING.md`。 |
| 内核档 CI | 代理 | 固件在真机上出菜单之后。先设置仓库 secret `UNIXNU_UNIQUE_CHIP_ID`。 |

## 证据目录约定

每次启动一个 `evidence/<日期-序号>/`（本机，不入仓库）：照片、固件日志、镜像提交号与 sha256、内核参数、结果。
脱敏后的摘要提交到 `docs/evidence/`，并写进 `porting.toml` 对应领域。

## 变更记录

- **2026-12-30** 建仓库。两段式镜像方案定稿（`boot_b` 固件 + `rawdump` 载荷）；`ENABLE_SECUREBOOT=0`；占位 ramdisk；DTB 只编进固件。
- **2026-12-30** 发布两个仓库；CI 第 1 轮修 `defconfig` 文件名，第 2 轮把 `uefi-m2468` 的 `Binaries` 钉到 `036ba9f7`。
- **2026-12-30** CI 第 3 轮通过：第一份 `boot.img`。`porting.toml` 的 firmware / packaging 升为 host-verified。
- **2026-12-30** E1 + E3：引导程序锁定、槽 b 不可启动标记、`rawdump` 256 MiB、`fastboot boot` 被裁。载荷卷改 256 MiB。机主决定暂不解锁。
