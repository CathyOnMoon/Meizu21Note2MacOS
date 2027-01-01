# AI 助手安装流程（AGENT-INSTALL）

> 给 AI 编程助手的执行手册：在**魅族 21 Note（m2468 / M468Q，Flyme 保留在槽 a）**上装出可以启动 macOS 27.3 的
> UniXNU 双系统。本页只给**决策顺序**：每一步写清检查什么、跑什么命令、成功长什么样、什么时候必须停下来问机主。
> 细节、参数和错误处理在 [FLASHING.md](FLASHING.md)、[PITFALLS.md](PITFALLS.md)、[RISK.md](RISK.md)、[STATE.md](STATE.md) 里。

本仓库当前进度（2027-01-01）：阶段 1 固件菜单 ✅、阶段 2 内核文字上屏 ✅、阶段 3 分区（`unixnu` 256 GiB）✅、
**阶段 D（刷根镜像并首次启动）是下一步**。其它用户从一台原始 Flyme 手机开始，按本页从第 0 步走到第 4 步即可。

---

## 做法（助手与机主的契约，先读）

**每次写分区前都必须让机主明确点头**：给出确切命令、当前槽位、分区大小、镜像大小和 sha256，等机主答复后再执行。
一条写命令单独确认，**不要把 flash 和 reboot 链在一起**。任何测试结束都把手机回槽 a（`fastboot --set-active=a` 单独确认）
并让 Flyme 完整开机一次。

**硬规则（违反任何一条都停下来问机主，不要自行决定）**

- 常设允许写的分区只有 **`boot_b`** 和 **`rawdump`**。TWRP 会话内可写 `recovery_a` + `misc`（需机主逐轮批准，会后必须刷回原厂
  `recovery_a` 并清零 `misc`）。分区分好后可写 **`unixnu`**（每轮单独确认）。
- **绝不写、擦除、格式化**：`boot_a`、`vendor_boot*`、`dtbo*`、`init_boot*`、`super`、`metadata`、`userdata`、`modem*`、
  `xbl*`、`abl`、`tz`、`persist`、`fsc`/`fsg`、`modemst*`、`recovery_b`、`misc`/`recovery_a`（仅在批准的 TWRP 会话例外）。
- 绝不 `fastboot flash userdata`；绝不格式化 `/data`（读不出来时不要格式化）；绝不运行 `gpt-write.sh`。
- 上游 `partition.py apply` 每轮 TWRP 会话**只跑一次、不重试、不删 `/tmp/unixnu-dual.lock`**；中断后按 [FLASHING.md](FLASHING.md) §9
  中断表停下检查，不要猜。
- 每次写之前先 `fastboot getvar unlocked` 必须是 `yes`（历史答案不作数）、`current-slot` 为 `a`；读回校验（大小 + sha256 /
  `cmp`）通过后才算写完。
- 手机数据：改 GPT / 缩 F2FS 不可逆。动手前提醒机主备份；本机没有 9008/EDL 救砖手段（已告知过，GPT 轮前再提醒一次）。
- 序列号、chipid、平台种子不进日志、不进聊天输出（日志里用 `[serial]` 代替；`adb` 一连就会打印序列号）。
- 长命令放后台、`tee` 到日志文件，不要中途打断（打断的安装可能留下半状态）；等它自己结束再读日志。
- 遇到错误先按 [PITFALLS.md](PITFALLS.md) 查，不要猜；不确定就停下来问机主。

**正常静默时间**（这些时间段没输出是正常的，不要打断）：

| 步骤 | 可能静默多久 |
|---|---|
| 固件/内核 CI 构建（Actions） | 10–25 分钟（另加排队） |
| 本地 `unixnu build kernel payload` | 2–5 分钟（增量约 1 分钟） |
| `fastboot flash unixnu`（17 GB sparse） | 几分钟（≤ 10 分钟） |
| `partition.py apply` 的 F2FS 缩容 | 几十秒到几分钟（搬几十万块时约 70 秒） |
| 内核启动测试 | 最多 3 分钟（有人看护；固件/内核无温度管理） |
| 首次 Flyme 启动（缩小后的 userdata） | 最长约 4 分钟 |

