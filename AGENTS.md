# Agent guide — Meizu21Note2MacOS

This repository owns the board description (`board.toml`), the board device tree, the
component selection, the kernel configuration, the packaging scripts and the porting record
of the Meizu 21 Note (m2468) macOS 27.3 port. The firmware platform lives in `uefi-m2468`.

## Read first

| Task | Required reading |
| --- | --- |
| Every change | This file, `README.md`, `docs/STATE.md`, `docs/PITFALLS.md`, `porting.toml` |
| Installing / partitioning / first boot (or guiding an owner) | `docs/AGENT-INSTALL.md` (decision order), then `docs/FLASHING.md`, `docs/RISK.md` — in full, every time |
| Touching the phone | `docs/FLASHING.md`, `docs/RISK.md` — in full, every time |
| UniXNU configuration | [Port a device](https://unixnu.com/porting/steps), [device repository](https://unixnu.com/porting/device-repository), [configuration](https://unixnu.com/reference/configuration), [macOS profile](https://unixnu.com/porting/macos) |
| Firmware | `uefi-m2468/Platforms/Meizu/m2468Pkg/PORTING.md`, [UEFI firmware](https://unixnu.com/porting/uefi-firmware) |
| A subsystem | The matching page under [porting guides](https://unixnu.com/porting/), the component catalog, and the same area of `UniXNU-sheng` (same SoC) |
| Records | [Porting records](https://unixnu.com/porting/records) |

## Hard rules

1. **The phone keeps Flyme.** The standing write allowlist is `boot_b` and
   `rawdump`. The owner may approve a TWRP session (docs/FLASHING.md section 8; done three times
   on 2027-01-01), in which exactly `recovery_a` and `misc` are written and restored
   afterwards. Never write, format, erase or resize `boot_a`, `vendor_boot*`, `dtbo*`,
   `init_boot*`, `super`, `metadata`, `userdata`, `modem*`, `xbl*`, `abl`, `tz`, `persist`,
   `fsc`/`fsg`, `modemst*`, `recovery_b`, or `misc`/`recovery_a` outside an approved TWRP
   session. A procedure that needs one of them is a
   decision for the owner, never an agent's call.
   **The real split (2027-01-01): done in E17.** The owner decided `unixnu` = 256 GiB and no
   further data backup, after being told that no 9008/EDL recovery path exists here; the split
   was then completed in an owner-approved TWRP session (userdata 208.145 GiB, unixnu 256 GiB,
   `partition.py verify` PASS, Flyme back on slot a; `docs/evidence/e17-split-2027-01-01.txt`).
   The rules stay for any future re-partition or other device: `partition.py apply` is never
   standing — it needs (a) a fresh owner approval of the TWRP session (`recovery_a` + `misc`,
   each command confirmed), (b) its own confirmation in the session with the exact command, the
   old and new `userdata` size and the `unixnu` range, and (c) the restore confirmations
   afterwards. Never run `apply` twice, never retry it after a stop, never delete
   `/tmp/unixnu-dual.lock`; read the recovery bundle's `stage` and logs first. The root image
   goes to `unixnu` only; never run the `fastboot flash userdata …` line that upstream's build
   report prints. **Phase D** (`fastboot flash unixnu <sparse root image>`, `boot_b` boot-3
   firmware, `rawdump` payload, `--set-active=b`) is the next step and is likewise one
   owner-confirmed command per round, never standing; it is allowed only now that the split is
   verified and Flyme has booted once on the shrunk `userdata`.
2. **Every write to the device is confirmed by the owner first.** Present the exact command,
   the slot the phone is on, the partition size and the image size; wait for the answer. Do not
   chain a flash with a reset or a reboot in one step. After any test, return the phone to
   slot a (`fastboot --set-active=a`) before anything else.
3. **Test images come back by themselves.** Every kernel payload carries `autoreset=<seconds>`
   until the owner removes it; the firmware has the Gunyah watchdog disabled and no auto-reset
   of its own, so a firmware that stalls is ended by holding power.
4. **Nothing Apple, nothing personal.** No Apple system file, no firmware extracted from a
   phone, no chipid, serial number or platform seed is committed. The IPSW is downloaded at
   build time; the seed is a CI secret or a local environment variable.
5. **Evidence before claims.** A hardware value comes from a named source (the mainline DTS of
   this phone, the Meizu 20 port's record, a measurement in `evidence/<boot-id>/`) and the
   source is quoted where the value stands. Observations made on the Meizu 20 are inherited,
   not verified here, until this phone shows the same. Record in `porting.toml` what was run,
   with which revision, and what was seen; a status never rises above its evidence.
6. **`scripts/package.sh` is fixed.** It is the unchanged copy of `UniXNU/templates/package.sh`;
   a board changes `board.toml`, never the script. The Meizu two-part image layout lives in
   `scripts/make-images.sh`.
7. **Arrays replace.** In `board.toml` an array (`kernel.archives`, `components.include`,
   `payload.kernel_args`, `config_fragments`, `patch_series`) replaces the profile's array:
   keep the complete lists.

## Working on the port

- Resolve and inspect before building: `./unixnu status -D ../Meizu21Note2MacOS` and
  `./unixnu tree -D ../Meizu21Note2MacOS` from the UniXNU checkout (Python ≥ 3.11).
- Check the record: `python3 scripts/porting-record.py check --device ../Meizu21Note2MacOS`
  from the UniXNU checkout, after every change to `porting.toml`, `board.toml` or an owned path.
- Build images with `scripts/make-images.sh` (see `README.md`); build in CI unless a local
  build is needed to diagnose.
- Check a downloaded artifact before proposing it for a flash: `python3 scripts/check-images.py <dir> --absent <UI
  names> --present <UI names>` verifies SHA256SUMS and lists the modules and the DXE apriori order of the FD.
- Each boot gets `evidence/<boot-id>/`: photos, the exported firmware log, the image and source
  revisions, the kernel arguments, the result. Then update the matching area of `porting.toml`
  and `docs/STATE.md`.
- For an owner-side install or first boot, follow `docs/AGENT-INSTALL.md`: ask first (device,
  state, unlock, backup, seed), run only the read-only preflight, and get one explicit
  confirmation per write command. `scripts/README.md` lists every host tool and what it is for.
- Sources of this board: `leluo123/m2468-mainline` (hardware), `leluo123/m2468-uefi` and
  `RiverKawa271828/uefi-m2381` (firmware), `RiverKawa271828/UniXNU-m2381` (Meizu ABL behaviour
  under UniXNU), `UniXNU/UniXNU-sheng` (same SoC, macOS 27.3).

## What not to do

- Do not run `scripts/package.sh` output straight to the phone: `unixnu release` packs the
  payload into `boot.img`, which this bootloader ignores and `boot_b` cannot hold. Use the
  images under `images/`.
- Do not put a device tree on the ESP. The firmware uses the DTB compiled into the FD
  (`Platforms/Meizu/m2468Pkg/FdtBlob`, fetched by the preflight script); leluo123's README
  forbids an ESP DTB (his pitfall 1) and he later found it is never loaded. The ESP holds only
  the UniXNU payload.
- Do not edit `unixnu.toml` on a flashed ESP through its 8.3 short name; the long file name is
  destroyed and the menu loses the whole configuration (Meizu 20 finding).
- Do not flash with the battery below 50 %, and do not trust a flash's "OKAY" as proof: read the
  image back or verify the size and hash before rebooting.
- Do not run any `fastboot flash`, `fastboot --set-active` or `fastboot erase` while
  `fastboot getvar unlocked` does not answer `yes` (it answered `no` at E1 on 2026-12-30 and `yes`
  after the owner's unlock the same day; check it before every single write, an earlier answer
  does not carry over). The Meizu 21 Note has no official bootloader unlock; the unlock was the
  owner's decision and is never started by an agent.
