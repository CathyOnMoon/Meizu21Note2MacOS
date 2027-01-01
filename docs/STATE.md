# 状态 — Meizu21Note2MacOS

> 每次构建、每次真机启动后更新本页。状态只升到证据支持的那一级（`AGENTS.md` 规则 5）。
>
> 新读者/AI 助手：安装与操作顺序看 [AGENT-INSTALL.md](AGENT-INSTALL.md)；常见问答 [FAQ.md](FAQ.md)；坑 [PITFALLS.md](PITFALLS.md)。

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
**阶段 3 仍在可行性验证。E8（2026-12-31 17:00–17:07）只读预检后已正常回到 Flyme 槽 a**。fastboot 界面未见 Recovery 菜单，未找到原始 `recovery_b` 备份。没有刷写或切槽（[记录](evidence/e8-fastboot-readiness-2026-12-31.txt)）。Flyme 12.7.0.0A 完整包的 7 份镜像均符合 OTA 清单；槽 a 的启动元数据摘要也匹配（`docs/evidence/e7-flyme-package-2026-12-31.txt`）。
**2027-01-01 E10：GPT 诊断第一次上机未成功，已回 Flyme 槽 a**。`boot_b` 现为 `b26581a1…`，不是启动 3 的普通固件；**不要再次启动这一版**。日志末行为 `Auto processing of uefipil.cfg failed, Calling target panic`。未见二维码，尚未取得真机 GPT，未确认独立 `unixnu` 目标，不能刷根卷。[E9 主机校验](evidence/e9-gpt-probe-host-2027-01-01.txt) · [E10 现场和回退](evidence/e10-gpt-probe-boot1-2027-01-01.txt)。
**更正**：Linux 5.15.119 已有 F2FS 在线缩容实现，不能据版本号判定必须格式化。~~本机 F2FS 几何、加密映射和缩容仍未验证~~ → E15 已核实几何与映射，只剩真正的缩容调用未验证。`recovery_b`、GPT、`userdata` 仍不在写入白名单。
**2027-01-01 E12：诊断固件第二次上机仍未成功**。修复版 `c4b35993…` 走到了早期入口、六个 LUN 全部识别（位图 63），停在 `V22`——我的严格 GPT 校验拒绝了真机的 LU4 表；停点路径请求关机却变成反复重启，机主用组合键回 fastboot 后已回槽 a。`boot_b` 现为 `c4b35993…`，**切 b 前必须重刷**。[E12](evidence/e12-gpt-probe-boot2-2027-01-01.txt)。
**2027-01-01 E13/E14：改走 TWRP，真机 GPT 备份已完成，手机已回 Flyme 槽 a（12:08:06）**。机主决定按上游 UniXNU 的做法在 TWRP root 里用 `dd`，并批准本轮写 `recovery_a`（TWRP 3.7.1）+ `misc`（8 KiB `boot-recovery` 命令），逐条确认；两次会话后都已刷回原厂 recovery_a 并清零 misc。成果（只在本机）：六盘主备 GPT 规范快照（`gpt-dump.py` 在真机上验证通过，两次会话逐字节一致）、97 个分区原始镜像 2466.8 MiB（LUN 1/2/3/5 整盘 + LUN 0/4 的启动链分区）。V22 的原因是高通 `last_parti` 结束标记，工具链已适配。64 GiB 离线预览：`unixnu` LBA 107233024–124010239，`userdata` 464.146 → 400.145 GiB。独立 `unixnu` 目标还不存在，F2FS 缩容未验证，**不能刷根卷**。[E13](evidence/e13-twrp-gpt-backup-2027-01-01.txt) · [E14](evidence/e14-twrp-partition-images-2027-01-01.txt)。
**2027-01-01 E15：F2FS 只读探测通过，上游 dual_sys 流程在本机走通到 plan，手机已回 Flyme 槽 a（15:40:42）**。第三次 TWRP 会话（同样 `recovery_a` + `misc`，逐条确认，会后恢复）。TWRP 3.7.1 自己解密并把 `/data` 挂为读写（`dm-10` 只覆盖 `sda23`）；上游 `f2fs-shrink probe` 与 `partition.py inspect` / `plan --size-gib 64` 在真机上通过（`CHECK OK; no filesystem or GPT writes`）；F2FS 4096 块、每段 512 块、每 section 1 段、单设备，`block_count` 121,673,107；运行中内核有 `f2fs_resize_fs`。上游工具只多两行守卫（TWRP 把 `sys.boot_completed` 设为 1），副本在 `scripts/dual_sys/`；helper 在 CI arm64 runner 编译（workflow `dual-sys-helper`）。**没有缩容、没有改表**；真正分区（`apply`）是机主的下一轮决定。[E15](evidence/e15-f2fs-probe-2027-01-01.txt)。

**2027-01-01 下午：内核侧接线、根镜像、256 GiB 分区准备全部完成（不动手机）；手机仍在 Flyme 槽 a，什么都没刷。机主已决定 `unixnu` = 256 GiB、不再备份（已告知本机没有 9008/EDL 救砖手段）。已推送：`7938e61`（内核侧接线）、`c72cd78`（根镜像 + 检查器 v2）、`6094876`（256 GiB 准备）。**

