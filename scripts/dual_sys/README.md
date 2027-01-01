# dual_sys — UniXNU's userdata/F2FS split, adapted for the Meizu 21 Note

Copy of `scripts/dual_sys/` from UniXNU at `58fd80fd6f5561f0a1e7397f4828f250f798989c`
(the revision pinned in `porting.toml`), BSD-2-Clause-Patent, plus `m2468-adaptation.patch`:
two additive guard lines, because TWRP 3.7.1_16-Meizu_21Note sets `sys.boot_completed=1`
in recovery (`partition.py identity()` and `twrp.sh` also accept `/system/bin/recovery`).
`gpt.py` and `f2fs-shrink.c` are byte-identical to upstream. Upstream guide:
<https://github.com/UniXNU/UniXNU/blob/58fd80fd6f5561f0a1e7397f4828f250f798989c/docs/zh/porting/dual-system-partition.md>.

- `python3 scripts/dual_sys/test_dual_sys.py` (Python ≥ 3.10, a C compiler): 12 tests, also on macOS.
- The recovery helper `f2fs-shrink` is built from the unchanged upstream source by the workflow
  `dual-sys-helper` (static aarch64 Linux; artifact `f2fs-shrink-aarch64`).
- `partition.py inspect` and `partition.py plan` only read (plan pushes its bundle to recovery RAM
  `/tmp`); `partition.py apply` shrinks F2FS and writes the GPT — an owner decision in its own
  TWRP session, see `docs/FLASHING.md` section 9 and `docs/RISK.md` section 1.

E15 (2027-01-01, `docs/evidence/e15-f2fs-probe-2027-01-01.txt`): probe, inspect and plan passed
on the phone; nothing was shrunk or written.
