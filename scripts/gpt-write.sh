#!/system/bin/sh
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Write the GPT bundle of scripts/gpt-split.py to the phone's LUN 0 from a root recovery (TWRP). Adapted from UniXNU's
# scripts/dual_sys/twrp.sh without its F2FS steps: Flyme's kernel cannot shrink f2fs, so userdata is left as it is and
# formatted again by Flyme afterwards. Run only from the bundle, pushed to recovery RAM (/tmp):
#
#   sh gpt-write.sh check                     reads both GPT copies and compares them with the dump; writes nothing
#   sh gpt-write.sh apply "<CONFIRM>"         backup GPT first, read back, then the primary GPT, read back
#   sh gpt-write.sh restore "<CONFIRM>"       the way back: compares with the bundle's "after" images and writes the
#                                             original regions back (backup first, then primary)
#
# CONFIRM is printed by gpt-split.py and stored in plan.env ("<serial> unixnu <bytes>"). Every step stops on the first
# mismatch and says what to do; nothing is retried or rolled back automatically. Keep recovery running after a STOP.
set -eu
cd "$(dirname "$0")"

stop() { echo "STOP: $*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || stop 'root recovery required'
[ -n "$(getprop ro.twrp.version)" ] || stop 'TWRP required'
[ "$(getprop sys.boot_completed)" != 1 ] || stop 'Android is running'
for command in sha256sum cmp dd blockdev sync; do
    command -v "$command" >/dev/null || stop "missing command: $command"
done
sha256sum -c SHA256SUMS || stop 'bundle changed or upload incomplete'
. ./plan.env
serial=$(getprop ro.serialno)
[ -n "$serial" ] || serial=$(getprop ro.boot.serialno)
[ "$serial" = "$HARDWARE_SERIAL" ] || stop 'wrong device'
[ "$(blockdev --getsize64 "$DISK")" = "$DISK_BYTES" ] || stop 'disk size changed'
[ "$(blockdev --getss "$DISK")" = "$SECTOR" ] || stop 'sector size changed'
if grep "^$DISK" /proc/mounts >/dev/null; then
    stop "a partition of $DISK is mounted (unmount /data, /metadata and their bind mounts first)"
fi

compare_gpt() {
    dd if="$DISK" of=primary.read bs="$SECTOR" count="$PRIMARY_BLOCKS" 2>/dev/null
    dd if="$DISK" of=backup.read bs="$SECTOR" skip="$BACKUP_LBA" count="$BACKUP_BLOCKS" 2>/dev/null
    cmp primary.read "gpt-primary.$1" || stop "primary GPT differs from gpt-primary.$1"
    cmp backup.read "gpt-backup.$1" || stop "backup GPT differs from gpt-backup.$1"
}
write_gpt() {
    # Backup first (UEFI spec order): a failed primary leaves the backup copy in place.
    echo "Writing backup GPT ($1)" > stage
    dd if="gpt-backup.$1" of="$DISK" bs="$SECTOR" seek="$BACKUP_LBA" conv=notrunc
    sync
    dd if="$DISK" of=backup.read bs="$SECTOR" skip="$BACKUP_LBA" count="$BACKUP_BLOCKS" 2>/dev/null
    cmp backup.read "gpt-backup.$1" || stop 'backup GPT readback failed; do not reboot'
    echo "Backup GPT verified; writing primary GPT ($1)" > stage
    dd if="gpt-primary.$1" of="$DISK" bs="$SECTOR" conv=notrunc
    sync
    compare_gpt "$1"
}

case "${1:-check}" in
    check)
        compare_gpt before
        echo "CHECK OK; no GPT writes. Planned: $NAME LBA $START..$END, userdata $NEW_USERDATA_BYTES bytes."
        exit 0
        ;;
    apply|restore)
        [ "${2:-}" = "$CONFIRM" ] || stop "explicit confirmation required: $1 \"$CONFIRM\""
        [ ! -e started ] || stop 'a write already started in this bundle; inspect the stage file before anything else'
        ;;
    *) stop "usage: sh gpt-write.sh check | apply \"$CONFIRM\" | restore \"$CONFIRM\"" ;;
esac

if [ "$1" = apply ]; then
    compare_gpt before
    mkdir /tmp/unixnu-gpt.lock 2>/dev/null || stop 'another write in this recovery session; inspect its stage first'
    mkdir started || stop 'another write is running'
    write_gpt after
    echo 'GPT complete and read back' > stage
    echo "DONE: $NAME is LBA $START..$END ($(($END - $START + 1)) LBAs); userdata ends at LBA $(($START - 1))."
else
    compare_gpt after
    mkdir /tmp/unixnu-gpt.lock 2>/dev/null || stop 'another write in this recovery session; inspect its stage first'
    mkdir started || stop 'another write is running'
    write_gpt before
    echo 'Original GPT restored and read back' > stage
    echo "DONE: the original GPT is back ($NAME removed, userdata $OLD_USERDATA_BYTES bytes)."
fi
echo "Leave /data unmounted and reboot (recovery first, then the system) so the kernel reads the new table."
