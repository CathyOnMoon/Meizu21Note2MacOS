# package — the device package of the m2468 kit

Files `build-sheng-source-storage.py` looks up under the device package (`kits/m2468`) when
`component:ShengUfs` is built on arm64e:

| File | Origin |
| --- | --- |
| `SourceRootBinding.cpp`, `SourceRootPolicies.cpp` | byte-identical to `UniXNU-sheng/package/` (BSD-2-Clause-Patent) |
| `SourceStorage.cpp`, `BootLog.c`, the eight `Boot*.c` / `*Firmware.c` stubs | adapted from `qusno1/UniXNU-vermeer/package/` at `54e34f6` (BSD-2-Clause-Patent): the minimal UFS start path, the boot-log contract (state 3 = no log) and comment-only translation units where sheng carries board-specific probes |

The root partition is `unixnu` (`drivers/ShengUfs/README.md`); nothing here writes to storage.
