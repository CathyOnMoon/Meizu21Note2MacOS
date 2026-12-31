# 坑 — 魅族 ABL、21 Note 板级、UniXNU 框架

全部来自别人真踩过的记录，每条注明出处；标「未在本机验证」的是魅族 20 上的结论。

## 一、魅族 ABL（引导程序）

| # | 坑 | 出处 |
|---|---|---|
| 1 | **`fastboot boot` 不可用**：魅族 ABL 裁掉了 CmdBoot，测试镜像只能刷进分区。**本机 E3 实测**：下载 OKAY，`Booting` 返回 `unknown command`。 | RiverKawa271828 魅族 20 移植；本机 `docs/evidence/e3-fastboot-boot-2026-12-30.txt` |
| 2 | **ABL 完全忽略 boot 镜像的 ramdisk**，解压后的内核上限约 83.5 MiB（gunzip 窗口 [0x80080000, 0x85580000)）。载荷不能塞进 boot.img，只能放单独的 ESP 分区由 UEFI 读。 | 同上 |
| 3 | **ABL 自己传设备树**（用 vendor_boot 里的 DTB 做 BoardDtMatch）；boot 镜像里追加 DTB 会不过校验。`append_dtb = false`。 | 同上；leluo123 |
| 4 | **同槽位连续失败 7 次，ABL 自动掉回 fastboot**；`fastboot --set-active=b` 重置计数。这是「保留 Flyme」的保险：槽 b 的镜像坏了，手机自己回 fastboot，槽 a 的 Flyme 照常。 | 同上（r55d，实测 retry-count 7） |
| 4a | **本机 E1 实测：槽 b 带着不可启动标记**（`slot-unbootable:b:yes`，同时 `slot-successful:b:yes`，retry-count 6）。**E4 实测：刷 `boot_b` 就清掉了它**——刷写把该槽复位为 `unbootable:no` / `successful:no` / `retry-count:7`，ABL 正常启动槽 b。leluo123 的「slot b 不可靠」至少不是这个标记造成的。 | 本机 E1 / E4，`docs/evidence/e1-…`、`e4-boot1-…` |
| 5 | leluo123 记录「**slot b 不可靠**，刷完必须 `--set-active=a`」；魅族 20/21 的移植则一直用 boot_b 成功。21 Note 的槽 b 已在 E4 实测可用（刷写清掉不可启动标记，ABL 正常启动它）。 | leluo123/m2468-uefi README |
| 6 | 固件 **`ENABLE_SECUREBOOT=0`**：=1 时 LoadImage 会拒签。 | 魅族 20 UniXNU 移植 |
| 7 | `disable_gunyah_watchdog = true` 必须设，否则重载内核几秒后被看门狗打断。 | leluo123 |
| 8 | FD 的 `base`/`size`（0xA7100000 / 0x300000）编译进 BootShim，换机型要重算；打包时驱动会核对。 | leluo123；UniXNU `uefi-firmware.md` |
| 9 | 在 ESP 上就地改 `unixnu.toml` 时不能走 8.3 短名（`UNIXNU~1.TOM`），会毁掉长文件名项，Mu 随即丢掉整个配置。 | 魅族 20 UniXNU 移植（r55a） |
| 10 | 刷写「OKAY」不是证据：刷完读回比对 sha256 再重启（Linux 下 `dd \| sha256sum`）。 | 魅族 20 UniXNU 移植 |

## 二、21 Note 板级

