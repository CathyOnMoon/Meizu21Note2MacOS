# Meizu21Note2MacOS

> **在魅族 21 Note（m2468，M468Q，骁龙 8 Gen 2 / SM8550）上原生运行 macOS 27.3 的 UniXNU 移植。**
> 不是虚拟机、不是远程桌面：XNU 直接跑在手机硬件上，Flyme 原样保留在槽 a，双系统共存。

**当前状态（2027-01-01）**：固件点亮屏幕并显示 UniXNU 菜单 ✅（2026-12-30）；内核上屏并打印日志 ✅（2026-12-31，最后一行
`Waiting on <dict … IOMedia … UUID 84581E99-…>` = 等 macOS 系统卷）；**阶段 3 分区完成** ✅（2027-01-01 E17）：
`userdata` 464.146 → **208.145 GiB**，新建 **`unixnu` 256 GiB**（LBA 56,901,376–124,010,239，`/dev/block/by-name/unixnu`），
`partition.py verify` PASS，Flyme 槽 a 正常启动。**下一步是阶段 D**：把根镜像刷进 `unixnu` 并用存储接线的 payload 首次启动。
实时细节：[`docs/STATE.md`](docs/STATE.md)；**AI 助手安装手册：[`docs/AGENT-INSTALL.md`](docs/AGENT-INSTALL.md)**；
完整刷写步骤：[`docs/FLASHING.md`](docs/FLASHING.md) 第 9 节。

这是 **UniXNU** 生态里的一个「格式 2」设备仓库：`board.toml` 描述板子，UniXNU 的构建驱动把三层配置（arm64e 架构 → SM8550 芯片 →
macOS 27.3 系统）与本仓库叠加，编出 UEFI 固件、XNU 内核和启动镜像。固件在配套仓库 `uefi-m2468`（`UniXNU/uefi-sheng` 的 fork）。
同芯片的小米平板 6S Pro（`UniXNU-sheng`）已有完整可用的 macOS 27.3 实现，芯片级做法全部向它对齐；板级事实来自魅族 20 的 UEFI/UniXNU
移植（RiverKawa271828）与本机主线 Linux 移植（leluo123）。

## 亮点

- **原生 XNU**：预链接的 macOS 27.3（26C5035r）内核经 UniXNU DarwinBoot 加载，16 KiB CPU 页、arm64e、源码 corecrypto，不靠模拟。
- **Flyme 完整保留**：只写 `boot_b`、`rawdump` 和分区后的 `unixnu`；`boot_a`、`vendor_boot`、`super`、`userdata` 等全部不碰，
  测试结束 `--set-active=a` 随时回 Flyme，数据都在。
- **两段式启动**：`boot_b` 装 1 MiB 的 UEFI 固件（gzip BootShim + FD），`rawdump`（256 MiB）装载荷 FAT 卷（`unixnu.toml` + `kernel.macho`
  + ADT + 信任缓存 + Data 种子）——魅族 ABL 裁掉了 `fastboot boot`、忽略 ramdisk、限制解压内核 ~83.5 MiB，只能这样绕。
- **持久化根卷**：从 `userdata` 尾部切出 `unixnu`（256 GiB，上游 dual_sys 流程：F2FS 缩容 + GPT 改写，每步读回），根镜像含
  OS / SystemOS / App 三个窗口和 3 张 `.vroot` 块表（`SHNGROOT v2`），内核经 `drivers/ShengUfs` 按名找 `unixnu`、用机主签名的
  root policy 逐块校验。
- **全开源可复现**：内核补丁、驱动、构建脚本、CI 与全部实验记录（E1–E17，含踩过的 79 条坑）都在仓库里；IPSW 构建时从 Apple 下载，
  仓库不含 Apple 文件与设备身份。

## 支持状态

图例：✅ 已在本机验证 · 🟡 部分 / 有已知限制 · ❌ 尚未完成

**系统与启动**

