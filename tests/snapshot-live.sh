#!/bin/bash
# SPDX-License-Identifier: BSD-2-Clause
# Reuse the isolated migration fixture. No ZFS, SSH or live VM calls.
source "$(dirname "$0")/migration.sh"
. ./lib/vm-snapshot
guard="$src/.vm-migration"
point="$src/.zfs/snapshot/demo-point"
capture(){ (cmd::parse snapshot "$@") > "$fixture/output" 2>&1; }
accept(){ capture "$@" || fail "rejected snapshot $*"; }
refuse(){ if capture "$@"; then fail "accepted snapshot $*"; fi; }
backup::lock_guest(){ echo "lock $1" >>"$log"; [ "$fault" != lock ]; }
profile::guard(){ echo guard >>"$log"; [ "$fault" != guard ] && "$@"; }
stat(){
    case "$1 $2" in
        '-f %z') wc -c < "$3" | tr -d ' ' ;;
        '-f %l') find "$3" -links 1 -exec echo 1 \; ;;
        *) return 1 ;;
    esac
}
newid=12345678-1234-1234-1234-123456789012
stage="$vm_dir/.vm-recovery-$newid"
recovered="$vm_dir/other"
uuidgen(){ echo "$newid"; }
device::guest_has_vm(){
    case "$1" in
        demo) vm::local_worker_active ;;
        other) [ "$fault" = active ] ;;
        *) return 1 ;;
    esac
}
zfs(){
    echo "zfs $*" >>"$log"
    case "$*" in
        'get -H -p -o value guid src/vms/demo') echo 99 ;;
        'get -H -p -o value guid src/vms') echo 98 ;;
        "get -H -p -o value guid src/vms/.vm-recovery-$newid") echo 101 ;;
        'list -H -p -o name,mountpoint,mounted,guid '*)
            local ds="${!#}" path="$vm_dir" id=98
            case "$ds" in
                src/vms) ;;
                src/vms/demo) path="$src" id=99 ;;
                "src/vms/.vm-recovery-$newid")
                    path="$stage" id=101
                    if [ "$fault" = stage_changed ] && [ -f "$stage/disk0.img" ]; then id=102; fi ;;
                src/vms/other) path="$recovered" id=101 ;;
                *) return 1 ;;
            esac
            [ "$fault" != wrong_mount ] || path="$fixture/wrong"
            printf '%s\t%s\tyes\t%s\n' "$ds" "$path" "$id" ;;
        'list -H -d 1 -o name src/vms')
            printf '%s\n' src/vms src/vms/demo
            if [ "$fault" = existing ] || { [ "$fault" = appeared ] && [ -d "$stage" ]; }; then echo src/vms/other; fi
            [ "$fault" != unlisted ] ;;
        "create -o sharenfs=off -o devices=off -o setuid=off -o exec=off src/vms/.vm-recovery-$newid")
            [ "$fault" != create ] && mkdir "$stage" || return 1
            if [ "$fault" = occupied ]; then ln -s "$fixture/foreign" "$stage/disk0.img"; fi ;;
        "rename src/vms/.vm-recovery-$newid src/vms/other")
            [ "$fault" != rename ] && [ ! -e "$recovered" ] && mv "$stage" "$recovered" ;;
        'list -H src/vms/other') return 1 ;;
        'list -rHo name -t filesystem,volume src/vms/demo') echo src/vms/demo ;;
        'get -H -p -o value written@demo-point src/vms/demo')
            if [ "$fault" = dirty ]; then echo 4096; else echo 0; fi
            [ "$fault" != uncertain ] ;;
        'list -H -p -r -t filesystem,volume -o name,mountpoint,mounted,readonly,encryption,guid src/vms/demo')
            local path="$src" id=99
            if [ "$fault" = changed ] && [ -f "$guard/ram" ]; then id=100; fi
            if [ "$fault" = mount ]; then path="$src/elsewhere"; fi
            printf 'src/vms/demo\t%s\tyes\toff\toff\t%s\n' "$path" "$id"
            if [ "$fault" = child ]; then echo src/vms/demo/child; fi
            [ "$fault" != storage ] ;;
        'list -H -d 1 -t snapshot -o name src/vms/demo')
            if [ -d "$point" ] || [ "$fault" = collision ]; then echo src/vms/demo@demo-point; fi
            [ "$fault" != list ] ;;
        'snapshot -o org.vm-bhyve:recovery=live-v1-'*' src/vms/demo@demo-point')
            [ ! -e "$fixture/running" ] && [ ! -e "$src/suspending.lock" ] &&
                [ -s "$guard/checkpoint" ] && [ "$fault" != zfs ] || return 1
            mkdir -p "$point" && cp -RP "$guard" "$src/demo.conf" "$src/disk.img" "$point/" || return 1
            echo "${3#*=}" > "$src/record"
            if [ "$fault" = mutate ]; then echo cpu=5 >> "$src/demo.conf"; fi ;;
        'get -H -s local -o value org.vm-bhyve:recovery src/vms/demo@demo-point') cat "$src/record" ;;
        'hold -r '*|'release -r '*) : ;;
        *) echo "unexpected ZFS operation: $*" >> "$fixture/unknown"; return 1 ;;
    esac
}
bhyvectl(){
    local path="${2#*=}"
    echo "bhyvectl $*" >>"$log"
    case "$2" in
        '') echo '--suspend-delta=<file>' ;;
        --check-snapshot) [ "$fault" != device ] ;;
        --precopy=*)
            [ "$path" = "$guard/ram" ] && [ -f "$fixture/running" ] &&
                [ "$(migration::phase "$guard")" = seed ] || return 1
            echo seed > "$path"
            [ "$fault" != precopy ] ;;
        --suspend-delta=*)
            [ "$path" = "$guard/ram" ] && [ "$(cat "$path")" = seed ] &&
                [ "$(migration::phase "$guard")" = suspending ] &&
                [ -f "$src/suspending.lock" ] && [ "$fault" != suspend ] || return 1
            echo final >> "$path"
            echo kernel > "$path.kern"
            if [ "$fault" != partial ]; then echo meta > "$path.meta"; fi
            if [ "$fault" = conflict ]; then touch "$guard/ready"; fi
            if [ "$fault" != timeout ]; then rm "$fixture/running"; fi
            if [ "$fault" != no_worker ]; then rm "$src/suspending.lock"; fi ;;
        --get-vm-pid) [ -f "$fixture/running" ] && [ "$fault" != ipc ] ;;
        *) echo "unexpected bhyvectl: $*" >>"$fixture/unknown"; return 1 ;;
    esac
}
core::__start(){
    echo "start $1" >> "$log"
    [ "$fault" != before_claim ] && [ ! -e "$fixture/running" ] && [ "$1" = demo ] &&
        grep -q final "$guard/ram" && migration::claim "$guard" &&
        ! migration::claim "$guard" && [ "$fault" != start ] || return 1
    touch "$fixture/running"
}

