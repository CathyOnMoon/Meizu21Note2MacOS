# 刷写 — 魅族 21 Note（m2468）

> 先读 [AGENT-INSTALL.md](AGENT-INSTALL.md)（AI 助手决策顺序手册）与 [RISK.md](RISK.md)。
>
> **每一条写分区的命令都要单独确认。** 下面凡是标 ⚠️ 的命令，执行前必须：当前槽位是 a、
> 分区容量 ≥ 镜像大小、镜像 sha256 已核对，并由你本人点头。其余分区一律不碰（红线见 `AGENTS.md`）。

## 0. 前提

- 手机 **bootloader 已解锁**——以 `fastboot getvar unlocked` 回答 **`yes`** 为准，不以「设置里开过开关」为准。
  2026-12-30 E1 实测是 `no`（锁定），机主当天解锁后 E1b 复核为 `yes`。**每次刷写前仍然逐次检查，不以历史结果为准**
  （解锁途径见 `PITFALLS.md` 第 28 条）。
- 电量 **≥ 50%**（E1 实测 4352 mV，远高于门槛），用原装线直连电脑。
- 确认 Flyme 自带备份是最新的，重要数据已导出并能恢复。已下载的原厂完整包仅是同版本 OTA，不提供 9008 救砖能力。
- 电脑：macOS，`fastboot`（`brew install --cask android-platform-tools`），Python ≥ 3.11。
- 镜像：`images/boot.img`（大小和哈希以 `images/SHA256SUMS` 为准；启动 1 用的是 CI run 52681280841 的 1,286,144 字节版本，
  启动 2 起换成去掉 `PmicDxeLa` 的修复版）、`images/esp.img`（256 MiB，阶段 2 起才有），`images/SHA256SUMS` 核对无误。镜像只对应**你这台手机**（含平台种子），不要给别人用。

进入 fastboot：关机 → 按住 **音量下 + 电源** 直到出现 fastboot 界面；`fastboot devices` 能看到设备。

## 1. 只读采集（不写任何东西）— 阶段 E1 ✅ 已于 2026-12-30 完成

结果：`docs/HARDWARE.md`「存储分区」「引导程序状态」，脱敏副本 `docs/evidence/`。下次换固件或换机再重做一遍。

```sh
mkdir -p evidence/device
fastboot getvar all 2>&1 | tee evidence/device/fastboot-getvar-all.txt
```

记下并填进 `docs/HARDWARE.md`：`unlocked`、`current-slot`、`slot-successful:b`、`slot-unbootable:b`、
`partition-size:boot_a`、`partition-size:boot_b`、`partition-size:rawdump`、`partition-size:recovery_a`、
`partition-type:rawdump`、`battery-voltage`、`kernel` 版本。

然后 **把文件里的序列号、`chipid`、`serialno`、IMEI 等身份字段脱敏**（替换成 `xxxx`）再提交或发给别人。
`chipid` 是推算平台种子用的，自己留着，不公开。做完 `fastboot reboot` 回 Flyme，确认一切正常。

## 2. 阶段 1：固件点亮（只写 boot_b）

前置：`fastboot getvar unlocked` 为 **yes**；`current-slot` 为 **a**；`partition-size:boot_b`（E1 实测 96 MiB）≥ `boot.img` 大小（1.3 MB）。

槽 b 在 E1 时带着 `slot-unbootable:b:yes`。**E4 实测（2026-12-30）：刷 `boot_b` 本身就把这个标记清掉了**（刷写把该槽复位为
`unbootable:no`、`successful:no`、`retry-count:7`），ABL 也正常启动了槽 b。刷后仍保留一步 `fastboot getvar slot-unbootable:b`，确认是 `no` 再往下。

```sh
shasum -a 256 -c images/SHA256SUMS
fastboot getvar unlocked                # 必须是 yes
fastboot getvar current-slot            # 必须是 a
```

⚠️ **确认后执行：**
```sh
fastboot flash boot_b images/boot.img
```

⚠️ 切到槽 b 并启动（这一步之后手机会尝试启动我们的固件；`--set-active=b` 同样会把槽 b 复位成 `successful:no`、`retry-count:7`——E4 实测）：
```sh
fastboot --set-active=b
fastboot getvar slot-unbootable:b       # 期望变成 no；仍是 yes 就 --set-active=a，不 reboot
fastboot reboot
```

**期望**（E4 启动 3 实测）：先是一屏 UEFI 调试文字快速刷过，十几秒后菜单盖上来：`UniXNU version 0.1.0`、
`built-in configuration`、4 个动作项（Return to firmware / Restart / Power off / Tools）、粉字 `no boot entry found`、
`Booting Return to firmware in 10 s`——这一阶段 `rawdump` 上还没有载荷，菜单能起来就算固件点亮成功。
倒计时走完会回到固件并显示 `Failed to Find an Operating System!`，再过 10 秒自动关机；这两幕都是正常收尾，不是故障。
**拍照**（菜单刚出现、倒计时快结束各一张）存到 `evidence/<日期-序号>/`。

**固件没有超时、也没有温度管理**：画面停住不动就是固件卡住了，**3 分钟内**由你长按电源结束
（启动 1 停在 `Synchronous Exception … SPMI.dll`，启动 2 停在 `… SpmiResetDxe.pdb`，都是驱动崩了，见 `STATE.md`）。

