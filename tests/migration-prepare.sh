#!/bin/bash
# SPDX-License-Identifier: BSD-2-Clause
# Model a read-only snapshot mount. No root, mount or real bhyve required.
source "$(dirname "$0")/migration.sh"
device::rundir(){ echo "$fixture"; }
stat(){
    [ "$1 $2" = '-f %z' ] && [ -f "$3" ] || return 1
    wc -c < "$3" | tr -d ' '
}
mount(){
    echo "mount $*" >> "$log"
    [ "$host" = dst ] && [ "$#" = 6 ] && [ "$1 $2 $3 $4" = '-t zfs -o ro,nosuid,noexec' ] &&
        [[ "$5" = dst/vms/demo@*-s1 && "$6" = "$fixture"/prepare.*/seed ]] &&
        [ -f "$fixture/running" ] && [ ! -e "$dst" ] && [ "$fault" != warm_mount ] || return 1
    cp -R "$fixture/staged/.vm-migration" "$6/" || return 1
    case "$fault" in
        warm_marker) touch "$6/.vm-migration/complete" ;;
        warm_attempt) echo attempt=other > "$6/.vm-migration/seed" ;;
        warm_destination) sed 's/^destination=.*/destination=wrong/' "$6/.vm-migration/seed" > "$6/s"
            mv "$6/s" "$6/.vm-migration/seed" ;;
        warm_symlink) rm "$6/.vm-migration/ram"; ln -s "$src/.vm-migration/ram" "$6/.vm-migration/ram" ;;
        warm_sidecar) ln -s nonexistent "$6/.vm-migration/ram.kern" ;;
    esac
}
umount(){
    echo "umount $*" >> "$log"
    [[ "$1" = "$fixture"/prepare.*/seed ]] || return 1
    rm -rf "$1/.vm-migration"
    [ "$fault" != warm_unmount ]
}
bhyve(){
    local ram="${2#migration.prepare=}"
    echo "$host bhyve $*" >> "$log"
    [ "$host" = dst ] && [ "$#" = 2 ] && [ "$1" = -o ] || return 1
    if [ "$ram" = probe ]; then
        [ "$fault" != warm_old ] || return 1
        if [ "$fault" = warm_probe ]; then echo prepare-v2; else echo prepare-v1; fi
        return 0
    fi
    [[ "$ram" = "$fixture"/prepare.*/seed/.vm-migration/ram ]] &&
        [ -f "$fixture/running" ] && [ ! -e "$dst" ] || return 1
    case "$fault" in
        warm_size) echo 'PREPARED 0'; return 0 ;;
        warm_changed) touch "$fixture/changed" ;;
        warm_source) touch "$src/.vm-migration/ready" ;;
    esac
    echo "PREPARED $(stat -f %z "$ram")"
    [ "$fault" != warm_failed ]
}
cleaned(){ ! compgen -G "$fixture/prepare.*" >/dev/null || fail "left preparation directory ($fault)"; }
setup; run -l
absent 'migration.prepare'
for flag in -W -Wp -lWn -lW1 -cW; do
    setup; reject "$flag"; absent 'src snapshot'; absent 'migration.prepare'
done
setup; run -lDWp
seen 'migration.prepare=probe'; absent 'src snapshot'; absent 'umount'
for f in warm_old warm_probe; do setup "$f"; reject -lW; absent 'src snapshot'; done
for flag in -lW -lDW; do
    setup; run "$flag"; cleaned
    seen 'dst bhyve -o migration.prepare=/'; seen 'umount '; seen 'start demo'
    grep -q 'rehearsed ' "$fixture/output" || fail 'no rehearsal receipt'
    if [ "$flag" = -lDW ]; then
        awk '/^umount / {ready=1} /--precopy-refresh=/ {if (ready) ok=1} END {exit !ok}' "$log" ||
            fail 'rehearsal ran too late'
    fi
done
for f in warm_mount warm_unmount warm_marker warm_attempt warm_destination warm_symlink warm_sidecar \
    warm_failed warm_size warm_receipt_lost warm_receipt_wrong warm_receipt_extra warm_source \
    warm_changed resume_mounted resume_dirty resume_path resume_canmount guid; do
    setup "$f"; reject -lDW; cleaned
    [ -f "$fixture/running" ] && [ -f "$src/.vm-migration/seed" ] || fail "lost running source on $f"
    absent '--precopy-refresh='; absent '--suspend-delta='; absent 'start demo'
    case "$f" in
        warm_failed|warm_size|warm_unmount|warm_receipt_*|warm_changed|warm_source)
            seen 'dst bhyve -o migration.prepare=/'; seen 'umount ' ;;
        *) absent 'dst bhyve -o migration.prepare=/' ;;
    esac
done
echo 'migration preparation tests passed'