| 项 | 状态 | 说明 |
|---|---|---|
| UEFI 固件（DXE → BDS → 菜单） | ✅ | 启动 3（2026-12-30）：去掉了 `PmicDxeLa`（SPMI 崩）与 `SpmiResetDxe`（SPMI 探针 abort） |
| UniXNU 菜单读 `rawdump` 载荷卷 | ✅ | 内核启动 1/2：FAT 卷被 `UFSDxe`/`PartitionDxe`/`Fat` 读到，条目列出并倒计时进入 |
| DarwinBoot → XNU 内核入口 | ✅ | 内核启动 4：`cpu_common.c:946` 断言（sheng SIGP 竞态）由板级补丁修复 |
| 内核 IOKit、开机画面、`vc-text=1` 文字上屏 | ✅ | 内核启动 5/7（2026-12-31） |
| 持久化根卷 / `unixnu` 分区 | ✅ | E17（2027-01-01）：`userdata` 208.145 GiB + `unixnu` 256 GiB，verify PASS，Flyme 正常 |
| 首次启动到 macOS 桌面（阶段 D） | ❌ | **下一步**：刷根镜像 + 启动 3 固件 + 存储接线 payload |
| Apple 账户 / App Store | ❌ | 阶段 5 目标 |
| 系统在线更新 / FileVault | ❌ | 不在当前范围 |

**显示、输入、图形、网络、音频、电源**（阶段 4，见 `porting.toml` 各领域）

| 项 | 状态 | 说明 |
|---|---|---|
| 显示（GOP 帧缓冲） | 🟡 | 加载器帧缓冲（1264×2780）已给内核画开机画面；macOS 显示驱动（板级 display builder）待移植 |
| 触控（Goodix Berlin） | ❌ | 主线 Linux 移植判定硬件级不通（MISO 被外部拉低）；macOS 下大概率靠按键 / USB |
| UEFI 菜单按键 | ❌ | `ButtonsDxe` 依赖被去掉的 PMIC 协议（ABL 不配 SPMI）；靠倒计时 |
| GPU（Adreno 740 + NativeMetal） | ❌ | 组件已在配置；NativeMetal 前端待启用 |
| Wi-Fi / 蓝牙 / USB / 音频 / 电源 | ❌ | 按 `porting.toml` 领域逐个补齐 |

## 安装

> ⚠️ **装个 macOS 需要改 GPT 并缩 F2FS，不可逆；本机没有已验证的 9008/EDL 救砖手段。** 动手前看 [`docs/RISK.md`](docs/RISK.md)
> 与 [`docs/FAQ.md`](docs/FAQ.md)。所有写命令都要机主逐条确认（[`AGENTS.md`](AGENTS.md) 规则 1、2）。

准备：已解锁 bootloader 的魅族 21 Note（无官方解锁）、macOS + `fastboot`/`adb` + Python ≥ 3.11、USB 线、≥ 50% 电量、
GitHub 仓库 Secret `UNIXNU_UNIQUE_CHIP_ID`（你手机 chipid 的 8 位十六进制种子，不进仓库）。

一句话流程（细节全部在 [`docs/FLASHING.md`](docs/FLASHING.md) / [`docs/AGENT-INSTALL.md`](docs/AGENT-INSTALL.md)）：

1. **构建**：Actions `images` 档 `kernel`（或本机 `scripts/make-images.sh --kernel`）→ `boot.img`、`payload.img`、`userdata-root.sparse.img`
2. **固件**：`fastboot flash boot_b boot.img` → `--set-active=b` → 看到 UniXNU 菜单（阶段 1）
3. **载荷**：`fastboot flash rawdump payload.img` → 内核启动、日志上屏（阶段 2；此时停在等根卷）
4. **分区（TWRP 会话）**：`recovery_a` ← TWRP、`misc` ← `boot-recovery` → `partition.py plan --size-gib 256`（`MATCH`）→
   `apply` → `verify` → 恢复原厂 `recovery_a`、清零 `misc` → Flyme 在缩小后的 `userdata` 上开机（阶段 3，E17 已完成）
5. **根镜像**：`fastboot flash unixnu userdata-root.sparse.img` → `flash boot_b`（启动 3 固件）→ `flash rawdump`（存储接线 payload）
   → `--set-active=b` → 首次启动测试 ≤ 3 分钟 → 回槽 a（阶段 D）
6. **后面**：显示/触控/GPU 等硬件子域按 `porting.toml` 逐个补齐（阶段 4）

### 让 AI 助手引导安装

把下面这句发给你的 AI 编程助手：

