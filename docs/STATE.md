# 状态 — Meizu21Note2MacOS

> 每次构建、每次真机启动后更新本页。状态只升到证据支持的那一级（`AGENTS.md` 规则 5）。

**当前：阶段 2 五轮刷写、七次内核启动已做（2026-12-31 08:52–14:57）。第 1 轮后加载器以 `Bad Buffer Size` 拒绝（`board.toml` 漏了
`packed_data_ramdisk = true`，已修）；第 2 轮后内核跑起来，停在次核上线的 DEVELOPMENT 断言（sheng 的 `sheng_sigp_recover` 与 Apple 的
`SIGPdisabled` 断言之间的竞态；板级补丁 `zzzzz-m2468-sigp-recovered-assert.patch`，链上第 184 个）；第 3 轮（11:42，内核启动 5，CI run
52892694158）**内核越过断言、起 IOKit、画出 macOS 开机画面（白苹果 + 进度条），进度条停在约 1/3 等根设备**；第 4 轮（13:54，启动 6，带
`-v`）一样，`-v` 对本内核无效；第 5 轮（14:51，内核启动 7，CI run 52913845021，`vc-text=1`）**内核文字上屏：启动过程全部正常，最后一行
内核日志是 `Waiting on <dict … IOMedia … UUID 84581E99-85BE-4957-AC53-2947E887B3E4>`——内核在等 macOS 系统卷（`IOFindBSDRoot`）；60 秒超时后
走进 Recovery 的路径、停在 NVRAM 那一步不动（macOS arm64 内核里没有 `Still waiting for root device`，也不会 autoreset，要手动回 fastboot）。**
卡点就是阶段 3 存储：路线 A（从 userdata 划分区，`RISK.md` 第 1 条），先做可行性研究，每次写 GPT/userdata 单独确认。
**引导程序已由机主解锁**（2026-12-30，第三方途径），每次写之前都复核 `fastboot getvar unlocked` = `yes`。Flyme 在槽 a。
第 5 轮后已回槽 a（15:33），Flyme 正常（15:34:01 开机完成）；槽 b 的 retry-count 6。仓库 secret `UNIXNU_UNIQUE_CHIP_ID` 已设（本机 chipid 的 SHA-256 前 8 位，数值不在任何文件里）。
**本地编译已跑通**（Xcode 27.3 + brew llvm/lld 23.1.8；首轮内核 + 预链接约 2 分钟，之后内核 + 载荷 69 秒；产物按核对 CI 的同一套步骤验过：
内核参数、Data 种子（`8584cd3a…`）逐字节相同，`check-adt.py` 通过，符号名与 CI 只差 `_OUTLINED_FUNCTION_N` 的编号，体积差 48 KiB 来自
Xcode 27.3 对 26.6）。以后的内核改动先本地出镜像，CI 留作对照。
**Flyme 官方完整包已拆开**（2026-12-31 16:21；12.7.0.0A，与机上是同一版本；`docs/evidence/e7-flyme-package-2026-12-31.txt`）：
原厂 boot.img（96 MiB）、recovery.img（100 MiB）等 7 个启动链镜像提取并逐个核对。槽 b 起 TWRP 所需的两样东西——原厂 boot.img 和
TWRP 镜像——都在手里，下一步逐条确认上手机。

仓库：<https://github.com/CathyOnMoon/Meizu21Note2MacOS>（本仓库，topic `unixnu`）、
<https://github.com/CathyOnMoon/uefi-m2468>（固件，`UniXNU/uefi-sheng` 的 fork，默认分支 `m2468`）。

## 三次启动一路解决的问题

| 启动 | 镜像 / 固件 | 走到哪 | 停在哪 | 处理 |
|---|---|---|---|---|
| 1（20:02） | run 52681280841 / `0ae400d` | SEC、DXE 核心、屏幕出字 | `PmicDxeLa` → `SPMIDxe` 同步异常（`0xC46BD840`），死循环 | 去掉 `PmicDxeLa`（`7d93e91`） |
| 2（20:50） | run 52751123951 / `7d93e91` | 启动顺序表 83 项全部跑完 | 调试探针 `SpmiResetDxe` 读 SPMI 通道寄存器 `0xC500008` → **external abort**，死循环 | 去掉 `SpmiResetDxe`（`b20169d`） |
| 3（21:22） | run 52757654611 / `b20169d` | **全部驱动 → BDS → UniXNU 菜单** | 无异常。倒计时后「Return to firmware」→ `Failed to Find an Operating System!`（正常收尾） | ✅ 固件里程碑 |

- **根因已实锤**：21 Note 的 ABL 交接时没有配置 SPMI 总线。leluo123 `04_突破报告` 记录的是同一现象；启动 2 的探针
  更直接——SPMI 核心寄存器能读，通道区域一读就中止（ESR 0x96000010）。魅族 20 同一组驱动开着 `PmicDxeLa` 能启动，差别在 ABL。
  在固件自己把 arbiter 配好之前，任何碰 SPMI 通道区的驱动都不能进固件。
- **代价**：UEFI 里没有任何 PMIC 协议。`ButtonsDxe` 的 DEPEX 需要其中两个（镜像分析：`4BC5C6D7…`、`9BA45B66…` 只有 `PmicDxeLa` 安装），
  所以它**根本不会被调度**——启动 3 的 `[Bds] Connect ConIn failed – Not Found!!!` 就是这个结果。而且它的按键本来就是从 PMIC SDAM
  经 SPMI 读的，绕不开那条没配置的总线。菜单现在只能靠倒计时进默认项。
- **启动 3 屏幕上的内容**：`UniXNU version 0.1.0`、`built-in configuration`、4 个动作项（Return to firmware / Restart / Power off / Tools）、
  粉字 `no boot entry found`、`Booting Return to firmware in 10 s`。没有载荷是因为 `rawdump` 上还没放东西——属于预期。
  倒计时走完回到固件，BDS 没有可启动的系统，画 `Failed to Find an Operating System!`，10 秒后关机。
- **对手机无害**：固件只跑在 RAM 里、不写闪存（FD 没有可写变量区）；它没有温度管理，所以每次测试控制在 3 分钟内、
  人守着，到时由你长按电源结束。三次测试都在 3 分钟内结束，没有发热。

## 已完成