**拍照要拍全**：屏幕日志是一个环（写满后回到顶部覆盖，新旧行之间有一个空行，`PITFALLS.md` 第 35 条）。
**分上下两张、稍微重叠**把整块屏幕拍下来；只拍下半截会把最新的一段当成最旧的来读。

**无论成功失败，测试结束都回槽 a**（`--set-active=a` 会把槽 a 也复位成 `successful:no`、`retry-count:7`——E4 实测；
Flyme 完整启动一次后系统会重新标记，所以回去后让手机正常开机一次，不要马上断电）：
```sh
# 手机进 fastboot（自动掉回、或长按电源强制重启后按住音量下 + 电源）
fastboot --set-active=a                 # ⚠️ 确认后执行
fastboot reboot
```
确认回到 Flyme。

失败表现与含义：
- 黑屏、几秒后自己回 fastboot / 重启循环：可能在早期就停止。不要等待重试耗尽；在未写盘的启动测试中，长按电源后用组合键回 fastboot。
- 屏幕亮但没文字：显示 PCD 或帧缓冲地址不对。
- 有 UEFI 文字但没菜单：看最后几行日志（UFS / FAT 相关即 ESP 问题）。
- 菜单出现并写着 `no boot entry found`：正常，没放载荷。页脚有 `[Bds] Connect ConIn failed – Not Found!!!` 只是按键输入没接上（`PITFALLS.md` 第 37 条），不影响倒计时自动进默认项。
- 文字停在 `Synchronous Exception at …` 加模块名：某个 DXE 驱动崩了，固件在死循环（启动 1、2）。拍照、按环形顺序读出模块名和偏移；长按电源结束。
- 最后是 `Error: Image at … start failed: …` 但后面还有别的行：只是那一个驱动返回了错误码（启动 2 的 `RscDxe: No mapping`），固件继续往下走，不一定是故障点。

## 3. 阶段 2 起：加内核载荷（第一次只写 rawdump）

阶段 2 的镜像（run 52801980351，2026-12-31）：`esp.img` 268,435,456 字节，正好等于 `rawdump` 的 256 MiB；
`boot.img` 的 108 个模块与启动 3 的镜像清单一致（模块清单相同；字节为什么不同没有查过），所以 **`boot_b` 保留启动 3 的镜像，不重刷**。
只换内核、内核参数或设备树时同样只需重刷 `rawdump`（2026-12-31 第 1 轮实测：只写 `rawdump` 后槽 a 的元数据不变）。

前置同上，另加：`fastboot getvar partition-size:rawdump` 为 `0x10000000`（256 MiB），`esp.img` 不超过它。

```sh
fastboot getvar current-slot            # a
fastboot getvar partition-size:rawdump  # 0x10000000
```

⚠️ **逐条确认：**
```sh
fastboot flash rawdump images/esp.img
fastboot --set-active=b
fastboot reboot
```

**期望的屏幕顺序**（拍照：每一屏都拍，前后重叠；最好录像——2026-12-31 的第一次启动里关键日志只停留了不到一秒）：
1. 调试文字滚过（启动 3 见过的那一段），然后 UniXNU 菜单——列出 **“macOS 27.3 (Meizu 21 Note)”** 条目，粉字 `no boot entry found` 消失。
   ✅ 2026-12-31 实测如此（`config: \EFI\UniXNU\unixnu.toml`）。没有这一条 = UEFI 没读到 `rawdump` 上的 FAT 卷（看页脚有没有 `UNIXNU:` 读盘的报错）。
2. 倒计时 5 秒后菜单把加载日志盖在屏幕上：`UNIXNU: menu timeout: booting default 0`、`boot: entry 'xnu'`、FsImpl 对 `kernel.macho` 的
   Open / Read 全部 Success（136 MiB，一两秒）、`handing off 0 stage1 text(s) to loader`。然后 DarwinBoot：绿色进度块和它的加载日志。
3. 内核阶段条：内核入口处一条**蓝色**横条，开 MMU 前一条**品红**横条（都在绿色块的下方，各占 1/16 屏）。蓝条 = 内核真的开始跑了；品红条 = 走到了开 MMU。
4. 之后黑屏或停在最后的画面：阶段 2 的内核没有显示驱动，是「盲跑」。能看到的只有恐慌屏（panic 时内核自己往帧缓冲上画字）。
5. `autoreset=180` 仅作用于 panic 路径。内核等待根卷时不会自行复位（启动 7），也不能保证自动回 fastboot。**启动测试须全程有人看护**，3 分钟内结束，若卡住或发热提早结束；仅限未在写盘的启动测试。

**加载器在跳转前拒绝时的样子**：第 2 步之后菜单重绘，页脚 `timeout -1 ms`、`Select an entry`，中间一行 **`'macOS 27.3 (Meizu 21 Note)' returned: <状态>`**，
倒计时不再走，手机就停在菜单上（不循环，可以慢慢拍照；看完组合键回 fastboot）。这是无害路径——内核没有运行，什么都没写。
DarwinBoot 自己的那一行 `DARWINBOOT: …` 在清屏前一闪而过，拍不到就靠状态词对表：