> 请先完整阅读 https://raw.githubusercontent.com/CathyOnMoon/Meizu21Note2MacOS/main/docs/AGENT-INSTALL.md ，按它的步骤先向我确认机型、当前状态、
> 解锁与备份情况，再一步步带我完成安装/分区/首次启动；每一步写命令前先给我看预检结果并等我确认。

`docs/AGENT-INSTALL.md` 是决策顺序手册：第 0 步问清楚 → 第 1 步检查电脑和手机 → 第 2 步构建镜像 → 第 3 步按手机状态
（固件 / 载荷 / 分区 / 阶段 D）执行 → 第 4 步装好以后；附安全硬规则、正常静默时间、失败速查表与中断处理。

## 常见问题

- **支持哪些机型？** 只有魅族 21 Note（m2468 / M468Q，512 GB，Flyme 12.7.0.0A）。
- **会丢数据吗？** 写 `boot_b`/`rawdump` 不动 Flyme；分区（缩 F2FS + 改 GPT）不可逆但保留数据，须机主逐条确认。解锁本身会清数据。
- **为什么不提供系统镜像下载？** Apple 文件不能分发；IPSW 构建时从 Apple 下载（约 13.3 GB）。
- **一定要改 GPT 吗？** 要：根窗口 + 持久 Data 需要一整块裸分区，只有 `userdata` 尾部放得下（本机 256 GiB）。
- **`apply` 在 F2FS 缩容 EAGAIN？** 被 pinned 文件挡住（本机是 `/data/vendor/SPay_…` 2 GiB），清 PIN 位后重试（见 PITFALLS 76）。
- **能登录 Apple 账户吗？** 目标（阶段 5）；截至 2027-01-01 尚未首次启动到桌面。

全部问答见 [`docs/FAQ.md`](docs/FAQ.md)。

## 工作原理

```
电脑（fastboot / adb / scripts）
   │  阶段 1–2：fastboot flash boot_b / rawdump
   ▼
手机：原始 XBL → 解锁的 ABL → 槽 b 的 boot_b（1 MiB = gzip BootShim + UEFI 固件）
   → UEFI 驱动（点亮屏幕、UFS、FAT）→ UniXNU 菜单（rawdump 上的 FAT 卷）
   → DarwinBoot 读 kernel.macho + ADT + 信任缓存 + Data 种子 → XNU（16 KiB 页、arm64e）
   → 阶段 3（E17 已完成）：userdata 尾部切出 unixnu 256 GiB（F2FS 缩容 + GPT 改写）
   → 阶段 D：unixnu 上的 SHNGROOT v2 根镜像（OS / SystemOS / App 窗口 + 三张 .vroot 块表）
              + 签名的 root policy（boot 里的 policy 头）+ RamBlock + Data 卷
   → 根卷校验通过 → 挂载 Data → 首次启动
```

- **两段式启动**：魅族 ABL 裁掉 `fastboot boot`、忽略 boot 镜像 ramdisk、自己传 DTB、解压内核上限约 83.5 MiB（魅族 20 实测，
  21 Note 已实测第 1 条与槽位重置行为）。所以固件单独放一个分区（`boot_b`），载荷放 ESP 风格的 `rawdump`。
- **存储接线**：`drivers/ShengUfs` 在 LUN 0 GPT 里按名字找 `unixnu`（不回退 `userdata`），导出根诊断；`package/SourceStorage.cpp`
  在 `native-source-storage=1` 时启动源存储运行时，`native-ufs-root=1` 发布根窗口；`scripts/policies/macos-27.3-26C5035r/{OS,SystemOS,App}`
  是机主密钥签名的根策略头，`kernel.macho.vroot` 把三张块表带进载荷。
- **每次真机操作**都有记录：`docs/evidence/`（E1–E17 脱敏摘要）+ `porting.toml`（13 个领域的输入/配置/证据/下一步）。

## 仓库结构

