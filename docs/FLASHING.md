# 刷写 — 魅族 21 Note（m2468）

> **每一条写分区的命令都要单独确认。** 下面凡是标 ⚠️ 的命令，执行前必须：当前槽位是 a、
> 分区容量 ≥ 镜像大小、镜像 sha256 已核对，并由你本人点头。其余分区一律不碰（红线见 `AGENTS.md`）。

## 0. 前提

- 手机 **bootloader 已解锁**——以 `fastboot getvar unlocked` 回答 **`yes`** 为准，不以「设置里开过开关」为准。
  **2026-12-30 E1 实测本机是 `no`（锁定）**，在此之前下面所有 ⚠️ 命令都会被拒绝，不要尝试。解锁途径见 `PITFALLS.md` 第 28 条。
- 电量 **≥ 50%**（E1 实测 4352 mV，远高于门槛），用原装线直连电脑。
- Flyme 自带备份已做，重要数据已导出；官方 Flyme 完整包已下载备用（救砖用）。
- 电脑：macOS，`fastboot`（`brew install --cask android-platform-tools`），Python ≥ 3.11。
- 镜像：`images/boot.img`（1,286,144 字节，CI run 52681280841）、`images/esp.img`（256 MiB，阶段 2 起才有），
  `images/SHA256SUMS` 核对无误。镜像只对应**你这台手机**（含平台种子），不要给别人用。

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

槽 b 在 E1 时带着 `slot-unbootable:b:yes`。第一次 `--set-active=b` 后先 `fastboot getvar slot-unbootable:b` 看标记有没有被清掉，
没清掉就不要 `reboot`，直接 `--set-active=a` 回去——这台机器的 ABL 对「不可启动槽」的处理没有记录。

```sh
shasum -a 256 -c images/SHA256SUMS
fastboot getvar unlocked                # 必须是 yes
fastboot getvar current-slot            # 必须是 a
```

⚠️ **确认后执行：**
```sh
fastboot flash boot_b images/boot.img
```

⚠️ 切到槽 b 并启动（这一步之后手机会尝试启动我们的固件）：
```sh
fastboot --set-active=b
fastboot getvar slot-unbootable:b       # 期望变成 no；仍是 yes 就 --set-active=a，不 reboot
fastboot reboot
```

**期望**：屏幕出现 UEFI 调试文字（白字滚动），之后是 UniXNU 菜单或它报「找不到配置」——这一阶段
`rawdump` 上还没有载荷，菜单能起来就算固件点亮成功。**拍照**存到 `evidence/<日期-序号>/`。

**无论成功失败，测试结束都回槽 a：**
```sh
# 手机进 fastboot（自动掉回、或长按电源强制重启后按住音量下 + 电源）
fastboot --set-active=a                 # ⚠️ 确认后执行
fastboot reboot
```
确认回到 Flyme。

失败表现与含义：
- 黑屏、几秒后自己回 fastboot / 重启循环：固件在 SEC 就挂了。等 ABL 的 7 次重试耗尽自动回 fastboot，或长按电源。
- 屏幕亮但没文字：显示 PCD 或帧缓冲地址不对。
- 有 UEFI 文字但没菜单：看最后几行日志（UFS / FAT 相关即 ESP 问题）。

## 3. 阶段 2 起：加内核载荷（写 boot_b + rawdump）

前置同上，另加：`partition-size:rawdump`（E1 实测 256 MiB）≥ `esp.img` 大小（256 MiB）。

```sh
fastboot getvar current-slot            # a
```

⚠️ **逐条确认：**
```sh
fastboot flash boot_b images/boot.img
fastboot flash rawdump images/esp.img
fastboot --set-active=b
fastboot reboot
```

**期望**：UniXNU 菜单出现 “macOS 27.3 (Meizu 21 Note)” 条目，5 秒后自动进入 → DarwinBoot 日志 → 内核阶段条 / 恐慌屏
→ 内核参数 `autoreset=180` 到时自己重启回 fastboot。拍照、记录每次启动到了哪一步。

只换内核或内核参数时，只需重刷 `rawdump`（不动 boot_b）。

## 4. 回退与救砖

| 情况 | 处理 |
|---|---|
| 想回 Flyme | fastboot 下 `fastboot --set-active=a` 然后 `fastboot reboot`。`boot_a` 从未被改过，Flyme 原样。 |
| 卡在某一步不动 | 长按电源 10–15 秒强制重启；要进 fastboot 就再按住音量下 + 电源。 |
| 黑屏不充电、电脑不识别 | 接电脑等 10 分钟（可能进了充电模式）；再不行按住音量下 + 电源 15 秒。 |
| 槽 b 怎么都起不来 | 不用管：`--set-active=a` 即可，槽 b 的内容只是个 1 MiB 的镜像。 |
| 极端：fastboot 都进不去 | 用官方 Flyme 完整包走官方救砖流程。本项目没碰过任何引导链分区，这种情况理论上不会由本项目造成。 |

## 5. 不要做的事

- 不要 `fastboot erase` / `fastboot format` 任何分区。
- 不要 `fastboot flash` 下列任何名字：`boot_a`、`vendor_boot`、`dtbo`、`init_boot`、`super`、`metadata`、`userdata`、
  `modem*`、`xbl*`、`abl`、`tz`、`persist`、`fsc`、`fsg`、`modemst*`、`misc`、`recovery*`。
- 不要用 `fastboot boot`：本机 E3 实测返回 `unknown command`，不用再试。
- 不要在 ESP（rawdump）里放 `dtb` 文件。
- 不要把带种子/序列号的镜像或 `getvar` 原始输出发给别人或提交到仓库。