| `returned:` | 含义 | 本机记录 |
|---|---|---|
| `Bad Buffer Size` | 文件超过读取上限（内核 256 MiB、设备树 16 MiB…）、ramdisk 表不合法、内核参数超长，或 **内核窗口装不下**（`used > window − 32 MiB`） | 2026-12-31 第 1 次启动：设备树写 `RAMDisk`，加载器把打包的 32 GiB Data 种子按逻辑大小展开 → 超出 6 GiB 窗口。修法 `board.toml [payload.adt] packed_data_ramdisk = true`（`PITFALLS.md` 第 41 条） |
| `Unsupported` | 异常级别不是 EL2，或菜单传了加载器不收的输入 | — |
| `Compromised Data` | 设备树占位符与卷上的文件对不上（有 `PackedRAMDisk` 却给了整体镜像、缺 `TrustCache` 占位、信任缓存或 GPU 插件头不对） | — |
| `Out of Resources` / 屏上画 `NO WINDOW` | 内存图里找不到 6 GiB 的连续可用内存给内核窗口（`owned_memory_size`）；屏上会列出最大的空闲段 | — |
| `Load Error` | `kernel.macho` 不是加载器认得的格式（段的跨度超过 256 MiB、入口不在可执行段里…） | — |

**判断**：有蓝条 = DarwinBoot 把内核装进内存并跳转成功；有品红条 = 内核走过了最早的汇编阶段；两者都没有、菜单回报 `returned:` = 问题在 DarwinBoot
这一步，按上表对状态词；两者都没有、屏幕停在日志上不动 = 加载器画了 `NO WINDOW …` 或已跳转但内核没出条（拍下整屏）。

## 4. 回退与救砖

| 情况 | 处理 |
|---|---|
| 想回 Flyme | 先查当前槽位和槽 a 状态。已在可启动的 a 时只需单独确认重启；若在 b，先按规则确认切回 a，再另行确认重启。让 Flyme 正常开机一次。 |
| 固件启动卡住，未在写盘 | 长按电源 10–15 秒强制重启；要进 fastboot 就再按住音量下 + 电源。写盘中断、主备表不一致时不适用，保留现场、不要重启。 |
| 黑屏不充电、电脑不识别 | 停止测试，确认温度和供电正常后再尝试组合键。 |
| 槽 b 起不来 | 本机验证过组合键回 fastboot；不依赖重试次数耗尽自动回退。切回 a 不能修复共享分区或恢复数据。 |
| fastboot 都进不去 | 停止操作，走厂商维修渠道。Flyme 完整包是 OTA，不是 9008 线刷包；本机没有验证过失去 fastboot 后的恢复路径。 |

## 5. 不要做的事

- 不要 `fastboot erase` / `fastboot format` 任何分区。
- 不要 `fastboot flash` 下列任何名字：`boot_a`、`vendor_boot`、`dtbo`、`init_boot`、`super`、`metadata`、`userdata`、
  `modem*`、`xbl*`、`abl`、`tz`、`persist`、`fsc`/`fsg`、`modemst*`、`recovery_b`。
- `misc` 和 `recovery_a` 只在机主逐轮批准的 TWRP 会话里写（第 8 节），会后必须刷回原厂 `recovery_a` 并清零 `misc`。
- 不要用 `fastboot boot`：本机 E3 实测返回 `unknown command`，不用再试。
- 路线 A 的可行性已核实（E13–E15），机主 2027-01-01 决定执行分区（256 GiB）。但真正分区（上游 `partition.py apply`：缩容 `userdata` 的 F2FS + 改写 LUN 0 两份 GPT）和往新分区 `unixnu` 刷根镜像**都不在常设白名单里**：前者要会话批准 + 单独确认（第 9 节第 4 条），后者每轮单独确认，且只在分区验证、Flyme 在缩小后的 `userdata` 上启动过一次之后。`recovery_b` 仍然不碰。第三方包里的 `misc.bin` 只在批准的 TWRP 会话中使用，用前先核对内容（E13：`boot-recovery` + 全零，8,192 字节，`837cb829…`）。
- 不要在 ESP（rawdump）里放 `dtb` 文件。
- 不要把带种子/序列号的镜像、`getvar` 原始输出、GPT 备份或预览发给别人或提交到仓库。

## 6. 阶段 3 路线 A：先验证恢复条件和只读备份

**未执行槽 b recovery 测试。** 原厂 `boot.img` 96 MiB（`c3dcdbb2…`）、原厂 `recovery.img` 100 MiB（`ea6bba56…`）和第三方 TWRP 100 MiB（`478fb108…`）的大小与 E1 相符。原厂包与槽 a 启动元数据匹配，不代表是槽 b 的原始副本，也不保证 ABL 接受未签名的 TWRP。见 `docs/evidence/e7-flyme-package-2026-12-31.txt`。

**本机 E8（2026-12-31）**：引导程序 fastboot 只显示 `FASTBOOT`，未见 Recovery 菜单，未测试其他入口。`getvar max-fetch-size` 不支持，未验证分区读回；`has-slot:recovery` 查询不支持，但 `recovery_a` / `recovery_b` 的独立容量和类型都能读出。Mac 客户端有 `fetch` 不等于设备支持。未刷写、未切槽，正常重启回 a。见 [E8](evidence/e8-fastboot-readiness-2026-12-31.txt)。