setup
for args in '-l demo' '-lp demo@bad@name' '-p demo@demo-point' '-lf demo@demo-point' '-fl demo@demo-point' '-l demo@auto-123'; do
    refuse create ${args}
done
absent --precopy=
accept create -lp demo@demo-point
seen --check-snapshot
absent 'lock demo'; absent 'zfs snapshot'; absent --precopy=
[ ! -e "$guard" ] || fail 'guard created by plan'
for f in lock guard storage mount child list collision device disabled; do
    setup "$f"; refuse create -l demo@demo-point
    absent --precopy=; absent --suspend-delta=; absent 'start demo'
    [ ! -e "$guard" ] || fail "guard created during $f"
done
for option in 'loader=grub' 'disk2_name=../../../other' 'passthru0=3/0/0' 'disk0_dev=zvol' 'disk0_dev=9p'; do
    setup; printf '%s\n' "$option" | cat - "$src/demo.conf" > "$src/tmp"; mv "$src/tmp" "$src/demo.conf"
    refuse create -l demo@demo-point
    absent --precopy=
done
setup; touch "$src/demo.save"; refuse create -l demo@demo-point; absent --precopy=
setup; ln -s "$fixture/absent" "$guard"; refuse create -l demo@demo-point; absent --precopy=
setup; rm "$fixture/running"; refuse create -l demo@demo-point; absent --precopy=

for f in precopy changed; do
    setup "$f"; refuse create -l demo@demo-point
    absent --suspend-delta=; absent 'start demo'
    [ "$(migration::phase "$guard")" = seed ] || fail 'missing seed fence'
done
for f in suspend timeout conflict partial mutate dirty uncertain; do
    setup "$f"; refuse create -l demo@demo-point
    seen --suspend-delta=; absent 'start demo'
    [ -d "$guard" ] && ! migration::claim "$guard" || fail "missing fence for $f"
done
for f in before_claim start ipc worker; do
    setup "$f"; refuse create -l demo@demo-point
    seen 'start demo'
    [ -s "$guard/ram" ] && [ ! -e "$guard/ready" ] && ! migration::claim "$guard" || fail "replayable $f"
done
setup zfs; refuse create -l demo@demo-point
seen 'start demo'
[ -f "$fixture/running" ] && [ ! -e "$guard" ] && [ ! -d "$point" ] || fail 'ZFS failure stranded source'

for f in normal no_worker; do
    setup "$f"; accept create -l demo@demo-point
    seen 'lock demo'; seen guard; seen --precopy=; seen --suspend-delta=; seen 'start demo'; seen --get-vm-pid
    [ -f "$fixture/running" ] && [ ! -e "$guard" ] && [ ! -e "$src/suspending.lock" ] || fail 'source did not resume'
    [ -s "$point/.vm-migration/checkpoint" ] && ! migration::claim "$point/.vm-migration" || fail 'snapshot replayable'
    accept verify demo@demo-point
    grep -q 'Verified live snapshot' "$fixture/output" || fail 'missing verification'
    refuse restore demo@demo-point other
    rm "$fixture/running"
    for op in 'clone demo@demo-point other' 'rollback demo@demo-point'; do
        if (cmd::parse ${op}) > "$fixture/output" 2>&1; then fail "permitted $op"; fi
        grep -q 'pending migration' "$fixture/output" || fail "missing guard for $op"
    done
    absent 'zfs clone'; absent 'zfs rollback'
    echo extra >> "$point/.vm-migration/ram"; refuse verify demo@demo-point
    printf 'seed\nfinal\n' > "$point/.vm-migration/ram"
    touch "$point/.vm-migration/ready"; refuse verify demo@demo-point
    rm "$point/.vm-migration/ready"
    rm "$point/disk.img"; refuse verify demo@demo-point