**隐私**：仓库不含任何 Apple 文件与设备身份；镜像只对应机主自己的 seed，不要外传。

---

## 第 0 步：问清楚

动手之前先确认这 7 件事（默认值写括号里）：

1. **机型**：只支持魅族 21 Note，代号 `m2468`，型号 `M468Q`（SM8550 / 骁龙 8 Gen 2）。别的机型不要套用本流程。
2. **系统版本**：Flyme 12.7.0.0A / 构建号 `1764665171`（实测基线：Android 16）。不是这个版本时 GPT 布局、F2FS 几何可能不同，先只读核对。
3. **存储版本**：512 GB（已实测）。256 GB 未验证。
4. **现在到哪一步**（决定从第 3 步哪一小节开始）：
   - A 全新 Flyme、未解锁 → 先解锁（见 FAQ），再走 3.1 起全部；
   - B 已解锁、未刷过 → 3.1 → 3.2 → 3.3 → 3.4；
   - C 已刷固件/载荷（做过阶段 1–2）→ 3.3；
   - D 已分区（有 `unixnu`）→ 3.4；
   - E 已有 macOS 想升级/换载荷 → 见 `FLASHING.md` / `STATE.md`。
5. **bootloader 是否已解锁**：以 `fastboot getvar unlocked` 为 `yes` 为准。魅族 21 Note **没有官方解锁**（第三方途径，会清空数据）。
6. **数据备份**：提醒机主 Flyme 自带备份要最新、重要数据已导出；分区（3.3）会改 GPT 并缩 F2FS，不可逆。
7. **平台种子**（`UNIXNU_UNIQUE_CHIP_ID`）：机主 chipid 的（约定取 SHA-256 前 8 位十六进制），放 `UNIXNU_UNIQUE_CHIP_ID` 环境变量或仓库
   Secret，**不要写进仓库**。以及 `unixnu` 大小（本机已定并实测 **256 GiB**；其它大小按 `gpt-split.py plan --size-gib N` 预览后再定）。

---

## 第 1 步：检查电脑和手机

电脑（macOS 推荐；Linux 也可，命令相同）：

```sh
python3 --version            # ≥ 3.11（本机用 3.12 venv）
fastboot --version
adb version
ls ../UniXNU ../uefi-m2468 ../UniXNU-sm8550-common   # 三个配套 checkout（见 README 构建）
```

手机进 fastboot（关机 → 按住音量下 + 电源直到出现 FASTBOOT），接原装线，然后只读检查：

```sh
fastboot devices
fastboot -s SERIAL getvar unlocked 2>&1
fastboot -s SERIAL getvar current-slot 2>&1
fastboot -s SERIAL getvar is-userspace 2>&1
fastboot -s SERIAL getvar slot-successful:a 2>&1
fastboot -s SERIAL getvar battery-voltage 2>&1
fastboot -s SERIAL getvar partition-size:boot_b 2>&1
fastboot -s SERIAL getvar partition-size:rawdump 2>&1
fastboot -s SERIAL getvar partition-size:recovery_a 2>&1
fastboot -s SERIAL getvar partition-size:misc 2>&1
```

观测 → 动作：

| 观察 | 动作 |
|---|---|
| `unlocked: yes`、`current-slot: a`、`is-userspace: no` | 继续 |
| `unlocked: no` | 停下，让机主先解锁（无官方途径，见 FAQ） |
| `current-slot: b` | `fastboot -s SERIAL --set-active=a`（单独确认）→ `fastboot -s SERIAL reboot`，确认回 Flyme 槽 a |
| `is-userspace: yes` | `fastboot -s SERIAL reboot bootloader` 回到 bootloader fastboot，重新检查 |
| `battery-voltage` < 4000 mV 或电量 < 50% | 停下，先充电 |
| 分区大小：`boot_b` 0x6000000（96 MiB）、`rawdump` 0x10000000（256 MiB）、`recovery_a` 0x6400000（100 MiB）、`misc` 0x100000（1 MiB） | 不符就停下，哪台手机/固件版本不对 |
| 没有设备 | 让机主重新进 fastboot / 检查线 |

