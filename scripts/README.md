# scripts — 主机侧工具一览

所有脚本都以「只读 / 主机侧」为主，**没有任何脚本会自动刷写设备**：写分区的命令永远由人工逐条确认（`AGENTS.md` 规则 1、2）。
以 `python3 scripts/<name> ...` 运行（Python ≥ 3.11；本机用 `~/Projects/m2468/.venv/bin/python3`）。

## 构建与镜像

| 脚本 | 用途 |
|---|---|
| `package.sh` | UniXNU 规定的固定打包脚本（`UniXNU/templates/package.sh` 的未改副本，**不可修改**） |
| `make-images.sh` | 本机两段式镜像：`boot.img`（boot_b）+ `payload.img`（rawdump）；`--kernel` 加内核与载荷卷；`--dry-run` 只打印命令 |
| `fetch-m2468-fdtblob.py` | 固件预检：按 sha256 拉取 UEFI 用的板级 DTB（`board.toml [firmware.fdt_blob]`） |
| `build-board-hooks.py` | 板级钩子强定义归档（内核链接用；`check-board-hooks-link.py` 验证） |

## 主机预检（改配置或派发 CI 前先跑）

| 脚本 | 用途 |
|---|---|
| `check-images.py <dir> [--absent A,B] [--present C,D] [--json out]` | 核对 `SHA256SUMS`、解 Android boot 头/FD、列出模块与 DXE apriori 顺序（例：`--absent PmicDxe,SpmiResetDxe`） |
| `check-adt.py [--kernel K --ramdisk R]` | 主机生成设备树并检查内核要读的节点；`--kernel/--ramdisk` 重放加载器的内存窗口算术 |
| `check-xnu-patches.py` | 在 XNU 稀疏检出上干跑 `board.toml` 的整条补丁链（约几秒；首次需网络） |
| `check-board-hooks-link.py` | 把钩子归档链成 arm64e 内核风格镜像并数 chained-fixup imports（须为 0） |
| `check-gpt-root.py [--dump <快照>]` | 离线检查 `SHNGROOT v1/v2` 根镜像（窗口 + `.vroot` 表哈希 = 已提交签名头；永不授权刷写）；`--dump` 只在真机已有 `unixnu` 后做几何核对 |
| `inspect-module.py <artifact dir> <Module> [--pe-strings]` | 离线查看下载的 boot.img 里单个固件模块的 section / DEPEX / 字符串 |
| `test-gpt-root.py` / `test-gpt-split.py` / `test-gpt-uefi.py` / `test-gpt-probe.py` | 上述 GPT 工具的纯内存/模拟测试（改工具后必跑） |
| `test-gpt-probe.py --lab <私有 lab 目录>` | 已弃用的独立 GPT 诊断固件的模拟（仅存档） |

## 阶段 3 分区相关（GPT / TWRP）

| 脚本 | 用途 |
|---|---|
| `gpt-dump.py` | TWRP root 下只读导出六盘主备 GPT 规范快照（`gpt_backup.py` 校验；`gpt-dump.py --main sda --out <私有目录>`） |
| `gpt-split.py` | 离线预览 `userdata` 尾部切分（`plan --dump <快照> --size-gib N --out <私有目录>`）；**只预览，不是写入包** |
| `gpt_backup.py` / `gpt_uefi.py` | 快照格式校验 / 屏幕二维码 UEFI 采集（E9–E12 的已弃用路线，仅存档） |
| `gpt-write.sh` | ⚠️ **已弃用，不在手机上运行**（不处理 F2FS / 活动加密映射）；真正分区只用 `scripts/dual_sys/partition.py apply` |
| `gpt-qr.swift` / `build-gpt-probe.py` / `test-gpt-probe.py` | 已弃用的诊断固件工具链（存档） |
| `dual_sys/` | 上游 UniXNU `scripts/dual_sys/` 的副本（`58fd80fd…` + 两行 `m2468-adaptation.patch`）：`partition.py inspect/plan/apply/verify`、`twrp.sh`、`f2fs-shrink.c`、`gpt.py`。**唯一允许改 GPT + 缩 F2FS 的工具**，用法见 `scripts/dual_sys/README.md` 与 `docs/FLASHING.md` §9 |
| `policies/macos-27.3-26C5035r/{OS,SystemOS,App}/` | 机主私钥签名的根策略头（`manifest.header.bin` 544 B、`trusted-key.bin` 公钥锚点、`verification.json`）；私钥不进仓库 |

## 阶段 D 及之后会用到

- `dual_sys/` 的 `verify`（分区验证）、`gpt_split.py show`（查看快照/预览）
- 完整操作手册见 `docs/AGENT-INSTALL.md`、`docs/FLASHING.md`；全部坑见 `docs/PITFALLS.md`
