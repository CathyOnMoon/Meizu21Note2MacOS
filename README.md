# Meizu21Note2MacOS

> **Meizu 21 Note（m2468，M468Q，骁龙 8 Gen 2 / SM8550）原生运行 macOS 27.3 的 UniXNU 移植。**
> 目标：能登录 Apple 账户、使用 App Store 的桌面 macOS；Flyme 原样保留在槽位 a，双系统共存。
>
> **Current status: the firmware is alive on the device (stage E4, 2026-12-30). Boot 1 crashed in the vendor PMIC driver, boot 2 stopped at a debug probe — both because the ABL hands over an unconfigured SPMI arbiter — and boot 3, with both out of the image, runs every driver and BDS and shows the UniXNU menu on the panel (the menu has no key input yet). The kernel tier built on 2026-12-31 (CI run 52801980351, tenth attempt): a 256 MiB `esp.img` with the 136 MiB prelinked macOS 27.3 kernel and the first-installation Data seed. Stage 2 ran on the phone the same day: with `esp.img` on rawdump the menu lists the kernel entry and boots it, DarwinBoot reads the whole kernel collection, and then refuses before the kernel runs — `returned: Bad Buffer Size`, because `board.toml` lacked `packed_data_ramdisk = true` and the loader sized the packed 32 GiB Data seed at its logical size. Fixed; the second round (2026-12-31 10:20) **ran the kernel**: DarwinBoot hands off, the kernel comes up to the secondary bring-up and stops at a development assertion — a race between the sheng bring-up patch's SIGP recovery and Apple's `SIGPdisabled` check. A board patch fixes it: the third round (2026-12-31 11:42, CI run 52892694158) **brings the secondaries up, starts IOKit and draws the macOS boot screen** — the Apple logo with a progress bar that stops at about one third: the kernel is waiting for a root device, because this build has no consumer for the Data seed yet. The fourth round (13:54) with `-v` on the command line reached the same state with no text: `-v` is not an argument of this kernel (UniXNU's switch is `vc-text=1`). The fifth round (14:51, CI run 52913845021, `vc-text=1`) **put the kernel's own log on the panel**: the start-up is normal through the trust caches, the kexts and the APFS module, and the last kernel line is `IOFindBSDRoot`'s `Waiting on <dict ...>` — an `IOMedia` with the UUID of the macOS system volume, which does not exist on the phone yet; 60 s later the kernel takes the macOS recovery path and stops there (the macOS arm64 kernel has no `Still waiting for root device` and no automatic reset). Next: stage 3 — storage, where the owner chose to carve a partition out of userdata after a feasibility study (the root windows need a raw partition of about 18 GiB). The local build works (Xcode 27.3): kernel and payload in about a minute. See [docs/STATE.md](docs/STATE.md) (中文).**
> Only `boot_b`, `rawdump` and the slot metadata have ever been written; `boot_a` and every boot-chain partition are untouched, Flyme is the daily system on slot a.

这是 **UniXNU** 生态里的一个「格式 2」设备仓库：`board.toml` 描述板子，UniXNU 的构建驱动
把三层配置（arm64e 架构 → SM8550 芯片 → macOS 27.3 系统）和本仓库叠加，编出 UEFI 固件、
XNU 内核和启动镜像。固件在配套仓库 `uefi-m2468`（本仓库所有者名下的 fork，基于
[UniXNU/uefi-sheng](https://github.com/UniXNU/uefi-sheng)，提交钉在 `configs/companion-pins.toml`）。

同芯片的小米平板 6S Pro（`UniXNU-sheng`）已有完整可用的 macOS 27.3 实现，本仓库的芯片级
做法全部向它对齐；板级事实来自魅族 20 的 UEFI/UniXNU 移植（RiverKawa271828）和本机的
主线 Linux 移植（leluo123）。

## 为什么是「两段式」启动

魅族的 ABL（Android 引导程序）有几条硬约束（魅族 20 上逆向并实测；21 Note 上已实测第 1 条，以及刷写 / 切槽会复位槽位元数据并启动该槽；gunzip 上限和计数归零回退仍待验证）：

- `fastboot boot` 被裁掉，测试镜像**只能刷进分区**；
- ABL 完全忽略 boot 镜像里的 ramdisk，解压后的内核上限约 83.5 MiB；
- ABL 自己给内核传设备树，boot 镜像里不能追加 DTB；
- 同槽位连续失败 7 次会自动掉回 fastboot，`fastboot --set-active=a` 随时回 Flyme。

所以镜像分成两个文件，各写一个分区：

```
boot_b   (约 1 MiB)   boot.img   = Android boot v4 [ gzip(BootShim + UEFI 固件 3 MiB) ]
rawdump  (ESP)        esp.img    = FAT 卷：EFI/UniXNU/unixnu.toml + Payloads/kernel.macho 等
```

上电：ABL → boot_b 里的 UEFI（点亮屏幕、唤醒 UFS）→ UniXNU 菜单（在 rawdump 上找到配置）
→ DarwinBoot 加载 XNU → macOS。**`boot_a`、`vendor_boot`、`super`、`userdata` 等一律不碰**，
所以 Flyme 不受影响；固件启动失败只是白跑一趟，手机会自己回 fastboot。

## 仓库结构

| 路径 | 内容 |
|---|---|
| `board.toml` | 板子描述：三层配置选择、内核归档顺序、固件入口、启动镜像形状、内核参数 |
| `feeds.toml` | 芯片共享仓库 `UniXNU-sm8550-common` 的钉住提交 |
| `configs/m2468_macos_defconfig` | 内核 CONFIG（16 KiB 页、源码 corecrypto、设备树平台 expert…） |
| `configs/companion-pins.toml` | CI 检出的 UniXNU / NativeMetal / uefi-m2468 提交 |
| `dts/m2468.dts` | 板级设备树 → 生成 XNU 读的 ADT（CPU 拓扑、内存、UFS、splash 帧缓冲） |
| `porting.toml` | 13 个领域的移植记录（状态、输入、证据），UniXNU 设备目录读取它 |
| `scripts/package.sh` | UniXNU 规定的固定打包脚本（不可修改） |
| `scripts/make-images.sh` | 本机的两段式镜像：固件 + 空载荷 boot.img；`--kernel` 再加内核与 esp.img |
| `scripts/fetch-m2468-fdtblob.py` | 固件预检：按 sha256 拉取 UEFI 用的板级 DTB |
| `.github/workflows/package.yml` | GitHub Actions 云端编译（`firmware` / `kernel` 两档） |
| `docs/` | [硬件清单](docs/HARDWARE.md) · [坑](docs/PITFALLS.md) · [刷写](docs/FLASHING.md) · [风险](docs/RISK.md) · [状态](docs/STATE.md) |

## 构建

### GitHub Actions（推荐）

仓库 → Actions → **images** → Run workflow，`tier` 选 `firmware`（默认，约 15 分钟：UEFI 固件 + boot.img）
或 `kernel`（加 macOS 内核与 esp.img，需下载 XNU 源码与 IPSW）。产物保留 3 天，下载后请删除运行记录。
平台种子放仓库 Secret `UNIXNU_UNIQUE_CHIP_ID`（8 位十六进制，来自你手机的 chipid，**不要提交进仓库**）。

### 本机（macOS，Homebrew `llvm lld dtc mtools`，Python ≥ 3.11）

```sh
git clone https://github.com/UniXNU/UniXNU.git
git clone <本仓库> Meizu21Note2MacOS
git clone <uefi-m2468 的 fork> uefi-m2468
cd Meizu21Note2MacOS
scripts/make-images.sh --dry-run --uefi ../uefi-m2468
scripts/make-images.sh --uefi ../uefi-m2468                 # boot.img + SILICIUM_UEFI.fd
scripts/make-images.sh --uefi ../uefi-m2468 --kernel --init-data   # + esp.img + kernel.macho
```

输出在 `../UniXNU/out/m2468/macos-27.3-26C5035r/m2468_macos/images/`，附 `SHA256SUMS`。
刷写步骤与红线见 [docs/FLASHING.md](docs/FLASHING.md)。

## 路线图

| 阶段 | 内容 | 状态 |
|---|---|---|
| 0 | 仓库、固件板级包、CI | ✅ 固件档 CI 三轮通过 |
| 1 | 固件点亮屏幕：UEFI 文字 / UniXNU 菜单 | ✅ 启动 3（2026-12-30）：UEFI 跑完全部驱动和 BDS，**UniXNU 菜单显示在屏幕上**。内置配置 + `no boot entry found`（rawdump 上还没有载荷）；按键输入暂未接通，菜单靠倒计时进默认项 |
| 2 | DarwinBoot → XNU 内核入口（自动复位验证） | 🔶 阶段 2 第一轮上过真机（2026-12-31，`esp.img` of [run 52801980351](https://github.com/CathyOnMoon/Meizu21Note2MacOS/actions/runs/52801980351) 刷进 `rawdump`）：UEFI 读到载荷卷，菜单列出内核条目并自动进入，DarwinBoot 读完 136 MiB 内核后在窗口检查处拒绝（`returned: Bad Buffer Size`：`board.toml` 漏了 `packed_data_ramdisk = true`）；内核未运行。第 2 轮（10:20）**内核跑起来了**：DarwinBoot 跳转成功，内核跑到次核上线，停在 sheng 补丁与 Apple 断言的竞态（`cpu_common.c:946`）；板级补丁已加。第 3 轮（11:42，[run 52892694158](https://github.com/CathyOnMoon/Meizu21Note2MacOS/actions/runs/52892694158)）**内核越过断言、起 IOKit、画出 macOS 开机画面**：白苹果 + 进度条停在约 1/3 = 在等根设备（这份构建没带 Data 种子的消费者，阶段 3 存储的事）。第 4 轮（13:54）带 `-v` 一样无字（`-v` 不是 XNU 的参数）。第 5 轮（14:51，[run 52913845021](https://github.com/CathyOnMoon/Meizu21Note2MacOS/actions/runs/52913845021)）`vc-text=1` 后 **内核日志上屏**：启动过程全部正常，最后一行 `Waiting on <dict … IOMedia … UUID 84581E99-85BE-4957-AC53-2947E887B3E4>` = `IOFindBSDRoot` 在等 macOS 系统卷（阶段 3 存储） |
| 3 | 显示（复用 bootloader 帧缓冲）、触控（Goodix Berlin） | ⏳ |
| 4 | GPU（Adreno 740 + NativeMetal）、Wi-Fi/蓝牙、音频、电源 | ⏳ |
| 5 | 持久化根卷（分区方案待定）、Apple 账户 / App Store | ⏳ |

## 不包含什么

- 任何 Apple 系统文件（IPSW 由构建时从 Apple 服务器下载）、任何从手机提取的固件；
- 设备身份：chipid / 序列号 / 平台种子不进仓库；
- 任何刷写自动化：每一条写分区的命令都要人工确认（见 `AGENTS.md`）。

## 致谢

[UniXNU](https://github.com/UniXNU)（框架、`UniXNU-sheng` 同芯片 macOS 参考）·
[Project-Silicium/Mu-Silicium](https://github.com/Project-Silicium/Mu-Silicium) 与
[Project Mu](https://microsoft.github.io/mu/)（UEFI 基座）·
[RiverKawa271828](https://github.com/RiverKawa271828)（魅族 20 的 UEFI 与 UniXNU 移植，魅族 ABL 的事实来自它）·
[leluo123](https://github.com/leluo123)（魅族 21 Note 的 UEFI 与主线 Linux 移植，面板 / 触摸 / 分区事实来自它）。

## License

BSD-2-Clause-Patent，见 [LICENSE](LICENSE)；来源与许可见 [NOTICE](NOTICE)。