写完任何一步后回槽 a：`fastboot -s SERIAL --set-active=a` → `fastboot -s SERIAL reboot`（各单独确认），等 Flyme 完整开机
（`adb shell getprop sys.boot_completed` 为 `1`，且 `ro.boot.slot_suffix` 为 `_a`）。

---

## 第 2 步：构建或取得镜像

**推荐 GitHub Actions**：仓库 → Actions → `images` → Run workflow，`tier` 选 `kernel`
（要含 `esp.img` 和内核；固件档 `firmware` 只给 `boot.img`）。平台种子放仓库 Secret `UNIXNU_UNIQUE_CHIP_ID`。
产物保留 3 天，下载后删除 Actions 运行记录（含单台手机的身份）。按 [FLASHING.md](FLASHING.md) §3 核对：
`SHA256SUMS`、`scripts/check-images.py <dir> --absent PmicDxe,SpmiResetDxe`、
`scripts/check-adt.py --kernel <kernel> --ramdisk <data.dbr>`、mtools 列 `esp.img`。

**本机**（macOS，Homebrew `llvm lld dtc mtools`，Python ≥ 3.11 venv，Xcode 27.3，`brew llvm/lld` **不要放进 PATH**）：

```sh
cd Meizu21Note2MacOS
scripts/make-images.sh --dry-run --uefi ../uefi-m2468
scripts/make-images.sh --uefi ../uefi-m2468                # boot.img + SILICIUM_UEFI.fd
scripts/make-images.sh --uefi ../uefi-m2468 --kernel --init-data
# 产物：../UniXNU/out/m2468/macos-27.3-26C5035r/m2468_macos/images/ 与 payload/
```

本流程用到的三份镜像（本机实测哈希，供对照；你自己的构建以 `SHA256SUMS` 为准）：

| 镜像 | 大小 | sha256 前 8 位 | 写到哪里 |
|---|---|---|---|
| `boot.img`（启动 3 固件 `uefi-m2468 b20169d`） | 1,232,896 B | `aed1970a…` | `boot_b` |
| `payload.img`（`esp.img`：`unixnu.toml` + `kernel.macho` + `.adt` + `.vroot` + 信任缓存 + Data 种子） | 268,435,456 B（256 MiB） | `6558bdb3…` | `rawdump` |
| `userdata-root.sparse.img`（Android sparse；展开 = `userdata-root.img` 17,603,493,888 B `35b1c581…`，`SHNGROOT v2` + 三张 `.vroot` 块表） | 17,003,063,536 B | `01e4bebb…` | `unixnu` |

> 内核档构建的产物（`kernel.macho e3a03cb6…`）必须带存储接线：`drivers/ShengUfs` 按名找 `unixnu`、`root_policies`、`RamBlock`、
> 内核参数 `native-source-storage=1 native-ufs-root=1`。缺任何一样，阶段 D 启动会停在 `Waiting on <dict … IOMedia …>`。
> `board.toml` 的 `[userdata]` 是编译期几何（`first_lba/last_lba` 要与你的 `unixnu` 一致；内核按名字找分区，不读它）。

---

## 第 3 步：按手机状态执行

> 每一步写命令都要机主确认；命令里的 `SERIAL` 替换成 `fastboot devices` 显示的真实序列号（不要用 export 的环境变量）。

### 3.1 固件第一次点亮（只写 `boot_b`）

```sh
shasum -a 256 -c images/SHA256SUMS
# 逐条确认后：
fastboot -s SERIAL flash boot_b images/boot.img
fastboot -s SERIAL --set-active=b
fastboot -s SERIAL getvar slot-unbootable:b      # 必须是 no
fastboot -s SERIAL reboot
```