| 项 | 状态 | 证据 |
|---|---|---|
| 设备仓库（UniXNU schema 2） | 文件齐全 | `unixnu defconfig` / `status` / `tree` 通过；`porting-record.py check` 本地与 CI 各通过 |
| 板级配置 `board.toml` | 已填完，`example = false` | 7 个组件、126 条有序补丁；arm64e / SM8550 / macOS 27.3（26C5035r）；载荷卷按实测 256 MiB |
| 固件板级包 `uefi-m2468` | `b20169d` | `Platforms/Meizu/m2468Pkg/`、`Resources/Configs/m2468.toml`；与魅族 20 的 m2381Pkg 逐行对比；`Binaries` 钉 `036ba9f7`；`7d93e91` 去掉 `PmicDxeLa`，`b20169d` 去掉 `SpmiResetDxe` |
| CI 固件档 | ✅ 三轮通过 | 启动 1 [run 52681280841](https://github.com/CathyOnMoon/Meizu21Note2MacOS/actions/runs/52681280841)；启动 2 [run 52751123951](https://github.com/CathyOnMoon/Meizu21Note2MacOS/actions/runs/52751123951)；启动 3 [run 52757654611](https://github.com/CathyOnMoon/Meizu21Note2MacOS/actions/runs/52757654611)（2 分 53 秒） |
| 启动 3 的镜像 | `boot.img` 1,232,896 字节 | sha256 `aed1970a…`；FD sha256 `2dac9ce6…`；108 个模块（`PmicDxe`、`SpmiResetDxe` 都不在，`scripts/check-images.py`）。本地副本 `~/Projects/m2468/images/firmware-run5/` |
| **E1 / E1b 只读采集** | ✅ 2026-12-30 | `docs/HARDWARE.md`「存储分区」「引导程序状态」；脱敏副本 `docs/evidence/e1-…`、`e1b-…` |
| **E3 `fastboot boot`** | ✅ 2026-12-30 | 下载 OKAY，`Booting` → `unknown command`：本机 ABL 裁掉了 CmdBoot |
| **E2 备份** | ✅ 内部存储 | 40 GB / 约 5.8 万文件拉到 `~/Projects/m2468/backup/sdcard-2026-12-30/`（`Android/data` 8 个包因不可读缓存文件部分缺）；Flyme 自带备份与应用数据由机主自己做 |
| **E4 启动 1** | ✅ 到 DXE 核心 | 固件被 ABL 启动、屏幕出调试文字；崩在 `PmicDxeLa`；`docs/evidence/e4-boot1-…` |
| **E4 启动 2** | ✅ 驱动启动顺序表跑完 | 无异常跑完 83 项；停在调试探针的外部中止；`docs/evidence/e4-boot2-…` |
| **E4 启动 3** | ✅ **UniXNU 菜单显示** | 全部驱动、BDS、GOP 控制台、UniXNU 应用都跑通；`docs/evidence/e4-boot3-2026-12-30.txt` + 4 张裁剪照片；固件领域 **device-verified** |
| **内核档 CI** | ✅ 第 15 次执行通过 | [run 52913845021](https://github.com/CathyOnMoon/Meizu21Note2MacOS/actions/runs/52913845021)（15 分 0 秒；revision `bf47988`，`vc-text=1`）；第 14 次 [run 52899831032](https://github.com/CathyOnMoon/Meizu21Note2MacOS/actions/runs/52899831032)（13 分 39 秒，images 11 分 20 秒；revision `158a2bb`）；第 13 次 [run 52892694158](https://github.com/CathyOnMoon/Meizu21Note2MacOS/actions/runs/52892694158)（13 分 12 秒，其中 images 步骤 10 分 42 秒；revision `b8120dd`，含板级补丁 184）；第 12 次派发（52890486577）排队 15 分钟被 GitHub 放弃、0 步执行，由轮询脚本重新派发；第 11 次 [run 52879445619](https://github.com/CathyOnMoon/Meizu21Note2MacOS/actions/runs/52879445619) 是第 2 轮上机的镜像；第 10 次 [run 52801980351](https://github.com/CathyOnMoon/Meizu21Note2MacOS/actions/runs/52801980351) 是第 1 轮的；前 9 次各停在哪、怎么修的见「未验证」第 5 条的表 |
| **阶段 2 镜像（第 2 轮用）** | `esp.img` 268,435,456 字节（= `rawdump` 的 256 MiB），run 52879445619 | sha256 `291d63f8…`；`boot.img` 1,232,896 字节 sha256 `88a8e584…`（108 个模块，与启动 3 的镜像同一份清单，`scripts/check-images.py` 通过；不刷）；`kernel.macho` 142,721,024 字节 sha256 `501f9962…`。与第 1 轮上机的 run 52801980351（`esp.img` `9415073e…`）唯一的预期差别是卷内设备树：`/chosen/memory-map` 由 `RAMDisk` 变成 `PackedRAMDisk`；Data 种子走缓存，逐字节相同（`8584cd3a…`）。载荷卷内容用 mtools 核对：`EFI/UniXNU/unixnu.toml`（条目「macOS 27.3 (Meizu 21 Note)」，倒计时 5 秒）+ `Payloads/kernel.macho`（打完入口探针、重新封印后 sha256 `59b0a055…`）、`kernel.macho.adt`、`kernel.macho.trustcache`、`kernel.macho.gpuaddon`、`scratch-data.img`。本地副本 `~/Projects/m2468/images/kernel-run-52801980351/`（含首次安装的 Data 种子） |
| **阶段 2 刷写（第 1 轮）** | ✅ 2026-12-31 08:52 | 只写 `rawdump`（`esp.img` 268,435,456 字节 = 分区 256 MiB，Sending 6.194 s / Writing 0.173 s OKAY），`boot_b` 没动；逐条确认：flash → `--set-active=b` → reboot；两次启动测试都在 3 分钟左右由机主结束回 fastboot；09:16 `--set-active=a` + reboot |
| **内核启动 1 / 2** | ✅ **UEFI 读到 `rawdump`、菜单列出内核条目** | 启动 1（08:53:30，机主口述）、启动 2（09:01:18，33 秒录像逐帧）：菜单 `config: \EFI\UniXNU\unixnu.toml`，条目「macOS 27.3 (Meizu 21 Note) xnu」，倒计时 5 秒自动进入，日志显示内核文件打开、读取全部 Success，然后菜单重绘停在 `'…' returned: Bad Buffer Size`（倒计时停止，不循环）。没有阶段色条：内核没跑。`docs/evidence/e5-kernel-boot1-2026-12-31.txt` + 2 张裁剪帧 |
| **内核启动 3 / 4**（第 2 轮，10:10 / 10:20） | ✅ **内核跑起来了**（启动 4） | 启动 3 停在固件 DXE 调度的 `DALTLMM.efi` 之后（偶发：同一份 `boot_b` 其它 4 次都到了菜单，且这时还没读 `rawdump`）；启动 4：菜单 → 倒计时 → `NBOOT: hand-off to the kernel` → `Exiting boot services` → 内核自己的文字和恐慌屏：`cpu_common.c:946 Assertion failed: getCpuDatap()->cpu_signal == SIGPdisabled (0x8 == 0x80000000)`。符号化：`processor_start_thread → processor_cpu_reinit → assert_ml_cpu_signal_is_enabled(false)`，即次核上线时。`docs/evidence/e5-kernel-boot4-2026-12-31.txt` |
| **阶段 2 镜像（第 3 轮用）** | `esp.img` 268,435,456 字节（= `rawdump` 的 256 MiB），run 52892694158 | sha256 `a8482402…`；`kernel.macho` 142,721,024 字节 sha256 `3418c9bf…`（卷内副本 `4639256f…` = 封印记录）；`boot.img` 1,232,896 字节 sha256 `8f8f98c5…`（108 个模块，与启动 3 的镜像同一份清单；不刷）。与第 2 轮镜像唯一的源码差别是板级补丁 184：`nm` 里 `_sheng_sigp_recovered_mask` 在 `0xfffffff00c93ca08`，`_assert_ml_cpu_signal_is_enabled` 由 `0xbcaecb0` 移到 `0xbcaecec`，文件大小不变。设备树（`PackedRAMDisk` / `TrustCache` / `GpuAddon`，窗口 6144 MiB）、Data 种子（`8584cd3a…`）、内核参数都与第 2 轮相同；`check-adt.py` 重放 157.0 MiB。本地副本 `~/Projects/m2468/images/kernel-run-52892694158/` |
| **阶段 2 刷写（第 3 轮）+ 内核启动 5**（11:41–11:49） | ✅ **内核画出 macOS 开机画面，停在约 1/3 等根设备** | 逐条确认：`fastboot flash rawdump esp.img`（Sending 6.054 s / Writing 0.165 s OKAY）→ `fastboot reboot`（槽 b 已是当前槽，不需要 `--set-active`）。启动 5：菜单 → 倒计时 → 加载器交接文字（`kernel va 0xFFFFFFF007004000 pa 0x8C1004000`、`entry pa 0x8C5CBB490`、`args pa 0x8C9820000`、窗口 `0x180000000`）→ 黑底白苹果 + 进度条，停在约 1/3，没有文字、没有 panic、没有 autoreset。板级补丁生效：`cpu_common.c:946` 的断言没再出现。机主长按电源关机、音量下 + 电源回 fastboot（11:49:26；槽 b retry-count 5 → 4，槽 a 不变）。`docs/evidence/e5-kernel-boot5-2026-12-31.txt` |
| **阶段 2 刷写（第 4 轮）+ 内核启动 6**（13:53–13:59） | ✅ 与启动 5 相同（进度条等根设备），无文字 | 逐条确认：`fastboot flash rawdump esp.img`（Sending 6.05 s / Writing 0.16 s OKAY）→ `fastboot reboot`（13:54:32）。机主确认：下方有进度条、右下角有三个标记方块（和启动 5 一样），只是**没有文字**；照片只拍了上半屏（加载器交接文字还在）。`-v` 对本内核无效（XNU 不解析；真正的开关是 UniXNU macOS 配置补丁的 `vc-text=1`）。中途手机重启过一次，机主 13:59:52 回 fastboot；槽 b retry-count 4 → 2。`docs/evidence/e5-kernel-boot6-2026-12-31.txt` |
| **阶段 2 镜像（第 5 轮用）** | `esp.img` 268,435,456 字节（= `rawdump` 的 256 MiB），run 52913845021 | sha256 `9ef3e730…`；卷内 `kernel.macho` 142,721,024 字节 sha256 `2e0f9fdf…`（封印记录；构件里的 `7255ae1a…` 是打入口探针、重新封印之前的副本）；`boot.img` 1,232,896 字节 sha256 `c1507ed8…`（不刷）。与第 4 轮镜像唯一的差别是内核参数 `-v` → `vc-text=1`；设备树、Data 种子（`8584cd3a…`）相同。本地副本 `~/Projects/m2468/images/kernel-run-52913845021/` |
| **阶段 2 刷写（第 5 轮）+ 内核启动 7**（14:50–14:57） | ✅ **内核日志上屏：内核在等 macOS 系统卷** | 逐条确认：`fastboot --set-active=b`（14:50:06，槽 b retry-count 2 → 7）→ `fastboot flash rawdump esp.img`（Sending 6.05 s / Writing 0.16 s OKAY）→ `fastboot reboot`（14:51:12）。机主 14:55:28 拍了三张（下 / 中 / 上三段；照片转了 180°，原图转正后逐行转录）：策略加载、4 个信任缓存模块、AppleCredentialManager 启动、APFS 模块加载、`Apple System Policy (RSP)`，最后一行内核日志 `Waiting on <dict … IOMedia … UUID 84581E99-85BE-4957-AC53-2947E887B3E4>`，随后三行 nvram 事件（`boot-picker-bringup-reason`，18 字节 = `missing-boot-media`）和 `IONVRAMV3Handler.cpp:serializeVariables:633 - No nvram controller`，没有 panic。机主回 fastboot 14:57:24；槽 b retry-count 7 → 6。`docs/evidence/e5-kernel-boot7-2026-12-31.txt` |
| **本地编译** | ✅ 2026-12-31 15:10 | Xcode 27.3（`DEVELOPER_DIR`，不用 sudo）+ venv 3.12 + rust + bison + brew llvm/lld 23.1.8（不放进 PATH：UniXNU 的 `util.tool()` 会到 `/opt/homebrew/opt/llvm/bin` 找，内核因此和 CI 一样用 Xcode 的 clang）。`unixnu build kernel payload`：增量 69 秒；`payload.img` sha256 `9e954d77…`（256 MiB），卷内内核 142,671,872 字节 sha256 `62458003…`（封印记录）；核对同 CI（见上） |
| 回槽 a | ✅ 五次（第 2、3、4 轮后机主选择先留在槽 b） | 每次都 `--set-active=a` + `reboot`，经机主确认；四次 Flyme 都正常启动（adb `sys.boot_completed=1`、槽 `_a`；第四次 09:16 重启，约 4 分半后 adb 回来，比前几次慢——切槽后的第一次开机）。第 3、4 轮后手机停在 fastboot / 槽 b 等下一轮；第五次 15:33（第 5 轮后，为了用 adb 做阶段 3 的只读采集），26 秒开机完成 |
| **阶段 3 可行性采集（只读）** | ✅ 2026-12-31 15:34–15:50 | Flyme 下 adb 读 by-name 链接：6 个 LUN 各一张 GPT，`userdata` 是 LUN0 最后一项，启动链全在 LUN1/2/4；/data = f2fs + 元数据加密，内核 5.15.119（没有 f2fs 在线缩小）；TWRP 镜像离线拆包：m2468 专用、带 sgdisk、adb 即 root、不含内核。`docs/evidence/e6-stage3-layout-2026-12-31.txt` |
| **根卷镜像（阶段 3）** | ✅ 本地构建 2026-12-31 15:48–15:59 | `unixnu build userdata`（IPSW 三个组件经 Apple CDN 下载约 13.3 GB，25 MB/s；`.dmg.aea` 用 `ipsw fw aea --key` + 系统 `/usr/bin/aea` 解密；`hdiutil` 只读挂载后逐字节拷贝）：`UniXNU/out/m2468/…/userdata/userdata-root.img` 17,466,130,432 字节（16.27 GiB），sha256 `221d18c7…`；窗口 OS 14,493,417,472 字节 @1 MiB、SystemOS 2,917,138,432 字节 @0x35ff00000、App 54,525,952 字节 @0x40dd00000；`userdata-root.json` 记录各窗口哈希。还没刷，分区还不存在；几何用的是临时值（64 GiB / 4096 字节块） |
| **Flyme 官方完整包拆解（阶段 3 准备）** | ✅ 2026-12-31 16:00–16:21 | 机主下载的 `MEIZU21NOTE_IMAGE.zip`（6.99 GB，SignApk 签名的 A/B OTA 包，
与机上是同一版本 12.7.0.0A / 1764665171）；系统归档实用工具打不开，`tar -xvf` 解到 `~/Projects/m2468/flyme-pkg/`；payload.bin 哈希核对通过，
payload-dumper-go 2.1.0 提取 7 个启动链镜像：boot.img = boot 分区大小（96 MiB，v4，内核 5.15.119 与机上运行的完全一致，无 ramdisk）、
recovery.img = recovery 分区大小（100 MiB，**原厂 recovery 同样不含内核**）、init_boot / vendor_boot / dtbo / vbmeta / vbmeta_system；
每个镜像的 AVB 哈希脚注都自己验过。boot 和 recovery 是链式 vbmeta 分区：原厂 boot.img 放到 boot_b 校验照常通过，TWRP 的 vbmeta 没签名、
校验会报错，但解锁的引导程序照常启动（前五轮刷进 boot_b 的 UEFI 也是这样）。镜像不入仓库 |


## 真机实测的 ABL 行为（21 Note，本机）

- `fastboot boot` → `unknown command`（E3）。
- 刷某个槽的 `boot_<槽>` → 该槽元数据复位：`unbootable:no`、`successful:no`、`retry-count:7`。槽 b 原先的
  `unbootable:yes` 就是刷 `boot_b` 时清掉的（E4）。
- `--set-active=<槽>` → 目标槽元数据同样复位，ABL 会启动它（E4：槽 b 被启动了三次，boot.img 的 v4 头、
  gzip 内核字段、5 字节 ramdisk 都被接受）。
- 重试计数：启动 1、2 各是一次失败启动 + 一次组合键进 fastboot = 7 → 5；启动 3（固件自己走到了「找不到系统」）7 → 6。再刷一次复位回 7。
  内核启动两次（固件 → 菜单 → DarwinBoot 拒绝 → 菜单停住，机主组合键回 fastboot）：`--set-active=b` 后 7 → 6 → 5。
- `fastboot flash rawdump`（256 MiB）之后槽 a 的元数据不变：刷前 `successful:a yes / retry-count 6`，刷完、切槽、启动一次之后的 08:56 读到同样的值。刷后没有单独读槽 b（紧接着 `--set-active=b` 把它复位成 7），所以「刷 rawdump 不动槽 b 元数据」没有直接证据，只是与 `flash boot_b` 复位的是**被刷那个槽**这一点一致。
- 回到槽 a 后，槽 a 也变成 `successful:no`、`retry-count:7`——Flyme 完整启动一次后系统会重新标记（启动 2 之前
  `getvar` 已读到 `successful:a: yes`）。**所以回槽 a 之后要让手机正常开一次机，不要马上断电。**
- 组合键（音量下 + 电源）进 fastboot 在固件死循环后可用（E4 实测三次）。

## 读屏幕日志

屏幕日志是一个**环**：Silicium 的 `FrameBufferSerialPortLib` 写满一屏后回到顶部覆盖最旧的行，新旧行之间留一个空行。
读照片：先从空行下面读到底边（旧），再从顶边读到空行（新）。一屏约 115 行 × 70 列。拍照要分上下两张、稍微重叠。
启动 3 起菜单会盖住整块屏幕，只留下最下面 8 行串口日志（页脚）——成功的启动拍菜单和页脚就够了，前面的驱动调度日志已经被环覆盖，
要看那一段得在菜单出现前连拍。

## 未验证 / 未知（按重要程度）

1. ~~**UEFI 能否读到 `rawdump`**~~ ✅ 已验证（2026-12-31 内核启动 1 / 2）：`UFSDxe` → `PartitionDxe` → `Fat` 读到 `rawdump` 上的 FAT 卷，菜单来自卷内的 `unixnu.toml`，内核文件被完整读出（FsImpl 的 Open / Read 全部 Success）。
2. **菜单按键输入**：`[Bds] Connect ConIn failed – Not Found!!!`，音量键现在不能选菜单项。前提是固件自己把 SPMI arbiter 配好（之后 `PmicDxeLa`、`ButtonsDxe` 才能回来），或者走 OTG 键盘（`UsbKbDxe` 在固件里）。
3. **ABL 的另两条仍是魅族 20 结论**：83.5 MiB gunzip 上限、retry-count 归零自动回 fastboot（本机只测到 7 → 5 / 7 → 6 / 内核启动两次 7 → 5）。
4. **UEFI 内存图**：沿用魅族 20；21 Note 运行时设备树里没有 ADSP MHI / Global Sync / TZ Stat 三块 no-map 区，待核对。
5. **内核能不能起来**（镜像只到 host-verified）。第一次启动回答了两问：UEFI 读到了 `rawdump`（第 1 条）；DarwinBoot 把 136 MiB 的内核**读进了内存，但在窗口检查处拒绝**。
   `DarwinBoot.c` 返回 `EFI_BAD_BUFFER_SIZE` 的四条路径里，命中的是 `used > window − 32 MiB`：设备树 `/chosen/memory-map` 写的是
   `RAMDisk`（整体展开），而 Data 种子是 `DBRDISK1` 打包格式（逻辑 32 GiB、实际 21 MiB），加载器按 32 GiB 算——used 32,904.9 MiB 对窗口 6144 MiB。
   写成 `PackedRAMDisk` 时同一算法得 used 157.0 MiB。原因：`board.toml [payload.adt]` 漏了 `packed_data_ramdisk = true`（参考板都有；阶段 B 建仓库时的遗漏）。
   已修；`check-adt.py` 现在重放加载器的 memory-map 与窗口规则，拿手机上跑的那份 `board.toml` 跑就报出这条原因。
   **第 2 轮（内核启动 4，10:20）已回答：DarwinBoot 把内核装进内存并跳转成功，内核跑到次核上线。** 停在 Apple 的 DEVELOPMENT 断言：新核的 `cpu_signal` 是 `SIGPast`(0x8) 且 `SIGPdisabled` 已被清——是设备补丁序列里 sheng 的 `sheng_sigp_recover()` 替它清的（别的核在新核 `cpu_machine_init` 之后那几条指令的窗口里给它发了 IPI）。功能上无害，但开发版内核会停。修法：板级补丁 `patches/xnu-12377/zzzzz-m2468-sigp-recovered-assert.patch`（恢复时记位，断言放行被恢复的核；`check-xnu-patches.py` 184 个全部可打）。
   **第 3 轮（内核启动 5，11:42）已回答：补丁生效，内核越过次核上线、起 IOKit、在加载器留下的帧缓冲上画出 macOS 开机画面（白苹果 + 进度条）；进度条停在约 1/3 不动——内核在等根设备，没有 panic、没有 autoreset。** 这份构建没有 Data 种子的消费者（组件表里没有 RamBlock，defconfig 没有 `CONFIG_XNU_NATIVE_RAM_BLOCK` / `CONFIG_XNU_OWNER_DATA_MOUNT`），加载器拷进窗口的 21 MiB 种子没人读。还没回答的：内核具体停在哪一行（没带 `-v`，非 panic 状态下屏幕不打字）、接上根卷后能走多远。固件和内核都没有温度管理，照旧 ≤ 3 分钟、人守着。
   **第 5 轮（内核启动 7，14:51）已回答：`vc-text=1` 下内核文字上屏，内核停在 `IOFindBSDRoot`，等 UUID 为 `84581E99-85BE-4957-AC53-2947E887B3E4`
   的 `IOMedia`（macOS 系统卷）；等不到时 60 秒后走 `IOSetRecoveryBoot`（macOS arm64 内核里 `Still waiting for root device` 被编译掉），
   在 NVRAM 那一步停住，不 panic、不 autoreset。** 还没回答的：接上根卷后能走多远。
   另：内核启动 3 停在固件 DXE 调度 `DALTLMM.efi` 之后（菜单之前、读 `rawdump` 之前），同一份固件其它 5 次都过了——记为偶发；再出现就是确定性问题。

   内核档 CI 的十五次执行（2026-12-30 22:34 – 12-31 14:26）。每次执行 10–25 分钟，另外还要排 runner（排到约 15 分钟会被放弃、重新派发）：

   | 执行 | run | 停在哪 | 处理 |
   |---|---|---|---|
   | 1 | 52763917289 | 配置缺 `trust_components` | `3e59a61` |
   | 2 | 52767163404 | 缺 `CONFIG_XNU_OWNER_DATA_VOLUME_UUID` | `6d0749b`（并开 `BUILD_ARCHIVES`、阶段 2 先关显示） |
   | 3 | 52771114084 | SoC 补丁序列要用 xnu-12377 目录 | `9cc1ae4` |
   | 4 | 52773233015 | 最终链接缺 11 个板级钩子符号 | `735c059` 桩归档 |
   | 5 | 52779890562 | 桩归档自检比较 nm 名字 | `b4ab91e` |
   | 6 | 52782032856 | **XNU 链接通过**；预链接要求板级 bring-up 补丁 | `323c473` 移植 `UniXNU-sheng` 的设备补丁序列 |
   | 7 | 52790965819 | 预链接：`Chained fixup imports are not supported` | `235b7ce` 桩改强定义（`PITFALLS.md` 第 39 条） |
   | 8 | 52795062538 | 最终链接：`sheng_dump_user_backtrace` 重复定义（bring-up 补丁自己定义了它） | `56ad38a` 删掉这条桩（剩 15 个） |
| 9 | 52797598267 | **预链接通过**（136 MiB 的 MH_FILESET 内核，配对完整、无缺项）；载荷步骤生成设备树时失败：`board.toml [adt]` 的表写法不对 | `1931c8f` 修 `[adt]`，加本机预检 `check-adt.py` |
| 10 | 52801980351 | ✅ **通过**：`esp.img`、`boot.img`、`kernel.macho`、`package.manifest.json`（183 条补丁，设备仓库 `d560214`） | 上机后加载器拒绝：设备树 `RAMDisk` |
| 11 | 52879445619 | ✅ **通过**（23 分 35 秒；设备仓库 `9d2ff55`）：卷内设备树改为 `PackedRAMDisk`，其余同上 | 第 2 轮刷 `rawdump` |
| 12 | 52890486577 | 排队 15 分钟被 GitHub 放弃（没有 macOS runner，0 步执行） | 轮询脚本自动重新派发 |
| 13 | 52892694158 | ✅ **通过**（13 分 12 秒；设备仓库 `b8120dd`）：板级补丁 184 链入内核（`nm` 核对） | 第 3 轮刷 `rawdump` |
| 14 | 52899831032 | ✅ **通过**（13 分 39 秒；设备仓库 `158a2bb`）：内核参数加 `-v`（事后证明对本内核无效）；产物下载因 GitHub 存储 TLS 超时拖了一小时 | 第 4 轮刷 `rawdump` |
| 15 | 52913845021 | ✅ **通过**（15 分 0 秒；设备仓库 `bf47988`）：`-v` 换成 `vc-text=1`；产物经本机代理用 curl 断点续传下载 | 第 5 轮刷 `rawdump`；**内核日志上屏** |

   本机有三个几秒钟的预检，派发前先跑（CI 在 images 步骤前也会跑后两个）：`scripts/check-xnu-patches.py`（184 个补丁能否打上）、`scripts/check-board-hooks-link.py`（钩子归档是否零 import）、`scripts/check-adt.py`（载荷的设备树能否生成；`/chosen/memory-map` 是否写了 `PackedRAMDisk`、窗口大小是否合法；带 `--kernel`/`--ramdisk` 时按加载器算法重放 used 对窗口）。
6. **触摸**：主线 Linux 移植里不通（硬件级）。macOS 下大概率靠按键 / USB。
7. **持久存储**：macOS 根卷放哪里未解（`RISK.md` 第 1 条）。

## 下一步

| 步骤 | 谁做 | 内容 |
|---|---|---|
| 阶段 3：拿到 root 读 GPT | 你 + 代理 | 原厂 boot.img 已从机主下载的 Flyme 完整包提取核对（`e7`，`FLASHING.md` 第 6 节）→ 逐条确认：`boot_b` 临时放原厂 boot.img、`recovery_b` 放 TWRP、槽 b 进 recovery → root adb 读六张 GPT（两份头）备份到 Mac、`blockdev --getss`、LBA 顺序 |
| 阶段 3：不动手机先做的 | 代理 | ✅ GPT 拆分工具（`scripts/gpt-dump.py` / `gpt-split.py` / `gpt-write.sh`，合成盘测试通过，`69926d3`）；✅ 根卷镜像（`userdata-root.img` 17,466,130,432 字节 = 16.27 GiB，见「已完成」）；⏳ 内核侧：ShengUfs 组件（含分区名 `userdata` → `unixnu` 的改动）、`VerifiedRoot` / root policies、`CONFIG_XNU_SOURCE_STORAGE`、`XNU_OWNER_BOOT_MANIFEST`、`XNU_OWNER_DATA_MOUNT`、`XNU_NATIVE_RAM_BLOCK` 等选项、内核参数 `native-source-storage=1 native-ufs-root=1`
| 阶段 3：内核侧 + 根卷镜像 | 代理 | 作为一个单元：ShengUfs 与 source storage、root policies、boot manifest、RamBlock、数据卷挂载（`UniXNU-sheng` 的 defconfig 选项），本地编译；根卷镜像（OS 11.4 GB + SystemOS 2.3 GB 下载，`build-userdata-root-image.py`）。之后每次 GPT / userdata 写入单独一轮确认并写明变砖风险 |
| 内核小改（可选） | 代理 | 让「找不到根卷」也自动回 fastboot：在 `IOSetRecoveryBoot` 的 MEDIA_MISSING 路径里接 `autoreset`（本地编译 1–2 分钟）；与第一份存储构建一起决定 |
| 回槽 a | 你 + 代理 | 想用 Flyme 时：逐条确认 `fastboot --set-active=a` → `fastboot reboot`（槽 b retry-count 归零固件也会自动回槽 a，不会变砖） |
| 菜单按键输入 | 代理 | 根因是 SPMI：`ButtonsDxe` 依赖 `PmicDxeLa` 的两个协议，且经 SPMI 读 SDAM 按键。两条路：固件自己配置 SPMI arbiter，或加 USB 键盘路径 |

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
- **2026-12-30** 21:19 启动 3 的镜像编出（run 52757654611）。**E4 启动 3（21:22）**：全部驱动、BDS 跑通，UniXNU 菜单显示。
  21:24 回 fastboot，机主选择先不回槽 a。固件领域升为 **device-verified**；`PITFALLS.md` 第 36、37 条记录收尾画面和按键未接通。
- **2026-12-30** 21:39 回槽 a（机主确认），21:40 Flyme 正常开机。平台种子 secret 设为 chipid 的 SHA-256 前 8 位（本机 chipid 是字母数字串，
  「取末 8 位十六进制」不适用）。内核档第一次编译检查派发（run 52761255242，公开种子）。
- **2026-12-30** 23:05–23:54 内核档第 5、6 次执行（run 52779890562、52782032856）：XNU 第一次完整链接；预链接（XnuPrelink）要求板级 bring-up 补丁，
  于是原样纳入 `UniXNU-sheng` 的 xnu-12377 设备补丁序列（`323c473`），并加入本机预检 `scripts/check-xnu-patches.py`（183 个补丁全部可打）。
- **2026-12-31** 00:23–00:33 第 7 次执行（run 52790965819）：预链接报 `Chained fixup imports are not supported`。根因是桩的 weak 定义——
  内核对钩子是 `weak_import` 引用，ld64 会把绑定到 weak 函数定义的引用留成 import。改为强定义（`235b7ce`），新增本机预检
  `scripts/check-board-hooks-link.py`（强定义 0 个 import，旧的 weak 版本复现出 6 个），CI 在 images 步骤前先跑它。第 8 次派发。
- **2026-12-31** 00:46–00:57 第 8 次执行（run 52795062538）：本机预检在 CI 里通过；最终链接报 `sheng_dump_user_backtrace` 重复定义——
  设备补丁序列的 bring-up 补丁自己在 `osfmk/kern/exception.c` 里定义了它，强定义的桩不能和它共存（这正是新约定的预期行为）。
  删掉这条桩（`56ad38a`，剩 15 个），并把预链接的诊断记录加进日志 artifact。第 9 次派发。
- **2026-12-31** 01:00–01:16 第 9 次执行（run 52797598267）：**预链接通过**——`kernel.macho` 是 136 MiB 的 MH_FILESET 内核，配对完整、无缺项；
  载荷步骤跑完入口探针、加密封印、设备树编译，在生成 ADT 时失败：`[adt.defaults.u32]` 里的 `kern.maxvnodes` 没加引号（TOML 当成子表），
  `[adt.buttons]` 没按类型分表。修正 `board.toml`（`1931c8f`），新增本机预检 `scripts/check-adt.py`（旧 `board.toml` 一秒复现该错误），
  CI 改为「board host checks」一步跑两个预检。第 10 次派发。
- **2026-12-31** 01:24–01:47 第 10 次执行（run 52801980351）**通过**：产物 `esp.img` 268,435,456 字节、`boot.img` 1,232,896 字节、`kernel.macho` 142,721,024 字节，
  SHA256SUMS 全部核对；`scripts/check-images.py` 通过，108 个模块与启动 3 的镜像清单一致（模块清单相同；两份 `boot.img` 的字节为什么不同没有查过——
  2026-12-31 更正：此前写的「只差构建时间戳」没有验证，`SOURCE_DATE_EPOCH` 本来就是钉死的）。用 mtools 核对载荷卷：
  `unixnu.toml` 的条目和内核参数与配置一致，卷内 `kernel.macho` 的 sha256 与 `kernel.macho.crypto-hmac.json` 记录一致，`scratch-data.img` 与
  `installation-seed-macos` 产物逐字节相同（已另存本地）。
- **2026-12-31** 08:48–09:04 **阶段 2 第 1 轮刷写 + 内核启动 1 / 2**：只读复核后逐条确认——`fastboot flash rawdump esp.img`（08:52:43，262144 KB，
  6.4 秒）→ `--set-active=b`（08:53:09）→ `reboot`（08:53:30）。菜单从 `rawdump` 上的卷列出「macOS 27.3 (Meizu 21 Note)」并倒计时进入，
  机主口述「闪过几行日志又重新回到菜单」；08:56 回 fastboot，机主选择先留在槽 b；09:01:18 第二次启动并录像（33 秒），09:04:25 回 fastboot。
  录像逐帧：内核文件打开、读取全部 Success，`handing off 0 stage1 text(s) to loader`，然后菜单重绘停在
  **`'macOS 27.3 (Meizu 21 Note)' returned: Bad Buffer Size`**；没有阶段色条。
- **2026-12-31** 09:05–09:15 定位根因：`DarwinBoot.c` 四条 `EFI_BAD_BUFFER_SIZE` 路径逐条对照镜像——命中的是窗口检查。卷内设备树
  `/chosen/memory-map` 是 `RAMDisk`，而 Data 种子是 `DBRDISK1`（逻辑 32 GiB）；加载器按展开大小算 used 32,904.9 MiB > 6144 − 32 MiB。
  原因是 `board.toml [payload.adt]` 没有 `packed_data_ramdisk = true`（参考板 sheng、fuxi 都有）。修正 `board.toml`；
  `scripts/check-adt.py` 加了 memory-map / 窗口检查和加载器算法重放（`--kernel`、`--ramdisk`）：修后 PASS（used 157.0 MiB），手机上跑的那份配置直接报出原因。
  证据 `docs/evidence/e5-kernel-boot1-2026-12-31.txt` + 2 张裁剪帧。09:16:26 `--set-active=a`（确认），09:16:33 `reboot` 回 Flyme（确认）。
  **下一步：内核档第 11 次执行 → 第二次刷 `rawdump`。**
- **2026-12-31** 09:33–09:56 内核档第 11 次执行（run 52879445619）**通过**：Data 种子走 Actions 缓存（与上次逐字节相同，没有再建一个种子），`esp.img` 268,435,456 字节 sha256 `291d63f8…`，
  SHA256SUMS 全部核对；`check-images.py` 通过，108 个模块与启动 3 一致；mtools 读卷：`unixnu.toml` 不变，卷内 `kernel.macho` 的 sha256 与封印记录一致（`4d3da196…`），
  设备树 `/chosen/memory-map` = `PackedRAMDisk` / `TrustCache` / `GpuAddon`，窗口 6144 MiB；`check-adt.py --kernel … --ramdisk …` 重放 used 157.0 MiB（记录 `22ac63c`）。
- **2026-12-31** 10:07–10:23 **第 2 轮刷写**（逐条确认：flash rawdump 10:08:57 → set-active b 10:09:30 → reboot 10:10:44）。**内核启动 3** 停在固件 DXE 调度
  `DALTLMM.efi` 之后（菜单之前），10:15:43 回 fastboot；同一份固件其它 4 次都过了，判为偶发。再启动一次（确认）：**内核启动 4**（10:20:52）→
  菜单 → 倒计时 → `NBOOT: hand-off to the kernel` → `Exiting boot services` → **内核的文字和恐慌屏**：`cpu_common.c:946 Assertion failed:
  getCpuDatap()->cpu_signal == SIGPdisabled (0x8 == 0x80000000)`。10:23:20 回 fastboot（2 分 28 秒）。
- **2026-12-31** 10:25–10:45 诊断：用 `nm -n` 的符号表对出 `processor_start_thread → processor_cpu_reinit → assert_ml_cpu_signal_is_enabled(false)`，
  对照 xnu-12377.121.6 源码和补丁树：唯一会在核没收 IPI 时清 `SIGPdisabled` 的是 sheng 补丁的 `sheng_sigp_recover()`，别的核在新核
  `cpu_machine_init` 之后的窗口里给它发 `SIGPast` 就会触发，随后新核自己走到 Apple 的 DEVELOPMENT 断言。加板级补丁
  `zzzzz-m2468-sigp-recovered-assert.patch`（184 个补丁全部可打），证据 `docs/evidence/e5-kernel-boot4-2026-12-31.txt`，记录 `0d1d213`。
  **下一步：内核档第 12 次执行 → 第 3 轮刷 `rawdump`。**
- **2026-12-31** 10:59 推送 `b8120dd` 后派发内核档第 12 次执行（run 52890486577）：排队 15 分钟被 GitHub 放弃（0 步执行）；轮询脚本 11:17 重新派发，
  **第 13 次执行（run 52892694158）13 分 12 秒通过**（images 步骤 10 分 42 秒）。11:31–11:38 下载核对：SHA256SUMS 全部 OK；`check-images.py` 通过（108 个模块）；
  卷内设备树 `PackedRAMDisk` / `TrustCache` / `GpuAddon`，窗口 6144 MiB；Data 种子与前两次逐字节相同（`8584cd3a…`）；`check-adt.py` 重放 157.0 MiB；
  `nm`：`_sheng_sigp_recovered_mask` 在 `0xfffffff00c93ca08`——板级补丁已链入内核。`esp.img` sha256 `a8482402…`。
- **2026-12-31** 11:39–11:49 **第 3 轮刷写**（逐条确认：flash rawdump 11:41:54 → reboot 11:42:44；槽 b 已是当前槽，不需要 set-active）。
  **内核启动 5**：菜单 → 倒计时 → 加载器交接文字 → **白苹果 + 进度条，停在约 1/3**；没有文字、没有 panic、没有 autoreset。板级补丁生效
  （`cpu_common.c:946` 的断言没再出现）；内核在等根设备——这份构建没有 Data 种子的消费者（RamBlock / 数据卷挂载），属预期。
  机主长按电源关机、音量下 + 电源回 fastboot（11:49:26；槽 b retry-count 5 → 4，槽 a 不变），选择先留在槽 b。
  证据 `docs/evidence/e5-kernel-boot5-2026-12-31.txt`。同日 11:10–11:26 本地编译环境：brew 工具、rust、源码（`unixnu fetch`）、Data 种子缓存就位，
  `package.sh --dry-run` 通过；Xcode 须为 27.3（macOS 27.3.1 不接受 26.6）。
  **下一步：阶段 3 存储（Data 种子接成根卷）+ `-v` → 重编 → 第 4 轮刷 `rawdump`。**
- **2026-12-31** 12:14 推送 `158a2bb`（`-v`、存储调研、路线 A 记录）；第 14 次执行（run 52899831032）13 分 39 秒通过；产物下载因 Actions 存储 TLS 握手反复超时拖到 13:32，核对全部通过。
  **第 4 轮刷写**（逐条确认：flash rawdump 13:53:48 → reboot 13:54:32）→ **内核启动 6：和启动 5 一样停在进度条，没有文字**（我起初根据只拍了上半屏的照片误判为内核没跑起来，机主描述整屏后更正）。查源码：`-v` 不是 XNU 的参数（osfmk/bsd/iokit/pexpert 都不解析，DarwinBoot 永远报图形控制台），真正的开关是 macOS 配置补丁的 `vc-text=1`。中途重启过一次，13:59:52 回 fastboot，槽 b retry-count 4 → 2。证据 `docs/evidence/e5-kernel-boot6-2026-12-31.txt`。`RISK.md` 第 1 条改写：机主选路线 A（划 userdata），可行性调研：21 Note 有 TWRP、EDL 9008 救砖需工程线 + 专用包。
  **下一步：`vc-text=1` 重编 → `--set-active=b` → 第 5 轮。**
- **2026-12-31** 14:10–14:26 第 15 次执行（run 52913845021，15 分 0 秒）通过：`-v` 换成 `vc-text=1`；产物改走本机代理、curl 断点续传下载（直连
  GitHub 存储死路，见 `PITFALLS.md` 第 48 条）。**第 5 轮刷写**（逐条确认：`--set-active=b` 14:50:06 → flash rawdump 14:50:44 → reboot 14:51:12）→
  **内核启动 7：内核日志上屏**。机主 14:55:28 拍下 / 中 / 上三段（照片转了 180°），原图转正后逐行转录：启动过程全部正常（策略、4 个信任缓存模块、
  AppleCredentialManager、APFS 模块、`Apple System Policy (RSP)`），最后一行内核日志 `Waiting on <dict … IOMedia … UUID 84581E99-85BE-4957-AC53-2947E887B3E4>`
  = `IOFindBSDRoot` 在等 macOS 系统卷；60 秒后 `IOSetRecoveryBoot` 写 `boot-picker-bringup-reason`（18 字节），停在 `No nvram controller`，
  没有 panic、没有 autoreset（macOS arm64 内核里 `Still waiting for root device` 被编译掉）。机主 14:57:24 回 fastboot，槽 b retry-count 7 → 6。
  证据 `docs/evidence/e5-kernel-boot7-2026-12-31.txt`。同日 14:35–15:10 本地编译跑通：Xcode 27.3；brew llvm/lld 直连 ghcr 只有 184 KiB/s，
  改用清华 bottle 镜像 1 分半装完；`unixnu build kernel payload` 增量 69 秒，产物按 CI 同一套步骤核对通过。
  **下一步：阶段 3 存储（路线 A）可行性研究。**
- **2026-12-31** 15:33–15:34 回槽 a（逐条确认：`--set-active=a` → `reboot`），Flyme 26 秒开机完成。15:34–15:50 阶段 3 可行性采集（只读）：
  Flyme 下 adb 读到 6 个 LUN 的 by-name 映射——`userdata` 是 LUN0 最后一项，启动链全在 LUN1/2/4，改 LUN0 碰不到它们；/data 是 f2fs + 元数据加密，
  内核 5.15.119 没有 f2fs 在线缩小，官方工具的无损路线走不通 → 改 GPT + Flyme 恢复出厂；机主下载的 TWRP 离线拆包：m2468 专用、带 sgdisk、
  adb 即 root，但不含内核（要用当前槽 boot 里的内核）→ 在槽 b 跑需要原厂 boot.img，要 Flyme 官方完整包。机主：9008 线和包都没有，暂不准备。
  证据 `docs/evidence/e6-stage3-layout-2026-12-31.txt`。
  15:48–15:59 本地构建根卷镜像：OS / SystemOS / App 三个 `.dmg.aea` 组件下载 13.3 GB（Apple CDN 直连 25 MB/s），解密、挂载、拷贝成
  `userdata-root.img`（16.27 GiB）。`ipsw` 工具 brew 装不上（CLT 检查），改从 GitHub release 直接取二进制放 `~/Projects/m2468/tools/ipsw/`。
  GPT 拆分工具写好并用合成盘测过（`69926d3`）。
  16:00–16:21 机主下载的 Flyme 官方完整包（`MEIZU21NOTE_IMAGE.zip`，6.99 GB，与机上同为 12.7.0.0A / 1764665171）：归档实用工具打不开
  （SignApk 签名的 OTA 包），`tar -xvf` 解开；payload.bin 哈希核对通过；payload-dumper-go 2.1.0 提取 7 个启动链镜像并逐个核对：
  boot.img = boot 分区大小（96 MiB），内核 5.15.119 与机上运行的完全一致；原厂 recovery.img 同样不含内核（recovery 用当前槽 boot 的内核，
  坐实「槽 b 先放回原厂 boot.img」）；每个镜像的 AVB 哈希脚注自己验过。证据 `docs/evidence/e7-flyme-package-2026-12-31.txt`。
  **下一步：逐条确认上手机——boot_b ← 原厂 boot.img、recovery_b ← TWRP、槽 b 进 recovery 读 GPT；内核侧。**