1. 机主在场、已保存工作、无系统更新或待重启任务后，单独确认是否重启进 fastboot。先**只查** `unlocked`、`current-slot`、槽 a 启动标记、`snapshot-update-status`、电量和分区容量。快照状态不是 `none`、读不出关键值或没有已确认的 Recovery 入口时停止；不试刷、不切槽、不写 `misc`。
2. 两份 recovery 镜像均不带内核，槽 b 的 `boot_b` 当前是诊断镜像。原厂内核配 TWRP 只是候选方案。先核实镜像来源、槽 b 配套分区兼容性、现状备份与回退路径。第三方恢复环境有高权限，可能自行挂载分区或写日志；只读采集脚本不能保证恢复环境自身只读。未另行授权不得写 `recovery_b`。
   **2027-01-01 实测**：TWRP 3.7.1_16 用 `boot_a` 的原厂内核从槽 a 正常启动（不需要槽 b，见第 8 节）；它把 `/metadata`（`sda21`）挂为读写存放自己的文件，`/data` 未挂载、未解密。
3. **只有已处于可信、获准的 root TWRP 时**，才可从设备仓库运行 `python3 -I scripts/gpt-dump.py --main sda --out ../evidence/gpt-dump`。该命令不挂载、不推送、不写设备；仅连接机主的可信电脑。必须验证同一 UFS 控制器的 LUN 0–5、`userdata` 位置和六组主备 GPT。任一异常均停止，不能把不完整目录用作备份。
   ✅ 2027-01-01 E14 已执行：`--adb /opt/homebrew/bin/adb --main sda --out ../evidence/gpt-snapshot-2027-01-01-e14`，六盘主备验证通过，与 E13 的手工导出逐字节一致。
4. **离线**：`python3 -I scripts/gpt-split.py show --dump ../evidence/gpt-dump` 复核几何。`plan` 仅供比较；输出不附带写入器或 `plan.env`。校验清单能发现缺失或损坏，不是独立的身份认证。目录含原始 GPT，备份还含硬件序列号，均留在 Mac 私有目录。
   ✅ 已对真实快照执行 `plan --size-gib 64`：`unixnu` LBA 107233024–124010239（条目 24），`userdata` 464.146 → 400.145 GiB，末尾余量 1,028,096 字节。`check-gpt-root.py --dump`：内容 PASS，几何因尚无 `unixnu` 被拒绝。

**不能直接换一个 ESP 上的 EFI 应用就宣称全程只读。** E8 查到现有固件在进入应用前可能对校验失败的 GPT 副本尝试写回修复（`RISK.md` 第 1 条）。这不是本机发生过写回的证据；在离线排除这条路径前，不用现有固件做严格只读采集。

**不运行 `gpt-write.sh`。** 它没有处理 F2FS，不能可靠排除活动的加密映射，且无法用完整新表或旧表的匹配条件恢复中途断电造成的混合状态。未验证文件系统缩容、独立备份、故障恢复和机主授权前，既不缩分区，也不格式化。

## 7. 阶段 3：独立 GPT 诊断固件（不依赖 Recovery）

**状态（2027-01-01）：这条路线已弃用，改走第 8 节的 TWRP 流程。** [E12 第二次上机](evidence/e12-gpt-probe-boot2-2027-01-01.txt)：修复版 `c4b35993…` 走到早期入口、六个 LUN 全部识别，停在 `V22`——我的严格校验拒绝了真机的 LU4 表（原因是高通 `last_parti` 结束标记，错误码没有显示）；停点路径请求关机却变成反复重启，机主用组合键回 fastboot。**`boot_b` 现为 `c4b35993…`，切 b 前必须重刷。** 以下保留为记录。

**[E10 上机失败](evidence/e10-gpt-probe-boot1-2027-01-01.txt)：`boot_b` 留有 `b26581a1…`，不要再切到 b 启动它。** 该版移除标准分区发现，厂商 `PILDxe` 报读分区失败及 `Calling target panic`。机主已回到槽 a。`c7c2a128…` 和 `b26581a1…` 均不可再用于测试。下面是诊断流程的要求，不是对任何新版的刷写授权。启动 3 的回退副本为 `images/firmware-run5/boot.img`（1,232,896 字节，`aed1970a…`），需另行确认才可刷回；它不用于严格只读备份。见 [E9](evidence/e9-gpt-probe-host-2027-01-01.txt)。

**[E11 新候选](evidence/e11-gpt-views-host-2027-01-01.txt)**：`images/gpt-probe-c4b35993c97d/boot.img`，847,872 字节。`V10` 查询 LU4，`V11` 表示为原厂组件发布只读视图。`V20`–`V27 STOP` 表示早期失败，记录编号和 LU 位图，不反复重启。`000-001` 表示进入诊断显示，`000-002` 为六盘齐全，`000-003` 为两次采集一致。实际录像必须在重启前就开始，不能只拍最后一屏。