**期望**：先是 UEFI 调试文字滚过，十几秒后 UniXNU 菜单盖上来（`UniXNU version 0.1.0`、`built-in configuration`、4 个动作项、
粉字 `no boot entry found`、倒计时 10 秒）。倒计时走完回 BDS 显示 `Failed to Find an Operating System!` 再 10 秒关机——
这是「还没放载荷」的正常收尾，不是故障。**固件没有温度管理：画面停住就是卡住，3 分钟内长按电源结束**（组合键回 fastboot）。

固件阶段的坑：去掉 `PmicDxeLa`（UPEFI 一碰 SPMI 就崩）与 `SpmiResetDxe`（SPMI 通道寄存器读就 external abort）；
菜单没有按键输入（`ButtonsDxe` 的 DEPEX 需要被去掉的 PMIC 协议）——这是已知现状，不要为此卡住。详见 [PITFALLS.md](PITFALLS.md) 31/34/37。

测试完 `fastboot -s SERIAL --set-active=a` → `fastboot -s SERIAL reboot` 回 Flyme，让它完整开机一次。

### 3.2 内核载荷（只写 `rawdump`；`boot_b` 保留 3.1 的固件）

```sh
fastboot -s SERIAL getvar current-slot          # a
fastboot -s SERIAL getvar partition-size:rawdump # 0x10000000
# 逐条确认后：
fastboot -s SERIAL flash rawdump images/esp.img
fastboot -s SERIAL --set-active=b
fastboot -s SERIAL reboot
```

**期望**：菜单列出 `macOS 27.3 (Meizu 21 Note)` 并倒计时自动进入 → 加载器交接文字（`kernel va … pa …`）→ 有 `vc-text=1` 时
内核日志上屏。**阶段 2（还没分区）**会停在 `Waiting on <dict … IOMedia … UUID 84581E99-…>`（内核等 macOS 系统卷），
60 秒后走 Recovery 路径停住；**不 panic、不 autoreset，长按电源 10–15 秒回 fastboot**。这是「还没做存储」的预期结果，
不要以为坏了。有蓝条/品红条和日志 = 内核跑起来了。判读详见 [FLASHING.md](FLASHING.md) §3。

**检查镜像的两条常见错**（都已在仓库修好，若自己改过 `board.toml` 请复查）：
`[payload.adt] packed_data_ramdisk = true`（否则 `returned: Bad Buffer Size`）；板级补丁 `zzzzz-m2468-sigp-recovered-assert.patch`
（否则次核上线 `cpu_common.c:946` 断言）。测试完回槽 a。

### 3.3 阶段 3：分出一块 `unixnu`（TWRP 会话，改 GPT，不可逆）

前置：机主重新批准 TWRP 会话（本轮只写 `recovery_a` + `misc`，会后刷回原厂 `recovery_a` 并清零 `misc`；逐条确认）；
`recovery_b` 永远不碰。先阅读 [FLASHING.md](FLASHING.md) §8、§9 与 [RISK.md](RISK.md) §1。

**第一次进入（每次新 TWRP 会话都做）**：

```sh
fastboot -s SERIAL flash recovery_a <twrp_Meizu21Note.img>     # 104,857,600 B, 478fb108…
fastboot -s SERIAL flash misc <misc.bin>                       # 8,192 B, 837cb829…（boot-recovery 命令）
fastboot -s SERIAL reboot
```

TWRP 3.7.1_16 起来后 `adb devices` 显示 `recovery`、`adb shell id -u` 是 `0`。**如果 `/data` 没挂上**
（`Unable to decrypt metadata encryption`、logcat `KEY_REQUIRES_UPGRADE -62` / `upgrade_key -8 INCOMPATIBLE_BLOCK_MODE` /
`rpmb read operation on invalid RPMB device`），是 QSEE/RPMB 启动竞态：

```sh
adb shell setprop ctl.restart vendor.qseecomd; sleep 2; adb shell setprop ctl.restart recovery
# 约 10 秒后 /data 会以 dm-10 挂载
```

**只读预检（必须全过）**：`adb shell id -u`=0、`ro.twrp.version` 以 `3.7.1` 开头、`/dev/block/by-name/userdata -> sda23`、
`/dev/block/by-name/unixnu` 不存在（还没分）、`dm-10` 只覆盖 `sda23`、`f2fs_superblock`（`dd if=/dev/block/dm-10 bs=4096 count=2`：
两块 superblock 的 `block_count` 均 121,673,107）、`/proc/kallsyms` 有 `f2fs_resize_fs`。