| 路径 | 内容 |
|---|---|
| `board.toml` | 板子描述：三层配置选择、内核归档顺序、固件入口、启动镜像形状、内核参数、`[userdata]` 几何 |
| `feeds.toml` / `configs/` | 芯片共享仓库钉住提交；内核 defconfig；CI 的 UniXNU / NativeMetal / uefi-m2468 钉住提交 |
| `dts/m2468.dts` | 板级设备树 → 生成 XNU 读的 ADT（CPU、内存、UFS、splash 帧缓冲） |
| `drivers/ShengUfs` / `package/` | 板级 UFS 根驱动副本（按名找 `unixnu`）与存储运行时文件、根策略签名头 |
| `porting.toml` | 13 个领域的移植记录（状态、输入、证据、下一步），UniXNU 设备目录读取它 |
| `scripts/` | 构建与打包（`make-images.sh`、`package.sh`）、主机预检（`check-images.py`、`check-adt.py`、`check-xnu-patches.py`、`check-board-hooks-link.py`、`check-gpt-root.py`）、GPT 工具（`gpt-dump.py`、`gpt-split.py`、`gpt_backup.py`）、`dual_sys/`（上游分区工具适配副本）——见 [`scripts/README.md`](scripts/README.md) |
| `docs/` | [AGENT-INSTALL](docs/AGENT-INSTALL.md) · [FLASHING](docs/FLASHING.md) · [PITFALLS](docs/PITFALLS.md) · [RISK](docs/RISK.md) · [STATE](docs/STATE.md) · [HARDWARE](docs/HARDWARE.md) · [FAQ](docs/FAQ.md) · `evidence/` |
| `.github/workflows/` | `images`（固件/内核两档 CI）、`dual-sys-helper`（aarch64 静态 f2fs-shrink） |

## 构建

**GitHub Actions（推荐）**：Actions → `images` → Run workflow，`tier` 选 `firmware`（约 15 分钟：UEFI + `boot.img`）或 `kernel`
（加内核与 `esp.img`，需下载 XNU 与 IPSW）。平台种子放 Repository Secret `UNIXNU_UNIQUE_CHIP_ID`（8 位十六进制）。产物保留 3 天，
下载后请删除运行记录（含单台手机身份）。

**本机**（macOS，Homebrew `llvm lld dtc mtools`，Python ≥ 3.11，Xcode 27.3；`brew llvm/lld` 不要放进 PATH）：

```sh
git clone https://github.com/UniXNU/UniXNU.git
git clone https://github.com/CathyOnMoon/Meizu21Note2MacOS Meizu21Note2MacOS
git clone https://github.com/CathyOnMoon/uefi-m2468 uefi-m2468
cd Meizu21Note2MacOS
scripts/make-images.sh --dry-run --uefi ../uefi-m2468
scripts/make-images.sh --uefi ../uefi-m2468                           # boot.img + SILICIUM_UEFI.fd
scripts/make-images.sh --uefi ../uefi-m2468 --kernel --init-data      # + payload.img + kernel.macho
```

输出在 `../UniXNU/out/m2468/macos-27.3-26C5035r/m2468_macos/`（`images/` 与 `payload/`），附 `SHA256SUMS`。

## 不包含什么

- 任何 Apple 系统文件（IPSW 构建时从 Apple 下载）、任何从手机提取的固件；
- 设备身份：chipid / 序列号 / 平台种子不进仓库；
- 任何刷写自动化：每条写分区命令都要人工确认（`AGENTS.md` 规则 1、2）。

## 免责声明

本项目不提供任何担保，按现状提供；解锁 bootloader、改分区、装第三方系统可能导致数据丢失、设备变砖、失去保修或账号风险，由使用者自行承担。
本仓库不含任何 Apple 二进制或系统文件，也不与 Apple、高通、魅族有任何关联。安装前请阅读 [`docs/RISK.md`](docs/RISK.md)。

## 致谢

[UniXNU](https://github.com/UniXNU)（框架与 `UniXNU-sheng` 同芯片 macOS 参考） ·
[Project-Silicium/Mu-Silicium](https://github.com/Project-Silicium/Mu-Silicium) 与 [Project Mu](https://microsoft.github.io/mu/)（UEFI 基座） ·
[RiverKawa271828](https://github.com/RiverKawa271828)（魅族 20 的 UEFI 与 UniXNU 移植，魅族 ABL 事实来自它） ·
[leluo123](https://github.com/leluo123)（魅族 21 Note 的 UEFI 与主线 Linux 移植，面板 / 触摸 / 分区事实来自它）。

## License

BSD-2-Clause-Patent，见 [LICENSE](LICENSE)；来源与许可见 [NOTICE](NOTICE)。