- 先确认机主在场、备份可用、另一台设备可离线录像、供电和温度正常。核实唯一设备、当前槽 a 已成功可启动、更新快照 `none`、当次 `unlocked:yes`、`boot_b` 容量和文件哈希。每一条重启、刷写和切槽命令都单独确认。只考虑对 `boot_b` 的临时替换和必要的槽位标记；不写 `rawdump`、`recovery*`、`misc`、GPT 或 `userdata`。
- E11 早期先核实 LU4，两次验证分区表。只向原厂组件提供 `abl_a/b` 和 `featenabler_a/b` 的只读接口，取原始内容供原厂加载和验证，不导出这些分区的数据。只有具备预期厂商路径的 LU0–5 全部出现，且两次采集相同才导出 GPT。标准自动修表路径已移除，但闭源驱动、槽位元数据和启动行为不是全局写保护。不要把诊断镜像当作备份完成的证据。
- 开机前开始录制整屏，保持二维码四周完整、对焦清晰，尽量录满两轮。页码为 `当前页-总页数`，红字 `E编号-详情` 表示停止。`E02` 为 LUN 不齐，详情为十进制位图；`E03` 为设备身份或几何异常；`E11`–`E16` 为采集错误，详情为 LU 号。记录错误码即可，不反复重启。
- 诊断入口设置约 100 秒的显示计时，结束请求关机，**不是自动回槽**。计时器不能处理入口前或驱动里的卡死。全程看护；启动测试发热、卡住或接近 3 分钟时长按电源结束，随后音量下 + 电源进 fastboot。测试结束先逐条确认回 a、正常启动并复查。恢复 `boot_b` 的原 UEFI 如有需要也须另行确认。
- 录像包含私有磁盘标识，只用本机原文件，不发送到聊天、网站或公开仓库。Mac 端 `python3 -I scripts/gpt_uefi.py --video <绝对路径> --out ../evidence/gpt-uefi-<新编号>`。全量通过后，用 `gpt-split.py show --dump <目录>` 核实，再离线预览。槽位元数据可能已变化，不能直接把历史备份写回。
- `python3 -I scripts/check-gpt-root.py` 只检查 SHNGROOT 内容与容量预算。`--dump` 只接受真实采集格式，不接受预览。不能把默认指向 Flyme `userdata` 的上游命令用于本机；尚无可刷目标。

## 8. TWRP 会话（2027-01-01 E13/E14/E15 三次实测；上游 UniXNU 的做法）

TWRP 从**槽 a** 启动，内核用 `boot_a` 的原厂内核，不切槽。写入只有两条，逐条确认，会后都要恢复。手机先关机 → 音量下 + 电源进 fastboot。

| 步骤 | 命令 | 说明 |
|---|---|---|
| 预检 | 只读 `getvar` | `unlocked: yes`、`current-slot: a`、**`slot-successful:a: yes`**（这样即使 TWRP 启动失败反复重启，也不消耗槽 a 的重试计数）、`snapshot-update-status: none`、电量；四个镜像按大小和 SHA-256 核对 |
| ① | ⚠️ `fastboot flash recovery_a ~/Downloads/魅族21Note-TWRP刷入工具/twrp_Meizu21Note.img` | 104,857,600 字节，`478fb108…`，= 分区大小。正常开机不读 `recovery_a` |
| ② | ⚠️ `fastboot flash misc <同目录>/misc.bin` | 8,192 字节，`837cb829…`，`boot-recovery` + 全零。临时命令字段 |
| ③ | ⚠️ `fastboot reboot` | 进 TWRP 3.7.1_16-Meizu_21Note。全程不要点 Wipe / 格式化 / Advanced wipe |
| 工作 | `adb`（状态 `recovery`，uid 0） | TWRP 自己把 `/metadata` 挂为读写。E15 实测：没人在手机上操作时，TWRP **自动解密并把 `/data` 挂为读写**（`dm-10`，先跑了一遍 `fsck.f2fs`，无报错）；E13/E14 时 `/data` 未挂载。所以一次 TWRP 会话并不是「数据分区完全没动过」——挂载本身是正常的文件系统状态变化，等同 Flyme 开机。会话里的脚本只读（`dd if=`、`scripts/gpt-dump.py`、第 9 节的上游工具） |
| ④ | ⚠️ `adb reboot bootloader` | 回 fastboot（`adb reboot` 不清 misc 里的命令） |
| ⑤ | ⚠️ `fastboot flash recovery_a ~/Projects/m2468/flyme-pkg/MEIZU21NOTE_IMAGE/images/recovery.img` | 原厂 recovery，104,857,600 字节，`ea6bba56…` |
| ⑥ | ⚠️ `fastboot flash misc <8 KiB 全零镜像>` | `9f1dcbc3…`，清除命令 |
| ⑦ | ⚠️ `fastboot reboot` → 核对 Flyme | `sys.boot_completed=1`、`ro.boot.slot_suffix=_a`，等它完全开机 |

出问题时：TWRP 起不来或反复进 recovery → 长按电源 10–15 秒，音量下 + 电源回 fastboot，执行 ⑤⑥。每次 fastboot 写入前客户端会先打印一行 `Fetching super … FAILED`（本机不支持 fetch），与写入无关，看 `Writing '…' OKAY`。

本机实测数据：TWRP 把 `sys.boot_completed` 也设为 1（上游 `twrp.sh` 用它判断「不在 Android」，在这台 TWRP 上会停；`scripts/dual_sys` 的适配副本两处守卫同时接受 `/system/bin/recovery`）；adb 状态是 `recovery`；自带的 `sgdisk` 不支持 `-v`；有 `fsck.f2fs`，没有 `mkfs.f2fs` / `resize.f2fs`。