**先备份、先预览**：真实六盘主备 GPT 快照用 `scripts/gpt-dump.py`（[FLASHING.md](FLASHING.md) §8）留一份私有的；
离线预览用 `scripts/gpt-split.py plan --dump <快照> --size-gib <N> --out <私有目录>`。上游工具在 `scripts/dual_sys/`（与上游 `58fd80fd…`
只差 `m2468-adaptation.patch` 两行守卫）。

**计划**（只读；不改分区表；推约 1 MiB bundle 到 recovery `/tmp`）：

```sh
python3 scripts/dual_sys/partition.py --adb /opt/homebrew/bin/adb inspect
python3 scripts/dual_sys/partition.py --adb /opt/homebrew/bin/adb plan \
  --size-gib 256 --helper <f2fs-shrink-aarch64> --output <私有新目录>
```

`plan` 末尾必须是 `CHECK OK; no filesystem or GPT writes`；输出的 `unixnu` LBA 要与你的离线预览逐字一致（本机 256 GiB：
`unixnu` LBA **56,901,376–124,010,239**，`userdata` 464.146 → **208.145 GiB**，F2FS 121,673,107 → **54,563,731**，上限 54,563,992）。
**不一致就停**。helper 用 `.github/workflows/dual-sys-helper.yml` 在 arm64 runner 静态编译（或 Linux 交叉编译）。

**执行**（不可逆；**只跑一次、不重试、不设超时**；先让机主确认短语 <序列号> unixnu <字节数>）：

```sh
python3 scripts/dual_sys/partition.py --adb /opt/homebrew/bin/adb apply \
  --size-gib 256 --helper <f2fs-shrink-aarch64> --output <私有新目录>   # 在提示 Type exactly: 处输入确认短语
```

> 用管道驱动 `apply` 时，确认短语必须等 `Type exactly:` 出现后再写（早写会被 `prepare()` 的 adb 子进程吃掉 →
> `EOFError`；见到它会停在写之前，零变化）。E16 的教训，见 PITFALLS 72。

**中断/失败的现场处理**（上游中断表，见 [FLASHING.md](FLASHING.md) §9）：

| 停在哪 | 状态 | 处理 |
|---|---|---|
| F2FS 缩容失败 `errno=11` EAGAIN（`resize_fs failed, should run fsck to repair!`） | GPT 未动，F2FS 未变 | **本机已踩过的根因**：被 pinned 文件挡住——全盘只有 `/data/vendor/SPay_…`（inode 6457，2 GiB，`i_inline=0x61` 含 `F2FS_PIN_FILE 0x40`）；本机 TWRP 的 android13-5.15 `gc_data_segment` 遇 pinned 就早退。处理：卸载 `/data` 后按 **NAT 当前指向的 inode 块**把 `i_inline` 从 `0x61` 改 `0x21`（**只清 0x40，不要写成 0x41——0x20 是 EXTRA_ATTR**；inode 可能被搬块，先用最新 checkpoint 的 NAT 查块号），备份+读回，`fsck.f2fs --dry-run` 全 `Ok`。详细步骤与证据见 `docs/evidence/e17-split-2027-01-01.txt`、PITFALLS 76/79。若确认没有 pinned 文件，按 fsck → 查 dmesg 处理。 |
| F2FS 缩容失败后想立刻重试 | `SBI_NEED_FSCK` 已置，检查点带 `CP_FSCK_FLAG` | `umount /data/user/0`、`umount /data`、`umount /sdcard` 后跑一次**真正的** `fsck.f2fs -a /dev/block/dm-10`（输出 `No error was reported`，state 55→45），重新挂 `/data` 再 plan/apply。只读 `--dry-run` 不会清位。 |
| F2FS 已缩容，但 `twrp.sh apply` 停在 `STOP: userdata or a bind mount is still mounted` | GPT 仍是原表（`stage: F2FS resize verified; GPT still original`） | TWRP 自动把 `/sdcard` 挂回 `mapper/userdata`。**正常 `umount /sdcard`（不要强制/懒卸载）** → 跑 `f2fs-shrink offline <RAW> <OLD_BYTES> <EXPECTED_BLOCKS> <LIMIT_BLOCKS> <MAPPED>`（应 `VERIFIED`）→ 在同一 bundle 里按 `twrp.sh apply` 原文补完（先 `dd gpt-backup.after` 到 `BACKUP_LBA` → 读回 `cmp` → 再 `dd gpt-primary.after` 到 LBA 0 → 读回 `cmp` → `echo GPT complete and read back > stage`）。改表前先 `cmp` 主备表 == `before`。 |
| 已开始写备份 GPT | 两份表可能不一致 | 保持 recovery 运行，重启前检查两份原始数据；按上一条的 `dd/cmp` 读回。**绝不删 `/tmp/unixnu-dual.lock` 重跑 apply**。 |
| 两份 GPT 都读回成功 | 完成 | `adb reboot recovery` 刷新分区表，再 `verify`。 |