| # | 坑 | 出处 |
|---|---|---|
| 11 | **ESP 会被破坏**：rawdump（128 MB）里的文件两次莫名损坏，表现是黑屏无端口，而 fastboot 仍正常。修复 = 重刷 ESP。rawdump 本是高通的崩溃转储分区，Flyme 崩溃时可能被写。 | leluo123 `★触摸最终结论_20261031.md` |
| 12 | **ESP 里不要放 dtb**（leluo123 README 第 1 条）；但他后来又证实 ESP 里的 dtb 从不被加载，真正生效的是固件 `FdtBlob/` 里编进 FD 的那份。我们的做法：DTB 只在固件里（预检拉取），ESP 只放 UniXNU 载荷。 | leluo123 两处记录 |
| 13 | **面板「坏状态」**：黑屏无端口，和 ESP 损坏表现一样。区分：先重刷 ESP，还不行才是面板。修复要刷原厂三件套进 recovery 让原厂驱动复位面板。 | leluo123 |
| 14 | 面板参数不能照抄魅族 20（BOE）：21 Note 是天马 ILI7838E，时序、DSC、初始化序列全不同；cmd mode 必须保留 BURST_MODE；读 `0x84/0x100/0x104/0x330` 寄存器会挂死总线。 | leluo123 踩坑合集 13–15 |
| 15 | **触摸在主线 Linux 里不通**：QUP FIFO 被硬件禁用、走 GPI DMA 之后依然 MISO 读 0，上拉测试证明该线被外部拉低 → 判定硬件级。对本项目意味着：macOS 下触摸可能不可用，输入要靠按键 / USB。 | leluo123 触摸根因 + 最终结论 |
| 16 | MX 电源域不能钉高档位（会破坏 DDR/LLCC 时序，直接掉 fastboot）；performance governor 锁频会随机重启。 | 踩坑合集 22–23 |
| 17 | 电量不到 25% 就刷会黑屏（3.70V 才拉起来）。我们要求 ≥ 50%。 | 踩坑合集 8 |
| 18 | `make ... \| tail` 吃掉退出码，刷的是上次的镜像；Windows 原生 fastboot.exe 不认中文文件名和 `/c/...` 路径。 | 踩坑合集 4–5 |

## 三、UniXNU 框架（读源码与文档所得，`UniXNU` 2026-12-29 主线）

