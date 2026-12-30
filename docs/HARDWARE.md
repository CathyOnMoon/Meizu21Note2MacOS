# 硬件清单 — 魅族 21 Note（m2468，M468Q）

每一条都注明来源。分区、槽位、引导程序状态已于 2026-12-30 在阶段 E1 实测、解锁后 E1b 复核、E4 首次启动补充了 ABL 对槽位的处理（`fastboot getvar all`，脱敏副本在 `docs/evidence/`）；其余标「待实测」的仍要到真机阶段用原厂设备树核对。

| 项目 | 值 | 来源 |
|---|---|---|
| 机型 | 魅族 21 Note，代号 m2468，型号 M468Q | 手机背面 / 设置；[leluo123/m2468-mainline](https://github.com/leluo123/m2468-mainline) |
| SoC | 高通骁龙 8 Gen 2，SM8550（高通内部代号 Kailua；Mu-Silicium 的芯片包叫 KailuaPkg，二进制驱动目录叫 `Binaries/mars`） | 同上；[UniXNU-sheng](https://github.com/UniXNU/UniXNU-sheng)（同芯片） |
| CPU | 8 核：3× Cortex-A510、2× Cortex-A715、2× Cortex-A710、1× Cortex-X3；通用定时器 19.2 MHz；PSCI 1.0（smc） | `UniXNU-sm8550-common/dts/sm8550.dtsi` |
| GPU | Adreno 740（0x3d00000），GMU 740.1（0x3d6a000），GPU SMMU 0x3da0000 | 同上 |
| 内存 | 16 GB LPDDR5X | 本机；运行时设备树的内存表 |
| 存储 | 512 GB UFS（控制器 0x1d84000，PHY 0x1d80000，复位脚 tlmm 210） | `sm8550.dtsi`；主线 DTS `&ufs` 节点 |
| 屏幕 | 天马 ILI7838E LTPO AMOLED，1264×2780，DSC（2 片、每片 632×10、10 bpc），command mode，RGB101010；复位 tlmm 133，TE tlmm 86；bootloader 点亮后帧缓冲在 0xb8000000（0x2b00000 = 43 MiB） | leluo123 主线 DTS 与面板驱动；[leluo123/m2468-uefi](https://github.com/leluo123/m2468-uefi) 的 `m2468.dsc`（1264×2780×32） |
| 触摸 | Goodix Berlin 系列，挂 QUP SE4 SPI（`spi@a90000`），中断 tlmm 25，复位 tlmm 24；QUP FIFO 被硬件禁用，需 GPI DMA。**主线 Linux 移植里触摸不通：MISO 被外部持续拉低，判定为硬件级（可能个体故障）** | leluo123 `docs/★触摸根因_QUP-GPI_20261031.md`、`docs/★触摸最终结论_20261031.md` |
| 按键 | 音量上/下、电源（PMK8550 PON）；音量上 tlmm 6 | 主线 DTS `&pon_pwrkey` 注释 |
| 无线 | WCN7850：Wi-Fi 走 PCIe 0（wake tlmm 96，PERST tlmm 94，使能 tlmm 80），蓝牙走 UART | 主线 DTS `&pcie0` |
| PMIC | PM8550 / PM8550B / PM8550VE / PM8550VS / PMK8550（SPMI）；PM8010 在本机不应答；充电走 pmic-glink | 主线 DTS 头注释与 `&apps_rsc` |
| 音频 | ADSP 0x9ea00000（adspslpi 区 0x4080000）；CS35L45 功放 | 主线 DTS |
| USB | DWC3 0xa600000 | `sm8550.dtsi` 固件包 DXE 列表 |
| 原厂系统 | Flyme 12.7.0.0A，Android 16（SDK 36），内核 5.15 | E1 实测 `adb shell getprop`；内核版本见 leluo123 主线移植的基线说明 |

## 内存分区（运行时设备树，leluo123 主线 DTS，16 GB 机）

```
0x80000000 + 0xe00000       14 MiB
0x811d0000 + 0x56e30000     1.3 GiB
0xd8140000 + 0x20000
0xd8800000 + 0x0
0xe3bb0000 + 0x1c450000     452 MiB
0x880000000 + 0x38700000    906 MiB
0x8c0000000 + 0x140000000   5 GiB
0xa00000000 + 0x200000000   8 GiB   （到 0xc00000000）
```

保留区（同源）：ramoops 0xa8000000+0x200000、chipinfo 0x81cf4000+0x1000、hwfence 0xe6440000+0x2dd000、
llcc_lpi 0xff800000+0x600000、rmtfs 0xe7900000+0x280000、splash 0xb8000000+0x2b00000、adspslpi 0x9ea00000+0x4080000。
魅族 20 的 UEFI 内存图另外列了三块位于 RamManager 空洞里的 no-map 区（ADSP MHI 0x81f00000、Global Sync 0x82600000、
TZ Stat 0x82700000）——不在 21 Note 的这份表里，**待实测**本机运行时树是否也有（没有列进 UEFI 内存图的话，EFI 分配可能撞到 XPU 围栏页）。

## UEFI 固件内存图（`uefi-m2468/Platforms/Meizu/m2468Pkg/Library/MemoryMapLib`，沿用魅族 20）

UEFI 栈 0xA7000000–0xA7F00000，FD 在 0xA7100000（3 MiB），内核窗口 0xA8000000+0x10000000，
显示保留 0xB8000000+0x2B00000，TZApps 0xD8800000+0x7400000。

## 存储分区（E1 实测，2026-12-30，`fastboot getvar all`；脱敏副本在 `docs/evidence/`）

| 分区 | 大小 | 用途 / 本项目是否写 |
|---|---|---|
| `boot_a` / `boot_b` | 各 **96 MiB**（0x6000000） | 本项目**只写 `boot_b`**（约 1.3 MB 的 boot.img） |
| `rawdump` | **256 MiB**（0x10000000） | 高通崩溃转储区；leluo123 当 ESP 用（他只用了 128 MB）。本项目**写**：256 MiB 的载荷 FAT 卷 |
| `recovery_a` / `recovery_b` | 各 100 MiB（0x6400000） | 魅族 20 的 UniXNU 移植把 ESP 放这里；本项目不写（**红线**） |
| `vendor_boot_a/b` | 各 96 MiB | **红线**。原厂 DTB 在这里，ABL 用它做 BoardDtMatch |
| `dtbo_a/b` | 各 24 MiB | **红线** |
| `init_boot_a/b`、`vbmeta*`、`uefi_a/b`（5 MiB）、`vm-bootsys_a/b`、`hyp`、`aop*`、`cpucp`、`dsp`、`mdtp*`、`keymaster`、`shrm`、`imagefv`、`uefisecapp`、`qupfw`、`devcfg`、`featenabler`、`xbl_ramdump`、`bluetooth` | — | **红线**（整套 A/B 启动链） |
| `modem_a/b`、`modemst1/2`、`fsg`、`fsc` | — | **红线**（IMEI 与射频校准） |
| `userdata` | 499 GB（0x7409593000，f2fs，加密） | **红线**（macOS 根卷放哪里见 `RISK.md`） |
| `super`（8 GiB）、`metadata`（64 MiB）、`xbl*`、`abl`、`tz`、`persist`、`misc`、`frp`、`devinfo`、`keystore`、`proinfo`、`private`、`param` | — | **红线** |

`max-download-size` 768 MiB；存储 `SM_ UFS`；`product: kalama`；`hw-revision: 20000`。

## 引导程序状态（E1 / E1b / E4 实测，2026-12-30）

- E1 时**锁定**：`lock_state:locked`、`unlocked:no`、`Device unlocked: false`、`Device critical unlocked: false`（Android 侧 `ro.boot.flash.locked=1`、
  `verifiedbootstate green`）。魅族 21 Note 没有官方解锁（`PITFALLS.md` 第 28 条）；机主当天经第三方途径解锁。
- **E1b 解锁后**：`lock_state:unlocked`、`unlocked:yes`、`Device unlocked: true`、`Device critical unlocked: true`；`secure:yes`、`Verity mode: true` 仍是原值；
  分区表与 E1 完全一致；Flyme 12.7.0.0A 正常启动。
- 槽位（E1）：`current-slot:a`；槽 a `successful=yes`、`unbootable=no`；槽 b `unbootable=yes`、`successful=yes`；两边 `retry-count 6`，`slot-count 2`。
- ABL 对槽位元数据的处理（E4 实测）：刷某槽的 `boot_<槽>` → 该槽 `unbootable=no`、`successful=no`、`retry-count=7`（槽 b 的不可启动标记就是这样清掉的）；
  `--set-active=<槽>` → 目标槽同样复位并真的被启动；一次失败启动 + 一次组合键进 fastboot 让计数 7 → 5；回槽 a 后槽 a 也是 `successful=no`，
  要等 Flyme 完整启动一次由系统重新标记。
- `fastboot boot` 返回 `unknown command`（E3 实测）：ABL 裁掉了 CmdBoot，和魅族 20 一致。
- 固件：Flyme 12.7.0.0A（Android 16，SDK 36），`kernel:uefi`，`fastboot-reason:key`。

## 启动链

```
XBL → ABL（读 boot_<当前槽>；忽略 ramdisk，不追加 DTB，自带 vendor_boot 的 DTB）
    → boot_b: boot.img v4 = gzip(BootShim + SILICIUM_UEFI.fd 3 MiB @0xA7100000)
    → UEFI（Mu-Silicium）：沿用 bootloader 的帧缓冲显示调试文字；唤醒 UFS；读 rawdump 上的 FAT
    → UniXNU 菜单（EFI/UniXNU/unixnu.toml）
    → DarwinBoot 加载 Payloads/kernel.macho + kernel.macho.adt
    → XNU（macOS 27.3）
```

E4 启动 1（2026-12-30）实测到第三行：ABL 加载并启动了 `boot_b` 里的 boot.img，UEFI 的 SEC 和 DXE 核心运行，
调试文字画在 bootloader 的帧缓冲上；随后崩在高通 `PmicDxeLa` 驱动。启动 2 去掉它后，整张启动顺序表跑完（UFS、分区、FAT、USB、
按键、显示、BDS 的驱动都执行了），停在一个读 SPMI 通道寄存器的调试探针上；启动 3（21:22）再去掉探针，固件跑完全部驱动和 BDS，
**UniXNU 菜单显示在屏幕上**——第四行实测到（`docs/STATE.md`、`docs/evidence/e4-boot3-2026-12-30.txt`）。
此时 rawdump 上还没有载荷，菜单用的是内置配置；UEFI 是否读到 rawdump 要等载荷放上去才能确认。