**验证 + 恢复原厂**：

```sh
adb shell 'reboot recovery'            # 单独确认；等 TWRP 重新挂好 /data（没挂就再做一次 qseecomd workaround）
python3 scripts/dual_sys/partition.py --adb /opt/homebrew/bin/adb verify --plan <私有>/applied/plan.json
# 期望：PASS: GPT copies, kernel partition ranges and mounted F2FS size match the plan.
adb reboot bootloader
fastboot -s SERIAL flash recovery_a <原厂 recovery.img>   # ea6bba56…，104,857,600 B
fastboot -s SERIAL flash misc <8 KiB 全零 misc-zero.bin>  # 9f1dcbc3…
fastboot -s SERIAL reboot
```

等 Flyme 完整启动（`sys.boot_completed=1`、槽 `_a`，首次可能要 ~4 分钟）；`/data` 现在变小（本机 208 GiB）但文件都在。
`/dev/block/by-name/unixnu -> sda24`、`userdata -> sda23`。**这一步成功 = 分区完成**。

### 3.4 阶段 D：刷根镜像与首次启动（分区成功后；本机的下一步）

前置：3.3 已 `verify PASS`，Flyme 已在缩小后的 userdata 上启动过一次；手机在 fastboot、`unlocked: yes`、`current-slot: a`。
**逐条确认，每条之间不要链式**：

```sh
# ⑯ 根镜像 → unixnu（只写 unixnu！绝不写 userdata；用 sparse，原始 17 GB 会把主机 fastboot std::bad_alloc）
fastboot -s SERIAL flash unixnu <UniXNU/out/.../images/root-unixnu-256gib/userdata-root.sparse.img>   # 17,003,063,536 B
# ⑰ 启动 3 固件 → boot_b（boot_b 里现在是废弃的 c4b35993… 诊断镜像，必须重刷）
fastboot -s SERIAL flash boot_b images/firmware-run5/boot.img                                        # 1,232,896 B aed1970a…
# ⑱ 存储接线 payload → rawdump
fastboot -s SERIAL flash rawdump <UniXNU/out/.../payload/payload.img>                                # 256 MiB 6558bdb3…
# ⑲ 切槽启动
fastboot -s SERIAL --set-active=b
fastboot -s SERIAL reboot
```

**期望**：菜单 → 加载器 → 内核日志。应越过启动 7 的 `Waiting on <dict … IOMedia …>`：出现 `SourceStorage: UFS started…` /
根窗口发布 / `Got boot device` / `BSD root: …`。若出现 `SourceStorage: UFS start failed (root step N)` panic，文本会带
阶段/窗口/策略裁定（阶段 1、2 过 = UFS 传输和按名找 `unixnu` 都对）。≤ 3 分钟、有人看护、录像；**测试结束**：长按电源 10–15 秒 →
音量下 + 电源进 fastboot → 单独确认 `--set-active=a` → 单独确认 `reboot` → 等 Flyme 完整启动。

