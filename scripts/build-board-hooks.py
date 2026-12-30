#!/usr/bin/env python3
"""Inert definitions of the board hooks the XNU patch series reference (m2468 bring-up kernel).

The SM8550 SoC series (sheng-platform-power, native-smp-secondary) and the macOS 27.3 series
(macos-droidvm-k27-parity, macos-owner-root-authenticated-open, macos-gpu-bundles) reference
board symbols that UniXNU-sheng provides with its platform-power, display, GPU and trace archives.
The kernel declares them weak_import, but ld64 refuses an undefined weak import in a -kernel link,
so a board without those archives has to define them. Zero or NULL keeps every hook path inert:
the authenticated open returns EAUTH, no GPU addon, no external display, no sleep. The board's
xnu-12377 device series (patches/xnu-12377, taken from UniXNU-sheng) adds four more:
native_source_storage_start (source-storage-runtime), boot_log_checkpoint and boot_log_rounds
(bsd_init) and sheng_boot_watchdog_policy (load_init_program); its fifth hook,
sheng_dump_user_backtrace, the bring-up patch defines itself in osfmk/kern/exception.c.

Every definition is strong on purpose. A weak definition bound to a weak_import reference leaves
the kernel with chained-fixup imports (ld64 keeps the bind so that a stronger definition could win),
and XnuPrelink refuses a kernel with imports ("Chained fixup imports are not supported", run
52790965819); the same link with strong definitions has none (ld-1267, -static -kernel). So a
definition elsewhere replaces its stub here instead of overriding it; the duplicate-symbol error
of the link names the one to delete (run 52795062538: sheng_dump_user_backtrace). The kernel defines
native_owner_root_accepted and native_owner_root_mount_device under XNU_OWNER_ROOT_AUDIT and
native_gpu_addon_stage under XNU_OWNER_DATA_MOUNT; a board that enables one of them deletes its stub.
scripts/check-board-hooks-link.py proves the import-free link on the host.

Runs from the kernel archive plan with the assembled tree as cwd: writes
build/board-hooks/libBoardHooks.a (linked through CONFIG_XNU_EXTRA_LD_ARCHIVES) and
build/board-hooks/build-report.json with the symbols the archive defines.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd() / 'scripts'))
from kernel_target import TRIPLE, check_object  # noqa: E402

OUT = Path.cwd() / 'build' / 'board-hooks'
OUT.mkdir(parents=True, exist_ok=True)

HOOKS = [
    'arm64_platform_sleep_hook', 'arm64_platform_idle_enter_hook', 'arm64_platform_idle_resume_hook',
    'native_legacy_panel_off', 'native_external_display_active', 'sheng_system_sleeping',
    'sheng_sched_has_active_gpu_render', 'native_exit_trace', 'native_owner_root_accepted',
    'native_owner_root_mount_device', 'native_gpu_addon_stage',
    'native_source_storage_start', 'boot_log_checkpoint', 'boot_log_rounds', 'sheng_boot_watchdog_policy',
]

SOURCE = r'''/* Inert board hooks of the m2468 bring-up kernel (scripts/build-board-hooks.py).
 * Strong definitions: weak ones leave chained-fixup imports that XnuPrelink refuses (see the script). */

/* ArmCpu installs its PSCI hooks here when the matching kernel arguments select them
 * (sleep=1, psci-idle); NULL keeps the idle and sleep paths of the unmodified kernel. */
void *arm64_platform_sleep_hook = 0;        /* void (*)(boolean_t boot_cpu) */
void *arm64_platform_idle_enter_hook = 0;   /* boolean_t (*)(cpu_id_t, boolean_t, boolean_t (*)(void)) */
void *arm64_platform_idle_resume_hook = 0;  /* void (*)(cpu_id_t) */

volatile unsigned int native_legacy_panel_off = 0;        /* 0: the panel stays on across idle */
volatile unsigned int native_external_display_active = 0; /* 0: no external display */
volatile unsigned int sheng_system_sleeping = 0;          /* 0: the system is awake */

volatile int native_owner_root_accepted = 0;        /* 0: no owner root volume; the open returns EAUTH */
volatile int native_owner_root_mount_device = -1;   /* NODEV */
volatile int native_gpu_addon_stage = 0;            /* 0: no GPU addon */

_Bool sheng_sched_has_active_gpu_render(void) { return 0; }

/* exit() trace of the macOS series: the board's BootUiTraceProbe on UniXNU-sheng. */
void native_exit_trace(int pid, const char *name, int status)
{
    (void)pid;
    (void)name;
    (void)status;
}

/* Hooks of the board's device patch series (patches/xnu-12377). */
void native_source_storage_start(void) {}                              /* source-storage-runtime.patch: no source storage on this board */
void boot_log_checkpoint(const char *stage) { (void)stage; }           /* bsd_init: the boot log lives in another archive */
volatile unsigned int boot_log_rounds = 0;                             /* bsd_init: with log=1 the boot waits for this to become non-zero */
int sheng_boot_watchdog_policy(void *proc, unsigned long long scratch) { (void)proc; (void)scratch; return 0; }
'''

(OUT / 'BoardHooks.c').write_text(SOURCE)
obj = OUT / 'BoardHooks.o'
sdk = subprocess.check_output(['xcrun', '--sdk', 'iphoneos', '--show-sdk-path'], text=True).strip()
subprocess.run(['xcrun', 'clang', '-target', TRIPLE, '-isysroot', sdk, '-ffreestanding', '-fno-common',
                '-Wall', '-Werror', '-O2', '-c', str(OUT / 'BoardHooks.c'), '-o', str(obj)], check=True)
check_object(obj.read_bytes(), 'BoardHooks.o')

archive = OUT / 'libBoardHooks.a'
archive.unlink(missing_ok=True)
subprocess.run(['xcrun', 'ar', 'rcs', str(archive), str(obj)], check=True)
# nm prints the C names with the Mach-O leading underscore.
symbols = {line.split()[-1].lstrip('_') for line in subprocess.check_output(['xcrun', 'nm', str(archive)], text=True).splitlines()
           if line.strip()}
missing = [name for name in HOOKS if name not in symbols]
if missing:
    raise SystemExit('board hooks archive lacks: ' + ', '.join(missing))
(OUT / 'build-report.json').write_text(json.dumps({
    'archive': archive.name, 'target': TRIPLE,
    'sha256': hashlib.sha256(archive.read_bytes()).hexdigest(), 'symbols': HOOKS}, indent=2) + '\n')
print(f'PASS: {len(HOOKS)} inert board hooks ({TRIPLE}) -> {archive}')
