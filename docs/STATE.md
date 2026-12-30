# 状态 — Meizu21Note2MacOS

> 每次构建、每次真机启动后更新本页。状态只升到证据支持的那一级（`AGENTS.md` 规则 5）。

**当前：第一份固件镜像已在 CI 产出并校验（2026-12-30，run [52681280841](https://github.com/CathyOnMoon/Meizu21Note2MacOS/actions/runs/52681280841)），尚未碰手机。下一步是真机阶段 E1。**

仓库：<https://github.com/CathyOnMoon/Meizu21Note2MacOS>（本仓库，topic `unixnu`）、
<https://github.com/CathyOnMoon/uefi-m2468>（固件，`UniXNU/uefi-sheng` 的 fork，默认分支 `m2468`）。

## 已完成（2026-12-30）

| 项 | 状态 | 证据 |
|---|---|---|
| 设备仓库 `Meizu21Note2MacOS`（UniXNU schema 2） | 文件齐全 | `unixnu defconfig` / `status` / `tree` 通过；`porting-record.py check`：「m2468: 13 structured areas checked」（本地与 CI 各通过一次） |
| 板级配置 `board.toml` | 已填完，`example = false` | 7 个组件、126 条有序补丁、SoC 与 OS 档案解析为 arm64e / SM8550 / macOS 27.3（26C5035r） |
| 固件板级包 `uefi-m2468`（Mu-Silicium fork） | 提交 `0ae400d` | `Platforms/Meizu/m2468Pkg/`（DSC/FDF/内存图/配置图/SPMI 复位驱动）、`Resources/Configs/m2468.toml`；INF 源文件全部存在；DSC/FDF/包含文件与魅族 20 的 m2381Pkg 逐行对比，只差板级值和 UniXNU 模块 |
| 打包脚本 `scripts/make-images.sh` | 两档干跑通过 | 固件档：defconfig → build firmware → bootimg；内核档另加 package.sh |
| 工作流 `.github/workflows/package.yml` | 已写，YAML 校验通过 | 工具链步骤与 UniXNU-sheng 的工作流一致；钉住 UniXNU / NativeMetal / uefi-m2468 三个提交 |
| 文档 | README / AGENTS / HARDWARE / PITFALLS / FLASHING / RISK / 本页 | — |
| CI 固件档 | ✅ 第 3 轮通过（3 分 14 秒） | 第 1 轮：`unixnu defconfig` 要完整文件名；第 2 轮：uefi-sheng 钉的 Device-Binaries `a1501e0c` 已没有 `mars/` 目录，改钉魅族 20 用的 `036ba9f7`（96 个引用路径全部存在，API 核对）；第 3 轮全绿 |
| 第一份启动镜像 | `boot.img` 1,286,144 字节 | Android boot v4：kernel 1,273,283 字节 = gzip(BootShim 336 B + `SILICIUM_UEFI.fd` 3,145,728 B)，ramdisk 5 字节 `dummy`，无 DTB；ARM64 头 text_offset 0xa7100000、image_size 0x300150；sha256 `9f969f49…`。FD 解压后的 FVMAIN 里确认有 UFSDxe、EnvDxe、PmicDxe、SPMI、ButtonsDxe、USB 栈、UniXNU 三个模块、DarwinBoot、FAT/Partition、DtPlatformDxe 和本机 DTB |

**本机没有编过固件**：Homebrew 的 `llvm` 瓶子从 ghcr.io 下载停滞（0 KB/s），换清华镜像后清单文件取不到；
`uefi-m2468` 的子模块和 `refer/edk2` 本机也未拉取。按原定方案，固件在 GitHub Actions 编。

## 未验证 / 未知（按重要程度）

1. **固件能否点亮**：编译已过（host-verified），但 SEC、内存图、帧缓冲、UFS 读 rawdump 这些**一步都没在真机上跑过**。E4 之前一切都未知。
2. **魅族 ABL 的全部结论来自魅族 20**：`fastboot boot` 不可用、忽略 ramdisk、83.5 MiB 上限、不追加 DTB、7 次重试自动回 fastboot。
   21 Note 的 ABL 待 E1/E3 验证。
3. **分区大小**：`boot_b`、`rawdump`、`recovery_a` 的实际容量待 E1 `fastboot getvar all`。`rawdump` 按 leluo123 的 128 MiB 算。
4. **槽 b 是否可用**（leluo123 说不可靠；魅族 20/21 移植一直用它）。
5. **UEFI 内存图**：沿用魅族 20；21 Note 运行时设备树里没有 ADSP MHI / Global Sync / TZ Stat 三块 no-map 区，待核对。
6. **面板**：UEFI 阶段沿用 bootloader 点亮的帧缓冲（1264×2780 @ 0xb8000000），不碰面板初始化；是否能显示待实测。
7. **触摸**：主线 Linux 移植里不通（硬件级）。macOS 下大概率要靠按键 / USB。
8. **持久存储**：macOS 根卷放哪里未解（见 `RISK.md` 第 1 条）。
9. **内核**：XNU 源码本机没拉下来（网络超时），内核档只在 CI 跑过干跑。macOS 27.3 在这台机器上能否起来：未知。

## 下一步

| 步骤 | 谁做 | 内容 |
|---|---|---|
| ~~A3~~ | 已完成 | 两个公开仓库已建好并推送（`gh` 在本机本来就已登录）。 |
| ~~D~~ | 已完成 | `images` 工作流固件档已产出 `boot.img` + `SILICIUM_UEFI.fd` + `SHA256SUMS`（artifact `images-firmware`，保留 3 天；本地副本在 `~/Projects/m2468/images/firmware-run3/`）。 |
| E1 | 你 + 代理 | 手机进 fastboot，`fastboot getvar all` 只读采集（脱敏后存 `evidence/device/`），核对分区大小、槽位状态。见 `FLASHING.md` 第 1 节。 |
| E2 | 你 | 备份 Flyme 数据，下载官方完整包备用，电量 ≥ 50%。 |
| E3 | 你 + 代理 | 先试 `fastboot boot boot.img`（不写分区，预计不支持）。 |
| E4 | 你 + 代理 | 刷 `boot_b`（每条命令单独确认），看屏幕是否出现 UEFI 文字 / UniXNU 菜单；拍照存证；回槽 a。 |
| 之后 | — | CI 编内核档 → 刷 `rawdump` → 内核入口 → 显示 → 输入 → GPU → 存储……（见 `README.md` 路线图） |

## 证据目录约定

每次启动一个 `evidence/<日期-序号>/`：照片、固件日志（二维码导出）、镜像提交号与 sha256、内核参数、结果。
`evidence/` 不进仓库（`.gitignore`），脱敏后的摘要写进 `porting.toml` 对应领域。

## 变更记录

- **2026-12-30** 建仓库。两段式镜像方案定稿（`boot_b` 固件 + `rawdump` 载荷）；`ENABLE_SECUREBOOT=0`；占位 ramdisk；
  `rawdump` 128 MiB；DTB 只编进固件、不进 ESP。
- **2026-12-30** 发布两个仓库；CI 第 1 轮修 `defconfig` 文件名，第 2 轮把 `uefi-m2468` 的 `Binaries` 钉到
  `036ba9f7`（uefi-sheng 的 `a1501e0c` 已无 `mars/`），`companion-pins.toml` 随之指向 `0ae400d`。
- **2026-12-30** CI 第 3 轮通过：第一份 `boot.img`（1,286,144 字节）。`porting.toml` 的 firmware / packaging 升为 host-verified。