之后：硬件子域（显示/触控/GPU/Wi-Fi/音频/电源）是阶段 4 的活，按 `porting.toml` 里对应领域逐个补齐；那不在本安装流程内。

---

## 第 4 步：装好以后

- 验证：`adb shell getprop sys.boot_completed` = 1、`ro.boot.slot_suffix` = `_a`、`/data` 可读（`/sdcard` 内容在）、
  `/dev/block/by-name/unixnu` 存在、`fastboot getvar unlocked` = `yes`。
- 记录每一次真机操作：`evidence/<日期-序号>/`（照片、日志、镜像 sha256、结果），脱敏摘要进 `docs/evidence/`，更新 `docs/STATE.md`
  与 `porting.toml`（`python3 scripts/porting-record.py check --device ../Meizu21Note2MacOS`）。
- 提醒机主：`unixnu` 只有在 3.4 刷根镜像之后才是 macOS 盘；`boot_b` 的测试固件每次都以「回槽 a + Flyme 完整启动」收尾。

## 常见失败与定位（速查）

| 现象 | 先查 | 处理 |
|---|---|---|
| `fastboot boot` 返回 `unknown command` | 魅族 ABL 裁掉了 | 不要用；测试镜像只能刷进分区（PITFALLS 1） |
| 菜单回报 `returned: Bad Buffer Size` | `board.toml` 漏 `packed_data_ramdisk = true` | 已修；`check-adt.py --kernel --ramdisk` 重放 |
| 内核停在 `cpu_common.c:946` 断言 | sheng `sheng_sigp_recover` 竞态 | 板级补丁 `zzzzz-m2468-sigp-recovered-assert.patch`（补丁链第 184 个） |
| 黑屏、几秒回 fastboot | 固件早期停止 / 卡驱动 | 长按电源 + 组合键回 fastboot；查屏幕日志（环形） |
| 进度条停在 1/3，无字 | 没带 `vc-text=1`；内核在等根设备 | 正常（阶段 2）；加 `vc-text=1` 看日志 |
| `Waiting on <dict … IOMedia … UUID 84581E99-…>` | 内核等 macOS 系统卷 | 还没刷根镜像 / 根卷没接（阶段 3/4） |
| TWRP `/data` 不挂载（`Unable to decrypt metadata encryption`） | QSEE/RPMB 竞态 | `setprop ctl.restart vendor.qseecomd` + `ctl.restart recovery`（PITFALLS 75） |
| `partition.py apply` EAGAIN `resize_fs failed` | pinned 文件（本机是 SPay） | 按 3.3 中断表清 PIN 位（PITFALLS 76） |
| `twrp.sh apply` 停 `userdata or a bind mount is still mounted` | TWRP 自动重挂 `/sdcard` | 正常 `umount /sdcard` 后补完 GPT 写入（PITFALLS 77） |
| `partition.py apply` 说 `another apply started` | 会话锁 `/tmp/unixnu-dual.lock` 还在 | **不要删锁**；`adb reboot recovery` 开新会话 |
| 首次 Flyme 启动很久 | 缩小后的 userdata 首次启动 | 等最多 4–5 分钟；别打断 |
| `fastboot` 主机端 `std::bad_alloc` | 刷了原始大镜像 | 用 sparse 版本（PITFALLS 69） |
| 根镜像报告的 `flash_command` 写 `userdata` | 上游默认目标 | **绝不执行**；只刷 `unixnu`（PITFALLS 70） |

## 相关文档

- [FLASHING.md](FLASHING.md)：完整操作手册与每条命令的上下文（§8 TWRP 会话、§9 分区与阶段 D）
- [PITFALLS.md](PITFALLS.md)：全部坑（1–79，带编号与出处）
- [RISK.md](RISK.md)：风险与红线
- [STATE.md](STATE.md)：到今天的全部进度与证据
- [HARDWARE.md](HARDWARE.md)：板级硬件事实
- [FAQ.md](FAQ.md)：常见问题
- `docs/evidence/`：每次真机阶段的脱敏证据（E1–E17）