**2027-01-01 傍晚 E16：真正分区（`partition.py apply --size-gib 256`）第一次上机，F2FS 缩容失败，已恢复回 Flyme 槽 a，数据完好，GPT 未动。** 机主进 fastboot 后逐条确认：只读预检通过 → `fastboot flash recovery_a`（TWRP `478fb108…`）→ `fastboot flash misc`（`837cb829…`）→ `fastboot reboot` 进 TWRP 3.7.1 → `e16_split.py plan` 只读方案 `MATCH`（`unixnu` LBA 56,901,376–124,010,239，`userdata` 208.145 GiB，F2FS 121,673,107 → 54,563,731，上限 54,563,992）→ 确认 `apply`。第一次 `apply` 停在本机确认短语输入（host 脚本把短语提前写进 stdin，被 `partition.py` 的 adb 子进程吃掉，`input()` EOF），**设备零变化**；修好脚本后再次确认，第二次进入 F2FS 缩容 7.5 秒后失败：`[323.773271] F2FS-fs (dm-10): For resize: curseg of type 1: 120334 ==> 41`、`[331.278882] F2FS-fs (dm-10): resize_fs failed, should run fsck to repair!`，helper 退出 `errno=11`（EAGAIN：`free_segment_range` 第二遍 GC 后目标区段仍有有效块搬不走）。**GPT 未写、F2FS 未缩容**（缩容失败后的 `twrp.sh check` 仍与 before 一致，`block_count` 121,673,107，`/data` 可读）。按机主选择做了只读核验：`umount /data/user/0` + `umount /data` 后 `fsck.f2fs --dry-run /dev/block/dm-10` 全部 `Ok`（文件系统无损坏），但 checkpoint 带上了失败时置的 `CP_FSCK_FLAG`（state 55 = crc fsck compacted_summary unmount）；带这个标志再 resize 会在 `f2fs_resize_fs` 入口被拒（`Should run fsck to repair first.`），所以重试前需先跑一次真正的 `fsck.f2fs`。随后逐条确认恢复：`adb reboot bootloader` → 刷回原厂 `recovery_a`（`ea6bba56…`）→ 清零 `misc`（`9f1dcbc3…`）→ `fastboot reboot` → Flyme 17:37:50 `sys.boot_completed=1`、槽 `_a`、`/sdcard` 16 项可读、`/data` 464G/9.3G used 与失败前一致。`boot_b` 仍是弃用的 `c4b35993…`，`rawdump` 仍是启动 7 的旧 payload，没有 `unixnu` 分区。失败根因（哪些块搬不走）待下一次经批准的 TWRP 会话排查或 fsck 后重试。[E16](evidence/e16-split-2027-01-01.txt)。

