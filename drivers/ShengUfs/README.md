> **Meizu 21 Note fork (m2468).** Copy of <https://github.com/UniXNU/ShengUfs> at
> `31f953f472bc6c06a0483585583283a7fb3ff2ce` (the revision UniXNU's `components.toml` pins),
> BSD-2-Clause-Patent. Change 1: `RootLayout.h` looks the root partition up by the name
> `NATIVE_UFS_ROOT_PARTITION` (`"unixnu"`) instead of the hard-coded `"userdata"`, because this
> phone keeps Flyme's `userdata` (its /data) and carves `unixnu` from the partition's tail
> (`docs/FLASHING.md` section 9). It never falls back to `userdata`; `tests/RootLayout.cpp` covers
> both cases. Host checks: `python3 tests/check_root_path_host.py --output <dir>` (ASan/UBSan).
> Change 2 (2027-01-01): `NativeUfs.cpp` exports `native_ufs_root_diagnostics()`, the wrapper
> around the driver's own `formatUfsRootDiagnostics()` that UniXNU-vermeer adds, so
> `package/SourceStorage.cpp` can panic with the stage, window and policy verdict when the
> root start fails (upstream's text names only the step and the reason string). Passive: no
> hardware access, no transport or publication decision.

# ShengUfs

Qualcomm SM8550 UFS transport and persistent APFS/root storage driver for UniXNU.

- Supports 16 KiB CPU + 4 KiB SMMU hybrid operation, Stage-1 WB-IS coherent DMA, Auto-Hibern8, pipelined multi-slot `readv`, runtime-only UFS WriteBooster flag enablement, non-quarantining QSEE RPMB pass-through (`native_ufs_rpmb_transfer`), 96 MiB coherent WCN7850 Wi-Fi DMA, and 16x64 MiB DPU SMMU slots with per-range `TLBIVA`.

Build and interface details: [documentation](https://unixnu.com/drivers/sheng-ufs). Component sources and dependencies: [catalog](https://unixnu.com/reference/components).