| # | 坑 | 应对 |
|---|---|---|
| 19 | `board.example = true` 会拦住 `build`/`bootimg`/`release`；占位符填完才能关。 | 本仓库已置 `false` |
| 20 | **数组是整体替换**：`kernel.archives`、`components.include`、`payload.kernel_args`、`config_fragments`、`patch_series` 一旦写了就是完整列表，不会和 profile 的数组合并（表才按键合并）。 | 每次加组件都要同步 `archives` |
| 21 | `unixnu release`（即 `scripts/package.sh`）**总是把 payload 打进 boot.img**；魅族的 boot.img 必须不带 ramdisk。 | `scripts/make-images.sh` 用单步命令打包 |
| 22 | `unixnu build payload` 必须有 `kernel.macho`——没有内核就做不出「空载荷」，固件-only 镜像要用 `bootimg --ramdisk <占位>` 单独打。 | 同上 |
| 23 | `GopFramebuffer` 在组件目录里是 `build_stage = "embedded"`、没有构建配方：macOS 的显示要靠板级脚本（sheng 的 `scripts/build-gop-legacy-display-27.py` + 26C5035r 的 ABI 夹具）通过 `kernel.embedded_components` 编进去。 | 阶段 3 移植该脚本 |
| 24 | XNU 源码（apple-oss-distributions/xnu）浅克隆很大，弱网会超时；只有内核步骤需要它，固件步骤不需要。 | 本机只跑固件；内核在 CI 编 |
| 25 | UniXNU 菜单找配置的顺序：先自己所在的卷，再遍历所有 SimpleFileSystem 卷——这就是 rawdump 上的 FAT 能被发现的原理（`package/UniXNUPkg/Library/UniXNULib/Config.c`）。 | 无需 `UniXNURamDiskDxe` 也能起，但按官方要求保留它 |
| 26 | 上游 DarwinBoot 不解压内核成员：魅族 20 移植的 `kernel_compression = "lzma"` 是他们自己改的，本仓库的 kernel.macho 必须原样放进 128 MiB 的 ESP。 | 内核太大时要另想办法 |
| 27 | GitHub 未登录 API 配额 60 次/小时，搜索接口在本网络下几乎必失败；`/search/*` 结果不可信。 | 用 `raw.githubusercontent.com`、HTML 页面和本地克隆 |
| 28 | **本机 E1 实测：引导程序是锁的**（`unlocked:no`、`lock_state:locked`、`secure:yes`、`Device critical unlocked: false`；Android 侧 `ro.boot.flash.locked=1`、`verifiedbootstate green`）。锁定状态下 `fastboot flash` 一律被拒。**魅族 21 Note 没有官方解锁**：第三方途径只有两类——(a) 9008/EDL 用 QPST 读 `frp` 分区、把 `frp` 标志后的 `01` 改 `00` 刷回，再 `fastboot flashing unlock`（ODM 类机型，清空数据）；(b) 付费商家代解（meizubl.com 之类，约 ≤150 元）。风险：引导文件来源、EDL 误操作、封机、失保。机主先决定暂不解锁，随后于 2026-12-30 经第三方途径解锁（E1b 复核：`unlocked:yes`、`Device critical unlocked: true`，分区表不变，数据已清空）。 | 本机 E1；[ROM基地教程](https://m.romjd.com/jiaocheng/content/27916)、[2026 全品牌 BL 解锁状态汇总](https://github.com/AdaUnlocked/2026-All-Brands-Bootloader-Unlock-Status) |
| 29 | **`rawdump` 实际 256 MiB**（0x10000000），不是 leluo123 写的 128 MB——他只用了前一半。载荷卷按 256 MiB 做（`board.toml [payload] size_mib = 256`）。`boot_a/b` 各 96 MiB、`recovery_a/b` 各 100 MiB，和魅族 20 一致。 | 本机 E1 `fastboot getvar all` |
| 30 | `adb` 一连上电脑，`adb devices` 就会把序列号打到终端；抓日志、写证据前先把 `serialno` / `chipid` / `socid` 行脱敏，原始文件只留在本机 `~/Projects/m2468/evidence/`，仓库里只放脱敏副本。 | 本机 E1 |
| 31 | **21 Note 的 ABL 不配置 SPMI 总线**：UEFI 里 `PmicDxeLa` 一探测 PMIC 就同步异常（本机启动 1 实测：`Synchronous Exception at 0xC46BD840`，SPMI.dll+0x3840 ← PmicDxe.dll+0xD044 ← DxeCore.dll；`SPMI.inf(258)`）。`PmicDxe` 在 APRIORI 里，它崩了后面的 DXE 全不执行。leluo123 的做法是关掉 `PmicDxe`（`uefi-m2468` `7d93e91` 起照做）。代价：没有任何 PMIC 协议——`ButtonsDxe` 的 DEPEX 需要其中两个，拿掉 `PmicDxe` 后它根本不被调度（启动 2 时的「不崩」其实是没跑），整张启动顺序表照样过了。魅族 20 同一驱动开着能启动，差别在 ABL。 | 本机 E4 启动 1；leluo123 `04_突破报告` |
| 32 | **刷写和 `--set-active=<槽>` 都会复位目标槽的元数据**（`successful` → `no`，`retry-count` → `7`）。回到槽 a 之后槽 a 也是 `successful:no`，要让 Flyme 完整启动一次重新标记，不要回槽后马上断电。一次失败启动 + 一次组合键进 fastboot 会让计数 7 → 5。 | 本机 E4 |
| 33 | **固件没有超时、没有温度管理**：崩溃后死循环，屏幕停在日志上（启动 1 停了约 9 分钟，未发热）。每次固件测试控制在 3 分钟内，由人长按电源结束。固件不写闪存（FD 无可写变量区），死循环本身对手机无害。 | 本机 E4 |
| 34 | **SPMI 通道寄存器一读就外部中止**（本机启动 2 实测）：leluo123 的调试探针 `SpmiResetDxe` 读 `0x0C500008` 触发 `Data abort: Synchronous external abort`（ESR 0x96000010），它前面的 core / cnfg 寄存器读取没有中止。异常处理程序打印完就死循环，后面的驱动、BDS 全不执行。所以 `SpmiResetDxe` 必须去掉（`uefi-m2468` `b20169d` 起已删）；在固件自己把 arbiter 配好之前，任何碰 SPMI 通道区的驱动都会这样。 | 本机 E4 启动 2 |
| 35 | **屏幕上的日志是一个环，不是向上滚动的终端**：Silicium 的 `FrameBufferSerialPortLib` 写满一屏后回到最顶上覆盖最旧的行，并在新旧行之间留一个空行。读照片：先从空行下面一路读到底边（旧），再从顶边读到空行（新）。一屏约 115 行 × 70 列。拍照要**分上下两张、稍微重叠**拍全，只拍下半截会把最新的一段当成最旧的。 | 本机 E4 启动 2；`SiliciumPkg/Library/FrameBufferSerialPortLib/FrameBufferSerialPortLib.c` |
| 36 | **固件启动到底的样子（本机启动 3 实测）**：UniXNU 菜单先用内置配置起来（`version 0.1.0`、`built-in configuration`、4 个动作项 Return to firmware / Restart / Power off / Tools、粉字 `no boot entry found`、倒计时 10 秒），因为 rawdump 上还没有载荷。倒计时走完执行默认项「Return to firmware」→ 回到 BDS → 没有可启动的系统 → 显示 `Failed to Find an Operating System!`（`PlatformBootManagerUnableToBoot`），再停 10 秒关机。看到这两幕不是故障，是「载荷还没放」。 | 本机 E4 启动 3；`SiliciumPkg/Library/BootManagerLib/BootManager.c` |
| 37 | **菜单暂时不收按键**：日志 `[Bds] Connect ConIn failed – Not Found!!!`——按键设备路径没连上。页脚 `UNIXNU: menu: … input yes` 只说明存在 Simple Text In 协议（串口那个），不代表音量键能用。`ButtonsDxe` **根本没被调度**：它的 DEPEX 需要两个只由 `PmicDxeLa` 安装的 PMIC 协议（镜像分析：启动 1 镜像里这两个 GUID 在 PmicDxe 里，启动 3 镜像里只剩使用方），而且它的按键是经 SPMI 读 PMIC SDAM 的。固件自己配好 SPMI arbiter 之前，UEFI 阶段没有实体按键；另一条路是 OTG 键盘。在那之前，菜单只能靠倒计时进默认项。 | 本机 E4 启动 3 |
| 38 | **macOS 27.3 的内核预链接要求板级 bring-up 补丁**：XnuPrelink 的审查表（`fileset-26C5035r-symbols.json`）把 AppleMobileFileIntegrity 里的 PAGE_SHIFT_CONST 槽位绑到 `_unixnu_kernel_stack_shift`，这个符号只在板级补丁里定义（本机内核档第 6 次执行 CI 52782032856 停在这里）。同芯片参考设备 `UniXNU-sheng` 的设备补丁序列（`patches/xnu-12377/`：cpu-idle、amp、source-storage-runtime、约 2000 行的 bringup——16 位 ASID、用户地址空间大小切换、kext 栈余量读取的移位、hypervisor 下的空闲/WFI、SIGP 恢复等）是 SM8550 跑 xnu-12377 的平台级工作，本仓库原样纳入。这些补丁引用的 5 个外部钩子由 `scripts/build-board-hooks.py` 打桩。**验证补丁链不用跑 CI**：`scripts/check-xnu-patches.py` 在本机稀疏拉取补丁涉及的 200 多个 XNU 源文件干跑整条链，几秒钟出结果。 | 本机内核档 CI；`UniXNU/kits/XnuPrelink/fixtures/` |
| 39 | **板级钩子桩必须是强定义**：内核源码对板级钩子是 `__attribute__((weak_import))` 引用（`ArmCpu.cpp`、`bsd_init.c`、`kern_exit.c`）。ld64 在 `-kernel` 链接里对「没定义的 weak import」直接报错，但对「绑定到 *weak* 定义的 weak import 引用」会留一条 chained-fixup import（给更强的定义留覆盖的机会）；XnuPrelink 的 `kc_image.fixups()` 见到 import 就拒绝（`Chained fixup imports are not supported`）。本机内核档第 7 次执行（CI 52790965819）停在这里——桩归档当初写成 weak，白等 25 分钟。解法：`scripts/build-board-hooks.py` 的定义全部改成强定义；以后真驱动接入时替换对应的那条桩（链接的重复符号错误会点名）。第 8 次执行就由它点名了 `sheng_dump_user_backtrace`（bring-up 补丁自己定义了这个钩子，桩删掉即可）；加钩子前先在打过补丁的源码树里搜一遍同名定义。**本机两秒预检**：`python3 scripts/check-board-hooks-link.py` 把 `BoardHooks.c` 按 `-static -kernel` 链成一个 arm64e 镜像并数 import（强定义 0 个，323c473 的 weak 版本 6 个），CI 在 images 步骤前也先跑它。只需 Command Line Tools。 | 本机内核档 CI（ld-1267 复现）；`UniXNU/kits/XnuPrelink/kc_image.py` |
| 40 | **`board.toml [adt]` 必须是「按类型分表」**：`[adt.<节点>.u32]` / `.u64` / `.string` / `.strings` / `.bytes` 下面才是属性；键名里带点的（如 `kern.maxvnodes`）要加引号，否则 TOML 把它当成子表。UniXNU 的 `devicetree.generate` 遇到不是整数的值只会抛 `struct.error: required argument is not an integer`，看不出是哪张表。本机第 9 次执行在预链接通过之后栽在这里。**本机一秒预检**：`python3 scripts/check-adt.py` 用 dtc 编译 `dts/m2468.dts`，再跑 UniXNU 的生成器（公开种子），并检查内核要读的节点都在；CI 在 images 步骤前也跑它。 | 本机内核档 CI 52797598267；`UniXNU/scripts/unixnu/devicetree.py` |
| 41 | **Data 种子要在 `[payload.adt]` 里声明成打包格式**：`packed_data_ramdisk = true`。UniXNU 的 `make-macos-data-seed.py` 永远输出 `DBRDISK1` 打包格式（只存非零页：本机 32 GiB 逻辑卷实际 21 MiB），设备树生成器据此在 `/chosen/memory-map` 写 `PackedRAMDisk`；没有这个键它写 `RAMDisk`（整体展开），DarwinBoot 就把 ramdisk 按逻辑大小 32 GiB 算进内核窗口，`used > window − 32 MiB` → `EFI_BAD_BUFFER_SIZE`，菜单报 `'…' returned: Bad Buffer Size`。本机第一次内核启动（2026-12-31）就是这样停的，白等一轮 CI 和一次刷写；参考板 sheng、fuxi 都有这一行。**对照办法**：`DarwinBoot.c` 返回 `EFI_BAD_BUFFER_SIZE` 的只有四处（文件超读取上限、ramdisk 表、内核参数、窗口检查），拿镜像逐条对；`python3 scripts/check-adt.py --kernel kernel.macho --ramdisk data.dbr` 会按加载器算法重放 used 对窗口（修后 157.0 MiB / 6144 MiB）。 | 本机内核启动 1 / 2；`DarwinBootPkg/Driver/DarwinBoot.c`、`PackedRamdisk.h`；`UniXNU/scripts/unixnu/devicetree.py:404` |
| 42 | **sheng 的 `SIGP` 恢复补丁会踩 Apple 的 DEVELOPMENT 断言**：设备补丁序列里照搬的 `zzzz-sheng-ipados27-bringup.patch` 加了 `sheng_sigp_recover()`——别的核向一个「已 started 但 `SIGPdisabled` 还在」的核发 IPI 时替它清掉标志再发。新核上线时 `cpu_machine_init()` 刚把 StartedState 置上，引导核若在这几条指令的窗口里给它发 `SIGPast`，标志就被清了；几百条指令后新核走到 `processor_cpu_reinit` 的 `assert_ml_cpu_signal_is_enabled(false)`（期望 `SIGPdisabled` 仍在）→ panic（本机内核启动 4 实测：`cpu_common.c:946 Assertion failed: getCpuDatap()->cpu_signal == SIGPdisabled (0x8 == 0x80000000)`，栈 `processor_start_thread → processor_cpu_reinit`）。功能上无害（开中断后那个 IPI 照常处理），但开发版内核停。修法是本机自己的板级补丁 `zzzzz-m2468-sigp-recovered-assert.patch`：恢复时记位，断言放行被恢复的核。**对恐慌屏的办法**：一张整屏照片就够；用 `nm -n kernel.macho` 的有序符号表按地址二分找最近的符号（内核基址取 hand-off 行的 `va`），`atos` 对 MH_FILESET 里的静态函数会给错名字。 | 本机内核启动 4；`osfmk/kern/machine.c` `processor_cpu_reinit`、`osfmk/arm/cpu_common.c` |
| 43 | **固件 DXE 调度会偶发卡住**（本机内核启动 3，2026-12-31）：日志停在 `ScmDxeLA_Kalua` 之后的 `DALTLMM.efi`，没有异常文字、没有菜单，再启动一次就好了。同一份 `boot_b` 固件 5 次启动里 1 次；发生在 `UFSDxe` 之前，所以和 `rawdump` 上的内容无关。看到停在某一行调度日志不动，先长按电源回 fastboot 再启动一次；若总停在同一驱动才算确定性问题。 | 本机内核启动 3 |
| 44 | **苹果标志 + 进度条停在约 1/3 = 内核在等根设备，不是崩了**（本机内核启动 5，2026-12-31）：内核越过次核上线、起 IOKit 后在加载器留下的帧缓冲上画自己的开机画面；没有任何块设备可挂载时进度条就停在那儿不动。和 panic 屏的区别：没有文字、没有 `autoreset`（`autoreset=180` 只在 panic 路径上生效，等待路径不会自己重启），所以这种状态要**长按电源 10–15 秒**才能结束。内核参数没带 `vc-text=1` 时非 panic 状态屏幕不打字，要读内核文字必须加 `vc-text=1`（第 46 条；这里原先写的 `-v` 是错的）。 | 本机内核启动 5；xnu-12377 `iokit/bsddev/IOKitBSDInit.cpp` 的 `IOFindBSDRoot` 等待循环（macOS arm64 内核里 `Still waiting for root device` 被编译掉，见第 47 条） |
| 45 | **本地编译的 Xcode 版本要跟 Mac 的系统走，不能照抄 CI**：CI 的 `macos-26` runner 选的是 Xcode 26.6，但这台 Mac 是 macOS 27.3.1（Golden Gate），Xcode 26.x 双击直接报「与 macOS Golden Gate 不兼容」，要先看 `softwareupdate --list` 给的是哪个版本的 Command Line Tools（本机是「for Xcode 27.3」）再下对应的 Xcode。Homebrew 也会因 CLT 太旧拒装公式（`ipsw` 就是这样）。另外本机 `scripts/package.sh` 写死了 `python3`（系统是 3.9，没有 `tomllib`），要把 venv 的 3.12 放到 PATH 最前面再跑。 | 本机 2026-12-31 搭本地编译环境 |
| 46 | **`-v` 不是 XNU 的参数，别指望它把内核文字打上屏**：xnu-12377 的 osfmk / bsd / iokit / pexpert 里没有任何解析 `-v` 的代码（那是 Apple 自家 iBoot 的事：iBoot 遇到 `-v` 就不把显示交给内核），DarwinBoot 又永远把控制台报成图形模式（`BootVideo.h` 里 `Video[1] = 1`），所以 `PE_create_console()` 无条件进图形模式——只画苹果标志和进度条（本机内核启动 5）。UniXNU 的 macOS 配置为此带了一个补丁 `macos-verbose-text-console.patch`，开关是 **`vc-text=1`**：`PE_create_console()` 改走文字控制台并把每个字符镜像到串口。本机内核启动 6 带 `-v` 启动，一个字都没有。 | 本机内核启动 5/6；xnu-12377.121.6 源码 grep；`profiles/os/macos-27.3-26C5035r/patches/xnu-12377/macos-verbose-text-console.patch` |
| 47 | **macOS arm64 内核找不到根卷时不会打 `Still waiting for root device`，也不会自己重启**（本机内核启动 7，2026-12-31）：`IOFindBSDRoot` 先打印
它在等的匹配字典 `Waiting on <dict …>`（本机：`IOMedia` + `UUID = 84581E99-85BE-4957-AC53-2947E887B3E4`，即 macOS 系统卷），等
`ROOTDEVICETIMEOUT` 60 秒；超时后的 `Still waiting for root device` 只在非 macOS arm64 目标上编译，macOS arm64 改调
`IOSetRecoveryBoot(BSD_BOOTFAIL_MEDIA_MISSING, …, true)`：往 NVRAM 写 `boot-picker-bringup-reason = missing-boot-media`（面板上
`[Subsystem: nvram] [Event: write] … size 18`），再等 `IONVRAM` 资源、写 `boot-command = recover-system`，最后 `About to reboot into Recovery!` + 故意 panic。
本机停在 `IONVRAMV3Handler.cpp:serializeVariables:633 - No nvram controller` 之后（多半卡在等 `IONVRAM` 资源），既不 panic 也不 autoreset。
**读屏要点**：看到 `Waiting on <dict …>` 就知道内核在等哪个设备；这种状态一律手动回 fastboot（长按电源 10–15 秒，音量下 + 电源）。
拍照拍**下 / 中 / 上三段**并留重叠；照片转了 180° 就先 `sips -r 180` 转正再读，最后一行放大 2 倍确认（本机第一眼把 `IOMedia` 和 UUID 都读错了）。 | 本机内核启动 7；xnu-12377 `iokit/bsddev/IOKitBSDInit.cpp`（`IOFindBSDRoot` 972–999 行、`IOSetRecoveryBoot` 647 行起） |
| 48 | **本机下载：GitHub 系必须走代理，Homebrew 大包走国内镜像；brew 的 llvm/lld 不要放进 PATH**：这台 Mac 的系统代理是 Clash Verge `127.0.0.1:7897`，
但 `brew` / `gh` / `git` / `curl` 不继承系统代理——直连 Actions 产物存储是 0 B / 60 秒，直连 ghcr.io 的 llvm bottle（422 MB）也只有 184 KiB/s；
命令前加 `HTTPS_PROXY=http://127.0.0.1:7897 HTTP_PROXY=http://127.0.0.1:7897 ALL_PROXY=socks5://127.0.0.1:7897` 后约 0.3 MB/s
（`gh run download` 仍会 EOF，改用 curl `-C -` 断点续传）；brew 公式用 `HOMEBREW_BOTTLE_DOMAIN=https://mirrors.tuna.tsinghua.edu.cn/homebrew-bottles`
（有 `arm64_golden_gate` 的包，约 2 MB/s，llvm + lld 1 分半装完；USTC 镜像对这个 tag 是 403）。Apple CDN（IPSW）直连就快，不走代理。
装好的 `/opt/homebrew/opt/llvm/bin` **不要加进 PATH**：CI 的内核构建用 Xcode 的 clang，brew llvm 在 PATH 上会让本机内核和 CI 不再可比；
UniXNU 的 `util.tool()` 在 PATH 上找不到时会自己去 `/opt/homebrew/opt/llvm/bin`、`/opt/homebrew/opt/lld/bin` 找，载荷步骤的入口探针
（`llvm-nm`、`ld.lld`、`llvm-objcopy`、`llvm-size`、`llvm-readelf`）靠这个过。 | 本机 2026-12-31；`UniXNU/scripts/unixnu/util.py`（`EXTRA_BIN`） |
| 49 | **21 Note 的分区分在 6 个 UFS LUN 上，`userdata` 是 LUN0 的最后一项；改 LUN0 的 GPT 碰不到启动链**：Flyme 下 `ls -l /dev/block/bootdevice/by-name/`
（shell 用户就能读，不需要 root）给出映射——`sda`=LUN0：ssd、persist、misc、…、super(18)、metadata(21)、rawdump(22)、userdata(23)；`sdb`/`sdc`=xbl_a/b；
`sde`=LUN4：uefi、aop、tz、hyp、modem、abl、boot、recovery、vendor_boot、init_boot、dtbo、vbmeta…78 个。所以最坏情况（LUN0 主 GPT 写坏）Flyme 起不来，
但 ABL / fastboot 还在，备份 GPT 可写回。`/sys/block/*/size`、`/proc/partitions` 对 shell 用户是 Permission denied，LBA 偏移和原始 GPT 要 root 才能读。
Flyme 的 /data 是 f2fs + 元数据加密（挂 dm-57），内核 5.15.119——**没有 `F2FS_IOC_RESIZE_FS`**（主线 6.6 才有），UniXNU 的
`scripts/dual_sys/partition.py` 无损缩小在这台机器上走不通。 | 本机 2026-12-31 15:34，Flyme 下 adb 只读采集；`docs/evidence/e6-stage3-layout-2026-12-31.txt` |
| 50 | **魅族 21 Note 的 TWRP 镜像不含内核：recovery 模式用当前槽 `boot` 分区里的内核**。ROM乐园的 `twrp_Meizu21Note.img` 是 Android boot image v4，
`kernel_size = 0`、ramdisk 约 48 MiB（lz4）。在槽 a 上配 Flyme 的内核没问题；在槽 b 上 `boot_b` 是本移植的 UEFI，TWRP 起不来。要在槽 b 用它，
`boot_b` 得临时放回 Flyme 原厂 boot.img（从 Flyme 官方完整包的 payload.bin 提取）。包里另有 `misc.bin`（`boot-recovery` 命令块，要写 `misc`——
红线分区，不要用；ABL 的 fastboot 菜单本身能选 recovery mode）。离线拆包：ramdisk 是 `02 21 4c 18` 开头、后面直接跟「压缩块长度 + LZ4 块」
（没有标准 legacy 格式的块大小字段），lz4 命令行不认，要用 python-lz4 的 `block.decompress(…, uncompressed_size=8 MiB)` 逐块解。 |
本机 2026-12-31 15:40；`docs/evidence/e6-stage3-layout-2026-12-31.txt` |
| 51 | **Flyme 官方完整包是 SignApk 签名的 A/B OTA zip（`MEIZU21NOTE_IMAGE.zip`，6.99 GB）：macOS 归档实用工具报「格式不正确」打不开，
`tar -xvf`（bsdtar）能解。** 里面是 payload.bin（版本 2，36 个分区），要用 payload-dumper-go 之类提取；每个启动链镜像都是带 AVB 哈希脚注的
整分区镜像（文件大小 = 分区大小）。boot 和 recovery 是**链式 vbmeta**分区：镜像脚注里的 vbmeta 用魅族自己的密钥签，顶层 vbmeta.img 只放
公钥；hash descriptor 的布局是 image_size(8) + 算法(32) + 长度(16) + 保留(60) + 名字 + 盐 + 摘要，摘要 = sha256(盐 + 镜像前 image_size
字节)。**原厂 recovery.img 同样 kernel_size = 0**：recovery 永远用当前槽 boot 里的内核。ramdisk 的 lz4 流是 `02 21 4c 18` 后直接跟
「压缩长度 + LZ4 块」（和 TWRP 一样，见第 50 条）。 | 本机 2026-12-31 16:21；`docs/evidence/e7-flyme-package-2026-12-31.txt` |