## 9. F2FS 探测与上游 dual_sys 流程（E15 只读实测；E16 首次失败；**E17 已完成 256 GiB 真正分区**）

> **E17（2027-01-01 17:44–19:27）：真正分区（256 GiB）完成并验证。** 新会话 TWRP 起初解不开 metadata（QSEE/RPMB 启动竞态：`setprop ctl.restart vendor.qseecomd` + `setprop ctl.restart recovery` 恢复 /data 挂载）；`fsck.f2fs -a` 清 E16 的 `CP_FSCK_FLAG`。E16 失败的根因是 **pinned 文件**：`/data/vendor/SPay_…` 的 2 GiB 文件 inode 6457 `i_inline=0x61`（含 `F2FS_PIN_FILE`），本机 TWRP 的 android13-5.15 `f2fs_gc_pinned_control()` 遇 pinned 即停止该段 GC。经机主确认清掉该 inode 的 PIN 位（`0x61→0x21`，注意 inode 可能被搬块：以 NAT 当前地址为准）后，`apply r6` 的 F2FS 缩容成功（121,673,107 → 54,563,731 块）；停在卸载检查（TWRP 自动挂回 `/sdcard`），按上游中断表正常 `umount /sdcard`、`f2fs-shrink offline` 通过后写完备份 GPT（LBA 124010491）+ 主 GPT（LBA 0），每步读回。`verify r6`：`PASS: GPT copies, kernel partition ranges and mounted F2FS size match the plan`。`userdata` 208.145 GiB（LBA 2337384–56901375），`unixnu` 256.000 GiB（LBA 56901376–124010239，sda24，未格式化）。已恢复原厂 recovery/misc，Flyme 槽 a 正常（19:26:38 开机）。[E17](evidence/e17-split-2027-01-01.txt)。阶段 D（刷根镜像）仍待做。

上游流程：`docs/zh/porting/dual-system-partition.md`（UniXNU `58fd80fd…`）。本仓库的副本 `scripts/dual_sys/` 只多两行守卫（`m2468-adaptation.patch`），`gpt.py` / `f2fs-shrink.c` 与上游逐字节相同。