**2027-01-01 晚 E17：真正分区（256 GiB）在 TWRP 现场完成并验证，手机已回 Flyme 槽 a（19:26:38 开机）。** 机主进 fastboot 后逐条确认：TWRP 会话（`recovery_a` `478fb108…`、`misc` `837cb829…`，会后恢复）。新会话 TWRP 一度解不开 metadata（`Unable to decrypt metadata encryption`，logcat `KEY_REQUIRES_UPGRADE -62`、`upgrade_key -8 INCOMPATIBLE_BLOCK_MODE`、`rpmb read operation on invalid RPMB device`）——已知 QSEE/RPMB 启动竞态；用 `setprop ctl.restart vendor.qseecomd` + `setprop ctl.restart recovery` 恢复解密挂载（`/data` dm-10），之后每次都先做这一步。`fsck.f2fs -a` 清掉 E16 留下的 `CP_FSCK_FLAG`（`No error was reported`，state 55→45）。诊断：目标区段 118874–119929 有 1042 个有效段（529,609 块）；全盘 13,360 个 owner inode 里只有 **1 个 pinned 文件**：inode 6457 `/data/vendor/SPay_…/pHAqDg…`（魅族 SPay，2 GiB，`i_inline = 0x61` 含 `F2FS_PIN_FILE 0x40`）。kprobe 证实：这台 TWRP 的 f2fs 是 **android13-5.15**，`gc_data_segment` phase 3 调 `f2fs_gc_pinned_control()`，遇 pinned 直接 `return submitted`（`iget` 到 ino 0x1939 即停、`move_data_block`/`f2fs_allocate_data_block` 0 次）。参考项目（UniXNU、sheng、m2381、meizu21、meizu21-yish1、vermeer、m2468-mainline/uefi）无 pinned 先例。经机主确认，两次直接改 inode 的 `i_inline` 字节：第一次误写 `0x41`（保留了 PIN、清了 EXTRA_ATTR）→ 无效；改正为 `0x21`（只清 PIN），且期间内核把 inode 搬到了新块（NAT 6457 指向 **334782**、`i_inline` 又变 0x61），最终对 334782 写 `0x21`，读回一致、`fsck --dry-run` 全 `Ok`。随后 `apply r6`：**F2FS 缩容成功**（`VERIFIED: both F2FS superblocks fit the planned partition`，`block_count` 121,673,107 → **54,563,731**），但 `twrp.sh apply` 在卸载检查处停住（TWRP 自动把 `/sdcard` 挂回 `mapper/userdata`：`STOP: userdata or a bind mount is still mounted`），GPT 仍为原表（stage `F2FS resize verified; GPT still original`）。按上游中断表：正常 `umount /sdcard`（未强制/懒卸载）→ `f2fs-shrink offline` 通过 → 沿用同一 bundle 逐条确认写完 **备份 GPT（LBA 124010491）→ 读回 cmp OK → 主 GPT（LBA 0）→ 读回 cmp OK** → stage `GPT complete and read back`。`adb reboot recovery` 后 TWRP 自动挂上 `/data`，`e17_split.py verify r6`：`partition.py verify` exit 0、**`PASS: GPT copies, kernel partition ranges and mounted F2FS size match the plan`**；`userdata` LBA 2337384–56901375 = **208.145 GiB**（223,494,111,232 B），`unixnu` LBA 56901376–124010239 = **256.000 GiB**（274,877,906,944 B，`/dev/block/by-name/unixnu -> sda24`）；`/data` 208 GiB、9.84 KB KiB used，`/data` 与 `/data/media/0` 可读（16 项）。逐条确认恢复：`adb reboot bootloader` → 原厂 `recovery_a` `ea6bba56…` → 零 `misc` `9f1dcbc3…` → `fastboot reboot` → **Flyme 槽 a 启动**（`sys.boot_completed=1`，首次启动约 4 分钟，`/data` 208G/6.7G used，`/sdcard` 16 项，电量 100%）；`/dev/block/bootdevice/by-name/unixnu -> sda24`。没有格式化 `unixnu`，`boot_b` 仍是弃用的 `c4b35993…`、`rawdump` 仍是启动 7 的 payload；下一个是阶段 D（刷 `unixnu` 根镜像 + `boot_b` 启动 3 固件 + `rawdump` 新 payload）。[E17](evidence/e17-split-2027-01-01.txt)。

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
- **安全边界**：模拟 NVRAM 不等于固件不写 UFS。E8 源码复核发现 `PartitionDxe` 的 GPT 单副本修复路径会尝试写盘，未观察到本机实际修复。不要把这版固件当作只读备份环境。固件无温度管理，未在写盘的启动测试必须有人看护，3 分钟内结束。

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
| **阶段 3 可行性采集（只读）** | ✅ 2026-12-31 15:34–15:50 | Flyme 下 by-name 显示 6 个盘，`userdata` 是 `sda23`，实际 LUN 与 LBA 待核实。`/data` 为 dm-57 上的 F2FS，启用元数据加密。第三方 TWRP 不带内核，配置为 root ADB；未在本机启动。`docs/evidence/e6-stage3-layout-2026-12-31.txt` |
| **根卷镜像（阶段 3）** | ✅ 本地构建 2026-12-31 15:48–15:59 | `unixnu build userdata`（IPSW 三个组件经 Apple CDN 下载约 13.3 GB，25 MB/s；`.dmg.aea` 用 `ipsw fw aea --key` + 系统 `/usr/bin/aea` 解密；`hdiutil` 只读挂载后逐字节拷贝）：`UniXNU/out/m2468/…/userdata/userdata-root.img` 17,466,130,432 字节（16.27 GiB），sha256 `221d18c7…`；窗口 OS 14,493,417,472 字节 @1 MiB、SystemOS 2,917,138,432 字节 @0x35ff00000、App 54,525,952 字节 @0x40dd00000；`userdata-root.json` 记录各窗口哈希。未刷，尚无已核实的专用目标。构建临时上限 124 GiB（报告 133,143,986,176 字节，4096 字节块），并非分区决策或镜像实占容量 |
| **Flyme 官方完整包拆解** | ✅ 2026-12-31 | `MEIZU21NOTE_IMAGE.zip`（12.7.0.0A / 1764665171）经 bsdtar 和 payload-dumper-go 提取 7 份镜像。逐个核对清单大小和 SHA-256；5 个 AVB footer、2 个独立 vbmeta。`boot.img` 96 MiB；`recovery.img` 100 MiB，不含内核。槽 b 和 TWRP 兼容性未知。见 E7，镜像不入库。 |
| **GPT 采集与预览工具** | ✅ 本地模拟测试 | `test-gpt-split.py` 15 项、`test-gpt-uefi.py` 12 项、`test-gpt-root.py` 13 项。两种采集来源分开核对，不把 UEFI 枚举当作 Linux 路径。只预览，不打包写盘程序或 `plan.env`。 |
| **真机 GPT 备份与分区镜像（TWRP）** | ✅ 2027-01-01 E13/E14 | TWRP 3.7.1 root 下只读导出：六盘主备 GPT 规范快照（`gpt-dump.py` 真机验证，两次会话一致）、97 个分区原始镜像 2466.8 MiB（与 OTA 镜像交叉比对一致）。快照与镜像只在本机。真实表唯一的非常规项：LUN 1–5 的 `last_parti` 标记。 |
| **F2FS 只读探测（上游 dual_sys 流程）** | ✅ 2027-01-01 E15 | TWRP 自动解密挂载 `/data`（`dm-10` over `sda23`，与分区等长）。上游 `f2fs-shrink probe`：121,673,107 块 / 空闲 119,184,573；`partition.py plan --size-gib 64`：`unixnu` LBA 107233024–124010239，F2FS → 104,895,379 块，`CHECK OK`。helper 由 CI arm64 runner 静态编译（`837749e0…`）。未缩容、未改表。 |
| **内核侧接线 + 根镜像 + 256 GiB 准备（不动手机）** | ✅ 2027-01-01 16:13–17:10 | 本地编译通过（`kernel.macho` `e3a03cb6…`，`payload.img` 256 MiB `6558bdb3…`），符号/字符串/策略包/ADT 全部核对；签名根策略三窗口由 C 验证器逐块验证；`unixnu` 根镜像 `SHNGROOT v2` 17,603,493,888 字节 `35b1c581…`（含三张 `.vroot` 块表，检查器 v2 CONTENT PASS）；机主定 256 GiB 后几何、记录、sparse 镜像（17,003,063,536 字节）全部就绪。**尚未上机。** |
| **独立 GPT 诊断固件** | ⛔ E10/E12 上机未成功，已弃用 | 修复版 `boot.img` 843,776 字节，`b26581a1…`，87 个模块，3 MiB FD；无普通 BDS、分区修复和 FAT 路径。诊断 C 程序 + Mu 二维码库模拟 12 种异常均拒收；56 帧合成录像经 Mac 解码后 12 份区域逐字节相同。[证据](evidence/e9-gpt-probe-host-2027-01-01.txt) |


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
| 阶段 3：真机 GPT 备份 | ✅ 2027-01-01 E13/E14 | TWRP root 只读导出六盘主备 GPT（规范快照 + 两次一致）和 97 个分区镜像，全部在本机私有目录。见 `FLASHING.md` 第 8 节的 TWRP 会话流程。 |
| 阶段 3：离线预览 | ✅ 2027-01-01 | 真实快照上 `gpt-split.py plan --size-gib 64`：`unixnu` LBA 107233024–124010239（条目 24），`userdata` 464.146 → 400.145 GiB，末尾余量 1,028,096 字节。`check-gpt-root.py --dump`：内容 PASS，几何因尚无 `unixnu` 拒绝。预览不是写入包。 |
| 阶段 3：F2FS 缩容探测 | ✅ 2027-01-01 E15 | 上游流程（`scripts/dual_sys/`，仅两行守卫适配）在 TWRP 里跑通 `probe` / `inspect` / `plan`：几何、映射、可用空间全部符合上游支持的范围，运行中内核有 `f2fs_resize_fs`。只读，未缩容未改表。见 `FLASHING.md` 第 9 节。 |
| 阶段 3：真正分区（`partition.py apply`，256 GiB） | ⚠️ 2027-01-01 E16 首次尝试失败（F2FS 缩容 EAGAIN，pinned 文件）→ E17 完成 | E16 查明失败原因不是数据损坏，而是 `/data/vendor/SPay_…` 的 2 GiB pinned 文件挡住 GC（android13-5.15 的 `f2fs_gc_pinned_control`）。E17 清掉该 inode 的 PIN 位后 F2FS 缩容成功（54,563,731 块），按上游中断表在处理掉 TWRP 自动挂载的 `/sdcard` 后完成主备 GPT 写入与读回校验，`partition.py verify` PASS；已恢复原厂 recovery/misc，Flyme 槽 a 正常。见 [E17](evidence/e17-split-2027-01-01.txt)。 |
| **阶段 3：刷 macOS 并首次启动（阶段 D，下一步）** | **你 + 代理** | `FLASHING.md` §9 第 4 条阶段 D：`fastboot flash unixnu ~/Projects/m2468/images/root-unixnu-256gib/userdata-root.sparse.img`（17,003,063,536 字节 sparse，展开 = `userdata-root.img` `35b1c581…`）→ `fastboot flash boot_b ~/Projects/m2468/images/firmware-run5/boot.img`（启动 3 固件 `aed1970a…`）→ `fastboot flash rawdump <payload.img>`（`6558bdb3…`，内核 `e3a03cb6…`）→ `fastboot --set-active=b` → `fastboot reboot` → ≤ 3 分钟启动测试 → 回槽 a。**每一步单独确认、先核对 `fastboot getvar unlocked`=yes 与槽位**。 |
| 阶段 3：内核侧（不动手机） | ✅ 本地编译 2027-01-01 16:13 | 设备仓库：`drivers/ShengUfs/` 副本按名字找 `unixnu`（不回退 `userdata`）并导出 `native_ufs_root_diagnostics()`（vermeer 的 6 行包装，根启动失败时 panic 文本带阶段/窗口/策略裁定）；`package/` 放 vermeer 精简版 `SourceStorage.cpp` + 原样 `SourceRootBinding.cpp`/`SourceRootPolicies.cpp` + 桩文件；`board.toml`：组件 `ShengUfs`/`VerifiedRoot`/`VirtioMmioBlock`/`RamBlock`，归档 `component:ShengUfs`/`component:RamBlock`，`[userdata]` 几何（编译时按 64 GiB 预案，现已改为机主定的 256 GiB），内核参数 `native-source-storage=1`/`native-ufs-root=1`，`root_policies`；defconfig：`SOURCE_STORAGE`、`OWNER_ROOT_AUDIT/TRUST`、`NATIVE_RAM_BLOCK`、`OWNER_CACHE_*/BOOT_MANIFEST/DATA_MOUNT/UNION_SYSTEMOS`、两个 force_load；钩子桩减到 10 个（链接检查 PASS）。签名根策略 `scripts/policies/macos-27.3-26C5035r/{OS,SystemOS,App}`（`make-root-policies.py`，三个窗口由 C 验证器实测 3,538,432 / 712,192 / 13,312 块；`trusted-key.bin` 只是 RSA-3072 公钥锚点）。**编译通过**：`kernel.macho` `e3a03cb6…`，`payload.img` 256 MiB；符号各定义一次，`"no unixnu partition"` 在、`"no userdata partition"` 为 0，`VROOTB01` 三头与仓库逐字节一致，ADT 有 `RootPolicies`，payload 带 `kernel.macho.vroot`。两个真实坑见 `PITFALLS.md` 67、68。**尚未上机**：验证要等 `unixnu` 分区和根镜像。 |
| 阶段 3：重建 `unixnu` 根镜像 | ✅ 2027-01-01 16:35 | `unixnu build userdata … --object OS.vroot=… --object SystemOS.vroot=… --object App.vroot=…`（三张块表 = `UniXNU/build/verified-root-<窗口>/hashes.bin`，解密缓存复用，约 4 分钟）。`SHNGROOT v2`，17,603,493,888 字节（16.39 GiB），sha256 `35b1c581…`；OS / SystemOS / App 窗口与 12-31 相同，`OS.vroot` @0x411100000（113,229,824）、`SystemOS.vroot` @0x417d00000（22,790,144）、`App.vroot` @0x419300000（425,984）。`check-gpt-root.py`（已扩展到 v2：对象按 4096 B / flags 3 逐字节哈希，且必须等于已提交签名头里的 table hash、块数 × 4096 = 窗口尺寸；`test-gpt-root.py` 20 项）→ **CONTENT PASS**；64 GiB 方案镜像 + 4 MiB 保护 + 1 GiB 日志 + 32 GiB Data + 1 MiB overlay 后**余 14.60 GiB**，20 GiB 方案差 29.4 GiB（放不下 32 GiB Data）。几何仍 UNVERIFIED：手机上还没有 `unixnu`。镜像在本机 `UniXNU/out/…/userdata/userdata-root.img`，**尚未刷写**；上游报告里的 `flash_command` 指向 Android `userdata`，本板绝不使用。 |
| 内核小改（可选） | 代理 | 让「找不到根卷」也自动回 fastboot：在 `IOSetRecoveryBoot` 的 MEDIA_MISSING 路径里接 `autoreset`（本地编译 1–2 分钟）；与第一份存储构建一起决定 |
| 回槽 a | 你 + 代理 | 目前已在 a。测试结束若在 b，按 `FLASHING.md` 分别确认回槽与重启，等待 Flyme 完整启动；不依赖未经验证的自动回退。 |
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
  Flyme 下 adb 读到六个盘的 by-name 映射，`userdata` 是 `sda23`，`/data` 是 F2FS + 元数据加密。机主下载的第三方 TWRP 离线拆包：
  自报 m2468、带 sgdisk、配置为 root ADB，但不含内核。机主：9008 线和包都没有，暂不准备。早先依据内核版本排除在线缩容的推断已更正，见下。
  证据 `docs/evidence/e6-stage3-layout-2026-12-31.txt`。
  15:48–15:59 本地构建根卷镜像：OS / SystemOS / App 三个 `.dmg.aea` 组件下载 13.3 GB（Apple CDN 直连 25 MB/s），解密、挂载、拷贝成
  `userdata-root.img`（16.27 GiB）。`ipsw` 工具 brew 装不上（CLT 检查），改从 GitHub release 直接取二进制放 `~/Projects/m2468/tools/ipsw/`。
  GPT 拆分工具写好并用合成盘测过（`69926d3`）。
  16:00–16:21 机主下载的 Flyme 官方完整包（`MEIZU21NOTE_IMAGE.zip`，6.99 GB，与机上同为 12.7.0.0A / 1764665171）：归档实用工具打不开
  （SignApk 签名的 OTA 包），`tar -xvf` 解开；payload.bin 哈希核对通过；payload-dumper-go 2.1.0 提取 7 个启动链镜像并逐个核对：
  boot.img = boot 分区大小（96 MiB），内核版本串与机上一致；原厂 recovery.img 同样不含内核。证据 `docs/evidence/e7-flyme-package-2026-12-31.txt`。