done

prepare_recovery(){
    setup
    printf '%s\n' cpu=2 uuid=old-id network0_type=virtio-net network0_switch=public \
        disk1_type=nvme disk1_name=second.raw >> "$src/demo.conf"
    printf data > "$src/disk.img"
    truncate -s 4096 "$src/disk.img" "$src/second.raw"
    accept create -l demo@demo-point
    cp "$src/second.raw" "$point/second.raw"
    printf 'changed after capture' > "$src/disk.img"
    : > "$log"
    fault="$1"
}

prepare_recovery
accept restore -d demo@demo-point other
seen 'zfs hold -r'; seen 'zfs release -r'; seen 'zfs rename'
absent 'start '; absent bhyvectl; absent 'zfs clone'; absent 'zfs destroy'; absent 'zfs rollback'
[ -f "$fixture/running" ] && [ ! -e "$guard" ] && [ -s "$point/.vm-migration/checkpoint" ] &&
    [ "$(cat "$src/disk.img")" = 'changed after capture' ] || fail 'source changed'
cmp "$point/disk.img" "$recovered/disk0.img" && cmp "$point/second.raw" "$recovered/disk1.img" ||
    fail 'restored wrong disk data'
[ "$(find "$recovered" -mindepth 1 | wc -l)" -eq 3 ] || fail 'unexpected recovery files'
printf '%s\n' 'loader="uefi"' 'cpu="2"' 'memory="1G"' "uuid=\"$newid\"" \
    'disk0_type="virtio-blk"' 'disk0_name="disk0.img"' 'disk1_type="nvme"' 'disk1_name="disk1.img"' |
    cmp - "$recovered/other.conf" || fail 'unexpected recovery settings'
refuse restore -d demo@demo-point other
refuse restore -d demo@demo-point demo
refuse restore -d demo@demo-point
refuse restore -d demo@demo-point ../unsafe
refuse verify -d demo@demo-point

for f in existing active unlisted wrong_mount stale marker symlink hardlink alias missing hole opts disktype \
        filename alignment unsafe_config unsafe_point memory uuid stopped pending; do
    prepare_recovery "$f"
    case "$f" in
        stale) ln -s "$fixture/missing" "$recovered" ;;
        marker) echo more >> "$point/.vm-migration/ram" ;;
        symlink) rm "$point/disk.img"; ln -s "$point/second.raw" "$point/disk.img" ;;
        hardlink) ln "$point/disk.img" "$point/extra" ;;
        alias) echo disk0_name=second.raw >> "$point/demo.conf" ;;
        missing) rm "$point/second.raw" ;;
        hole) echo disk3_name=second.raw >> "$point/demo.conf" ;;
        opts) echo disk0_opts=ro >> "$point/demo.conf" ;;
        disktype) echo disk0_type=ahci-cd >> "$point/demo.conf" ;;
        filename) echo disk0_name=../../outside >> "$point/demo.conf" ;;
        alignment) echo short > "$point/disk.img" ;;
        unsafe_config) rm "$point/demo.conf"; ln -s "$src/demo.conf" "$point/demo.conf" ;;
        unsafe_point) mv "$point" "$fixture/moved"; ln -s "$fixture/moved" "$point" ;;
        memory) sed -e 's/memory=1G/memory=invalid/' "$src/demo.conf" > "$point/demo.conf" ;;
        uuid) sed -e "s/uuid=old-id/uuid=$newid/" "$src/demo.conf" > "$point/demo.conf" ;;
        stopped) echo stopped-v1-mock > "$src/record" ;;
        pending) mkdir "$guard" ;;
    esac
    refuse restore -d demo@demo-point other
    absent 'zfs create'; absent 'zfs rename'; absent 'zfs destroy'; absent 'start '
    [ "$f" = pending ] || seen 'zfs release -r'
done

for f in create occupied appeared stage_changed rename; do
    prepare_recovery "$f"
    echo private > "$fixture/foreign"
    refuse restore -d demo@demo-point other
    seen 'zfs create'; seen 'zfs release -r'; absent 'zfs destroy'; absent 'start '
    [ "$f" = rename ] || absent 'zfs rename'
    [ ! -e "$recovered" ] && [ "$(cat "$fixture/foreign")" = private ] || fail "unsafe recovery during $f"
done
[ ! -s "$fixture/unknown" ] || fail "$(cat "$fixture/unknown")"
echo 'snapshot-live: ok'