1. **辅助程序**：GitHub Actions 的 `dual-sys-helper` 工作流在 arm64 runner 上把上游 `f2fs-shrink.c` 静态编译成 aarch64（run 53105866257：783,608 字节，`837749e0…`，自检与上游 12 个测试在 runner 上通过）。本机没有 Linux 交叉工具链，zig 等下载只有 10–170 KB/s。
2. **探测（只读，E15 已做）**：TWRP 会话（第 8 节 ①–③）后，在 Mac 上运行 `python3 scripts/dual_sys/partition.py --adb /opt/homebrew/bin/adb inspect`，再 `plan --size-gib 64 --helper <f2fs-shrink> --output <私有新目录>`。`plan` 只把约 1 MiB 的包推进手机内存 `/tmp`，在手机上校验哈希并跑 `twrp.sh check`，输出 `CHECK OK; no filesystem or GPT writes`。先手动跑一次 `f2fs-shrink probe /dev/block/by-name/userdata` 并保留 stderr——上游 `partition.py` 会吞掉 helper 的报错文本。
3. **E15 结果**（`evidence/e15-f2fs-probe-2027-01-01.txt`）：`/data` = `dm-10` 仅覆盖 `sda23`，尺寸与 GPT 条目一致（498,373,046,272 字节）；F2FS 4096 字节块、每段 512 块、每 section 1 段、单设备、非 zoned，`block_count` 121,673,107；原厂 fstab 自带 `checkpoint=fs,resize,fscompress`；运行中的 5.15.119 内核有 `f2fs_resize_fs`。64 GiB 方案：`unixnu` LBA 107,233,024–124,010,239，F2FS 121,673,107 → 104,895,379 块（上限 104,895,640），要移走 16,777,728 块，空闲 119,184,573 块。
4. **真正分区（`partition.py apply`；机主 2027-01-01 已定 `unixnu` = 256 GiB、不再备份；**E16 首次尝试失败，E17 已完成**）**。下面是整轮的操作顺序，每一步单独确认（AskUserQuestion，选项文字「选这项即确认执行 …」），不链式执行。所有私有脚本在 `~/Projects/m2468/m2468-gpt-lab.8AjVpfYB/`，日志目录固定为 `~/Projects/m2468/evidence/e16-split-2027-01-01/`（已建，含 `misc-zero.bin`）；序列号一律脱敏。
   **目标几何**（真实快照 `gpt-split.py plan --size-gib 256` 离线预览，`evidence/gpt-preview-2027-01-01-256gib/`）：`unixnu` LBA **56,901,376–124,010,239**（条目 24，274,877,906,944 字节 = 256 GiB 整），`userdata` LBA 2,337,384–56,901,375（464.146 → **208.145 GiB**，223,494,111,232 字节），末尾余量 1,028,096 字节不变；F2FS 121,673,107 → 54,563,731 块（上限 54,563,992；移走 67,109,376 块；已用 9.8 GB）。`plan` 的输出必须和这些数字逐字一致，否则停。
   **阶段 A — TWRP 会话（需机主重新批准）**：① 机主关机 → 音量下 + 电源进 fastboot，说「已进入 fastboot」；② `python3 -B e16_checks.py`（只读预检：`unlocked` yes、槽 a、`is-userspace` no、`slot-unbootable:a` no、`snapshot-update-status` none、电量 OK、`recovery_a` 100 MiB / `misc` 1 MiB / `boot_*` 96 MiB、**`slot-successful:a` = yes**）；③–⑥ 逐条：`e16_step.py 01-flash-twrp.txt flash twrp-recovery`（`fastboot flash recovery_a` ← TWRP `478fb108…`，104,857,600 字节）→ `e16_step.py 02-flash-misc.txt flash misc-cmd`（`fastboot flash misc` ← `837cb829…`，8,192 字节）→ `e16_step.py 03-reboot.txt reboot`（`fastboot reboot`；注意 `reboot` 不带 `returning` 参数）→ `python3 -B e16_split.py wait`（等 TWRP root adb 和 TWRP 自己挂好 `/data`，最多 4 分钟）。
   **阶段 B — 方案与执行**：⑦ `python3 -B e16_split.py plan ~/Projects/m2468/tools/f2fs-shrink-aarch64-53105866257/f2fs-shrink`（只读：`inspect` + `plan --size-gib 256`，推 bundle 到 recovery `/tmp/unixnu-dual-<id>`，`twrp.sh check` 必须 `CHECK OK`；日志 `01-plan.txt`、`02-plan-summary.txt`，末行必须 `MATCH`）；⑧ **`python3 -B e16_split.py apply <同上 helper> --phrase-approved`** — 真正的写，向机主确认后再跑：`partition.py apply --size-gib 256`（重新生成方案到 `applied-256gib/`，主机 stdin 喂确认短语 `<序列号> unixnu 274877906944`，recovery 端 `twrp.sh apply` 再核一次）。它按顺序做：复核上传文件/设备/内核/GPT → 内核 `F2FS_IOC_RESIZE_FS` 缩容 → 检查两份超级块都在新 `userdata` 范围内 → 卸载 `/data`（拒绝残留挂载）→ **先写备份 GPT 再写主 GPT**，每步读回，主机再复核两份表。`metadata` 不动。**只跑一次、不设超时、不重试**（内核搬 section 可能要几分钟，期间保持供电、不碰 TWRP）。成功标志：`03-apply.txt` 末尾 `GPT readback passed`。
   **阶段 C — 验证与恢复**：⑨ `e16_split.py reboot-recovery --approved`（`adb reboot recovery`，刷新分区表；单独确认）→ `e16_split.py wait` → ⑩ `e16_split.py verify`（`partition.py verify --plan applied-256gib/plan.json` + 只读：`/dev/block/by-name/unixnu` 存在、两分区字节数、`df /data`、`ls /data`、读一个 ≥1 MiB 文件的前 1 MiB 算哈希；日志 `04-verify.txt`）；⑪–⑭ 逐条：`adb reboot bootloader`（离开 TWRP，不清 BCB）→ `e16_step.py 05-flash-stock-recovery.txt flash stock-recovery`（原厂 `recovery_a` ← `ea6bba56…`）→ `e16_step.py 06-flash-misc-zero.txt flash misc-zero`（全零 `9f1dcbc3…`）→ `e16_step.py 07-reboot.txt reboot` → `python3 -B e16_flyme.py 08-flyme.txt`（等 `sys.boot_completed=1`、槽 `_a`；切槽后 adb 可能 4–5 分钟才回来）。**Flyme 起来并且 /data 可用，才算分区成功**——这一步就是上游说的「再测试 Android 启动」。
   **中断处理（上游规则）**：任何一步停了，先 `python3 -B e16_split.py stage`（只读：recovery bundle 的 `stage` 标记、`apply.log`、`dmesg` 尾部），再按最后完成的操作判断：F2FS 缩容失败 → GPT 未动，查文件系统和内核日志；已缩容、卸载失败 → GPT 未动，查占用，**不强制/懒卸载**；已开始写备份 GPT → 两份表可能不一致，**保持 recovery 运行，重启前检查两份原始数据**；两份 GPT 都读回成功 → `reboot recovery` 后 `verify`。**绝不删除会话锁重跑 `apply`**；Data 读不出来**不要格式化**。
   **阶段 D — 刷 macOS（下一步；全部单独确认；流程同第 2、3 节）**：⑮ 进 fastboot，预检 → ⑯ `fastboot flash unixnu ~/Projects/m2468/images/root-unixnu-256gib/userdata-root.sparse.img`（Android sparse，17,003,063,536 字节，展开 = `userdata-root.img` 17,603,493,888 字节 sha256 `35b1c581…`，上游 `make-android-sparse.py` 转换并展开比对一致；**原始镜像会让主机的 fastboot `std::bad_alloc`**；约 17 GB，rawdump 256 MiB 用 6 s，预计数分钟）→ ⑰ `fastboot flash boot_b ~/Projects/m2468/images/firmware-run5/boot.img`（启动 3 的固件 `aed1970a…`，1,232,896 字节；刷写会把槽 b 复位为 `unbootable:no` / `retry-count:7`）→ ⑱ `fastboot flash rawdump <UniXNU/out/m2468/macos-27.3-26C5035r/m2468_macos/payload/payload.img>`（`6558bdb3…`，268,435,456 字节 = 256 MiB；内核 `e3a03cb6…` 带 `kernel.macho.vroot`，参数 `native-source-storage=1 native-ufs-root=1`）→ ⑲ `fastboot --set-active=b` → `fastboot reboot` → 启动测试 ≤ 3 分钟、录像/拍照（拍全屏，含右下角探针标记）。期望：比启动 7 的 `Waiting on <dict … IOMedia … UUID 84581E99-…>` 更进一步——`SourceStorage: UFS started…`、根窗口发布、`Got boot device`；若 `SourceStorage: UFS start failed (root step N)` panic，文本会带阶段/窗口/策略裁定（vermeer 第一次就停在这里，它的经验：步骤 1、2 过了说明 UFS 传输和按名找 `unixnu` 都对）→ ⑳ 长按电源 10–15 秒 → 音量下 + 电源 → `--set-active=a` → `reboot` → 等 Flyme 完整启动。