- **2026-12-31 复核**：七份镜像的大小和 SHA-256 与 OTA 清单逐个一致。启动元数据合计 15,936 字节，摘要与槽 a 上报值一致；未核实槽 b。`dtbo.img` 12 MiB，分区 24 MiB，OTA 不是整盘备份。Flyme 普通 shell 未能提供当前快照合并状态。
  Linux 5.15.119 有 F2FS 缩容实现，原厂内核也有 `f2fs_resize_fs` 字串，不等于 recovery 能安全缩容（`PITFALLS.md` 第 52 条）。`scripts/gpt-dump.py` 和 `gpt-split.py` 现共用六盘校验，模拟测试覆盖故障和中断。未重启、未刷机、未切槽；真机 GPT 尚未备份，写入原型不用于真机。
- **2026-12-31 E8** 17:00 手机已在引导程序 fastboot。槽 a `successful:yes` / `unbootable:no`，`unlocked:yes`，`snapshot-update-status:none`，`boot_b` 96 MiB、`recovery_b` 100 MiB。机主只见 `FASTBOOT` 字样，未见 Recovery 入口；`max-fetch-size` 不支持。未试刷、未读分区、未切槽。单独确认后 17:07:08 `fastboot reboot`，17:07:46 观察到 Flyme `_a`、`sys.boot_completed=1`、电量 100%、电池 29°C。证据 `docs/evidence/e8-fastboot-readiness-2026-12-31.txt`。
- **2027-01-01 E9/E10**：本地独立诊断固件 `b26581a1…` 经 56 帧模拟视频验证。00:15:23 单次刷 `boot_b` 成功（客户端只读请求 `fetch:super` 不支持，未重刷）；00:16:32 切 b，00:17:16 启动。日志里厂商驱动找不到所需分区，`pil-abl` 读取失败后 `Calling target panic`，黑屏，没取得二维码。00:19:00 回 fastboot，00:19:50 切回 a，00:20:18 正常重启，00:20:44 Flyme 开机完成。`rawdump`、`recovery*`、`userdata` 未刷写。详见 `docs/evidence/e10-gpt-probe-boot1-2027-01-01.txt`。
- **2027-01-01 E11 主机验证**：新增受限只读子分区接口，在 `UFSDxe` 之后、`FeatureEnablerDxe` 和 `PILDxe` 之前提供原始 LU4 四个分区视图。保留厂商二进制和加载配置。镜像 847,872 字节，`c4b35993…`；9 个早期失败、12 个采集失败、读写边界拒绝测试及 56 帧合成视频还原通过。主机验证不能替代真机实测。
- **2027-01-01 E12 诊断固件第二次上机**：00:44:05 刷 `boot_b`（`c4b35993…`），00:44:39 切 b，00:46:18 启动。面板三行：`V10: looking for LU4`、`V22 STOP, LU mask 63`。六个 LUN 齐全，`CaptureOne` 拒绝真机 LU4 表且未显示错误码；`ResetSystem(EfiResetShutdown)` 没有关机而是反复重启；槽 b 重试 7→6。00:58:57 切回 a，00:59:29 重启，01:00:13 Flyme 开机完成。`boot_b` 仍为 `c4b35993…`。
- **2027-01-01 路线调整 + E13/E14 TWRP 备份**：机主指示「不要被自己设置的过度防御条件卡住，参考已有项目」。改走上游 UniXNU 的 TWRP 流程；机主批准本轮写 `recovery_a`（TWRP `478fb108…`）+ `misc`（`boot-recovery`，`837cb829…`），逐条确认。E13（11:32–11:50）：TWRP 3.7.1_16 启动，root adb，只读导出六盘前后 64 KiB×2 遍；刷回原厂 recovery_a（`ea6bba56…`）、misc 清零，11:49:54 Flyme 开机。离线分析：唯一非常规项是 LUN 1–5 的 `last_parti` 结束标记（= V22）。工具链适配：`gpt_backup.load_table` 只接受该标记；`gpt-dump.py` 改用 `ro.twrp.version` 识别 TWRP；测试 split 15 / uefi 12 / root 13。E14（11:58–12:08）：`gpt-dump.py` 真机验证通过（与 E13 逐字节一致），97 个分区镜像 2466.8 MiB 导出并与 OTA 镜像交叉比对一致；恢复后 12:08:06 Flyme 开机。真实几何：LUN 0 124,010,496 块，`userdata` LBA 2,337,384–124,010,490。
- **2027-01-01 E15 F2FS 探测**：读上游 `scripts/dual_sys`（`58fd80fd…`）全文，Mac 上 12 个测试、取整自检、`sh -n` 全过；按 Linux 5.15 头文件核对 `F2FS_IOC_RESIZE_FS` 与超级块偏移（2180/2201，上游正确——我先前的「偏移错了」是手算错误，已更正）。本机拉不动交叉工具链（zig 10–170 KB/s，brew 自动更新卡住），改由 CI `dual-sys-helper` 在 arm64 runner 静态编译（第一次 run 因缩进 heredoc 失败，第二次 run 53105866257 通过：783,608 字节，`837749e0…`）。适配副本只改两行守卫。会话 15:29–15:41：预检 → 写 TWRP `recovery_a` + `misc` → TWRP 自动解密挂载 `/data`（`dm-10`，fstab 带 `wrappedkey_v0`、`checkpoint=fs,resize,fscompress`）→ 读超级块（两份一致，features 0x3499）→ helper probe 通过 → `inspect` / `plan --size-gib 64` 通过（`CHECK OK`）→ `/proc/kallsyms` 有 `f2fs_resize_fs` → 回 fastboot → 原厂 `recovery_a`、misc 清零 → 15:40:42 Flyme 开机。未缩容、未改表。上游副本入 `scripts/dual_sys/`。
- **2027-01-01 内核侧接线（不动手机）**：`package/`（vermeer 精简版 `SourceStorage.cpp`、原样 `SourceRootBinding.cpp`/`SourceRootPolicies.cpp`、`BootLog.c` 与 8 个桩文件）；`board.toml` 加存储组件/归档/`[userdata]` 几何/`root_policies`/两个内核参数；defconfig 加 `SOURCE_STORAGE`、`OWNER_ROOT_AUDIT/TRUST`、`NATIVE_RAM_BLOCK` 等与两个 force_load；钩子桩减到 10 个（`check-board-hooks-link.py` PASS）。签名根策略：从 `userdata-root.img` 按记录切出三个窗口（SHA-256 与记录一致），`make-root-policies.py` 用本机 owner 密钥签名、C 验证器逐块验证（OS 3,538,432 / SystemOS 712,192 / App 13,312 块）；私钥在 `UniXNU/build/verified-root-host/keys`（0700，git-ignored），仓库只有 544 字节头 + 公钥锚点 + 记录。**六个来回才编译通过**：① builder 读不到完整 `manifest.bin` → ② 链接本地 `verified-root-*` 后 `prepare` 走 local 分支，但它只写头 → 把完整清单链进 `tree/build/verified-root-26C5035r/<窗口>/`（PITFALLS 68）；③④ 链接报 5 个未定义——根因是 `build kernel` 不重新合并 defconfig，三次都在用旧 `.config`（PITFALLS 67），`unixnu defconfig` 后全解；⑤ `native_ufs_root_diagnostics` 未定义——vermeer 加在它自己驱动里的包装，给我们的 ShengUfs 副本补上；⑥ 我两次 Edit 把 `extern` 声明弄丢，补回。**结果**：`kernel.macho` `e3a03cb6…`、`payload.img` 256 MiB（sha256 `6558bdb3…`），XnuPrelink 通过；符号各定义一次，`"no unixnu partition"` 在、`"no userdata partition"` 为 0，`VROOTB01` 三头与仓库一致，ADT 有 `RootPolicies`。**未上机**，等 `unixnu` 分区与根镜像。
- **2027-01-01 `unixnu` 根镜像（含块表）+ 检查器 v2**：`unixnu build userdata` 带 `--object OS.vroot/SystemOS.vroot/App.vroot`（表来自 `make-root-policies.py` 的 `hashes.bin`，不重新签名）：`SHNGROOT v2` 17,603,493,888 字节 `35b1c581…`，在 64 GiB 的 `[userdata]` 几何内（`userdata_bytes` 68,719,476,736）。旧检查器硬性要求 `objects == []`（12-31 为纯窗口镜像写的），按上游 `userdata.py` 的真实布局扩展：v2 = 窗口 3 个（512 B / flags 1）+ `.vroot` 对象 3 个（4096 B / flags 3），每个对象的 SHA-256 必须等于**已提交**签名头 `manifest.header.bin` 第 88..120 字节的 table hash，且 32 × 块数 = 对象尺寸、块数 × 4096 = 对应窗口尺寸（把"表描述的正是这个窗口"钉死）；显式核对报告的 `flash_command` 字段是上游那句指向 Android `userdata` 的命令（本板不执行）。测试 20 项（13 项 v1 保留 + 7 项 v2：表哈希与签名不符 / 块数不符 / 无对象而要求表 / flags、块大小、顺序、范围 / 对象字节被改 / 报告行不符）。真实镜像 CONTENT PASS（17 秒）；容量：64 GiB 余 14.60 GiB，20 GiB 差 29.4 GiB。**未刷写**，几何 UNVERIFIED（手机上无 `unixnu`）。
- **2027-01-01 256 GiB 决定与分区准备（机主：“给 macos 256G 吧，不用备份了，该备份的都备份了”）**：离线预览（真实快照）`unixnu` LBA 56,901,376–124,010,239 = 256 GiB 整，`userdata` 464.146 → 208.145 GiB，F2FS 需移走 67,109,376 块（121,673,107 → 54,563,731，上限 54,563,992；已用 9.8 GB）；`board.toml [userdata]` 改为该几何，根镜像重建后字节不变（`35b1c581…`，记录 `userdata_bytes` 274,877,906,944），检查器候选改为 64/256 GiB（256 余 206.6 GiB）。根镜像转 Android sparse（上游 `make-android-sparse.py`，展开比对 SHA-256 一致；vermeer 记录：原始 17 GB 镜像会让主机 fastboot `std::bad_alloc`）。核对刷写用镜像：启动 3 固件 `boot.img` `aed1970a…`（`check-images.py` OK）、新 `payload.img`（mtools 列表含 `kernel.macho.vroot` 1,712 字节，`unixnu.toml` 参数带 `native-source-storage=1 native-ufs-root=1`，`check-adt.py` 回放 157.0 MiB / 6144）。私有会话脚本：`e16_checks.py`（只读预检，四份镜像哈希核对 OK）、`e16_step.py`（同 E15 的四条白名单命令 + reboot）、`e16_flyme.py`、`e16_split.py`（`wait | plan | apply --phrase-approved | reboot-recovery --approved | verify | stage`，固定日志目录 `evidence/e16-split-2027-01-01/`，`apply` 只跑一次）。文档：`AGENTS.md` 规则 1 写明决定只覆盖容量与备份、`apply` 仍需会话批准 + 单独确认；`FLASHING.md` §9 第 4 条改为完整的四阶段操作手册；`RISK.md` §1 更新。推送 `6094876`。**手机未动，分区未执行。**
- **2027-01-01 晚间自检（不动手机）**：`scripts/test-gpt-root.py` 的候选容量断言从 20 GiB 补成 64/256 GiB（`check-gpt-root.py` 在 `6094876` 已改，测试漏改）→ 20 项全过；`scripts/check-xnu-patches.py` 在 git 2.53 下因 promisor 的 `origin` 没有 URL 而跳过 `remote add`、fetch 失败，改为检查/写入 `remote.origin.url`，新稀疏树上 184 个补丁全过（`PITFALLS.md` 71）。修正多处 F2FS 缩容块数的手算错误：64 GiB 实为移走 16,777,728 块（121,673,107 → 104,895,379），256 GiB 按上游公式为 121,673,107 → 54,563,731（上限 54,563,992，移走 67,109,376 块）；`FLASHING.md`、`RISK.md`、`porting.toml`、`docs/evidence/e15-f2fs-probe-2027-01-01.txt` 已更正，目标几何（LBA 56,901,376–124,010,239、userdata 208.145 GiB）原本就对。私有 `e16_split.py` 的 `apply` 参数个数检查（写成 4，实际 3）已修，下一轮 `apply --phrase-approved` 可用。`porting.toml` 的 storage 配置/限制/下一步已按当前状态更新。
- **2027-01-01 傍晚 E16 真正分区失败并恢复**：TWRP 会话 + 只读 plan `MATCH` + 两次机主确认的 `apply`（第一次在本机确认短语 stdin bug 处零写入停止；修好后第二次进入 F2FS 缩容 7.5 s 后失败：`resize_fs failed, should run fsck to repair!`、errno=11 EAGAIN，`free_segment_range` 第二遍 GC 后目标区段仍有有效块）。GPT 未写、F2FS 未缩容、`/data` 完好；只读 `fsck.f2fs --dry-run` 全部 `Ok`，checkpoint 留下 `CP_FSCK_FLAG`。逐条确认恢复原厂 `recovery_a` + 零 `misc`，Flyme 槽 a 17:37:50 开机（`/sdcard` 16 项可读，/data 464G/9.3G used 不变）。证据 `docs/evidence/e16-split-2027-01-01.txt`；PITFALLS 72–74；`porting.toml` storage/diagnostics/firmware/packaging 更新。
- **2027-01-01 晚 E17 真正分区完成（256 GiB `unixnu`）**：TWRP 会话（QSEE/RPMB 竞态用 `setprop ctl.restart vendor.qseecomd` + `ctl.restart recovery` 绕过）→ `fsck.f2fs -a` 清 `CP_FSCK_FLAG` → `plan r1..r6` 均 `MATCH`。根因：`/data/vendor/SPay_…` 的 2 GiB 文件 inode 6457 带 `F2FS_PIN_FILE`（`i_inline 0x61`），android13-5.15 的 `f2fs_gc_pinned_control()` 在 GC phase 3 遇 pinned 即返回 → EAGAIN。经机主确认，两次编辑该 inode 的 `i_inline` 字节（第一次误写 0x41 保留 PIN，第二次改 0x21 才有效；期间 NAT 已把 inode 搬到块 334782）。`apply r6` F2FS 缩容成功（121,673,107 → 54,563,731 块），停在卸载检查（TWRP 自动挂回 `/sdcard`）；按上游中断表正常 `umount /sdcard`、`f2fs-shrink offline` 通过后，逐条确认写完备份 GPT（LBA 124010491）+ 主 GPT（LBA 0），每步读回 cmp OK。`verify r6`：`partition.py verify` PASS，`userdata` 208.145 GiB（223,494,111,232 B）、`unixnu` 256.000 GiB（274,877,906,944 B，sda24）。恢复原厂 recovery + 零 misc，Flyme 槽 a 19:26:38 启动完成（/data 208G、/sdcard 16 项）。证据 `docs/evidence/e17-split-2027-01-01.txt`；PITFALLS 75–79；`FLASHING.md` §9；`porting.toml` storage/diagnostics/firmware/packaging 更新。**尚未做阶段 D（刷 unixnu 根镜像）**。