5. **不要做**：`Data` 读不出来时不要格式化；`unixnu` 在写入根镜像前保持未格式化；不要用上游构建报告里默认指向 Android `userdata` 的命令写镜像。
6. **内核侧接线与本地重建（不动手机，2027-01-01 已编译通过）**：设备仓库的 `drivers/ShengUfs/` 副本在 LUN 0 的 GPT 里按名字找 `unixnu`（`RootLayout.h` 的 `NATIVE_UFS_ROOT_PARTITION`，不回退 `userdata`），并导出 `native_ufs_root_diagnostics()` 供 `package/SourceStorage.cpp` 的 panic 文本用；`board.toml` 的 `[userdata]` 是机主定的 256 GiB 几何（LBA 56901376–124010239；内核不读它，按名字找 `unixnu`），内核参数 `native-source-storage=1` / `native-ufs-root=1`，`[payload] root_policies` 指向存储归档产出的 `root-policies.bin`。重建顺序（`cd UniXNU`，`DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer`，venv 3.12，`UNIXNU_UNIQUE_CHIP_ID` 取 `/tmp/ghapi/.seed-local`）：① `python3 ./unixnu defconfig m2468_macos_defconfig -D ../Meizu21Note2MacOS --os macos-27 --uefi ../uefi-m2468`——**`build kernel` 不重新合并 defconfig**，改了 `configs/` 不先跑这步，新开关静默不生效（`PITFALLS.md` 67）；② 一次性：`make-root-policies.py`（上游，需要 iOS SDK 路径；私有目录 `e16_policies.py` 做：切窗口 → 核对 SHA-256 → 签名 → C 验证器逐块验证），产出 `UniXNU/build/verified-root-<窗口>/{manifest.bin,hashes.bin,…}` 和仓库里的 `scripts/policies/macos-27.3-26C5035r/<窗口>/{manifest.header.bin,trusted-key.bin,verification.json}`；③ 把 `UniXNU/build/verified-root-{OS,SystemOS,App,host}` 链进 `<tree>/build/`（`prepare` 走 local 分支全量复核），构建一次后在 `<tree>/build/verified-root-26C5035r/<窗口>/manifest.bin` 链到 `UniXNU/build/verified-root-<窗口>/manifest.bin`（builder 无条件读它，`PITFALLS.md` 68）；④ `python3 ./unixnu build kernel payload -D … --os macos-27 --gpu-backend native --uefi ../uefi-m2468`（约 2–5 分钟）。核对：`xcrun nm kernel.macho | grep -E "_native_source_storage_start|_native_ufs_source_create|_native_ufs_root_diagnostics|_boot_log_rounds"` 各一次；`strings kernel.macho | grep -c "no userdata partition"` 为 0；`mcopy … kernel.macho.vroot` 1712 字节、`VROOTB01` 三个头与仓库一致。
7. **根镜像（2027-01-01 已按 256 GiB 几何重建，未刷写）**：`python3 ./unixnu build userdata -D … --os macos-27 --uefi … --object OS.vroot=UniXNU/build/verified-root-OS/hashes.bin --object SystemOS.vroot=… --object App.vroot=…`（解密缓存在 `UniXNU/out/ipsw/26C5035r/`，约 4 分钟；先 `--dry-run`）。结果 `SHNGROOT v2` 17,603,493,888 字节 `35b1c581…`（镜像字节与 64 GiB 版完全相同，记录里 `userdata_bytes` = 274,877,906,944）：三窗口 + 三张块表对象（4096 B / flags 3）。`python3 scripts/test-gpt-root.py`（20 项）→ `python3 scripts/check-gpt-root.py`（CONTENT PASS，三个 `.vroot` 的 SHA-256 = 已提交签名头的 table hash；候选容量 64 / 256 GiB，256 GiB 在镜像、4 MiB 保护、1 GiB 日志、32 GiB Data、1 MiB overlay 之后**余 206.6 GiB**）；`--dump <真实快照>` 只在手机上有了 `unixnu` 之后才能做几何核对。**刷写用 sparse 版本**：`python3 UniXNU/scripts/make-android-sparse.py <raw> ~/Projects/m2468/images/root-unixnu-256gib/userdata-root.sparse.img`（上游转换器，展开后与原镜像 SHA-256 比对一致：17,003,063,536 字节、4,297,728 块、188,678 块段）。上游报告的 `flash_command` 是 `fastboot flash userdata …`——**本板绝不执行**，镜像只刷 `unixnu`（第 4 条阶段 D）。
