#!/bin/bash
# SPDX-License-Identifier: BSD-2-Clause
# Two directory trees stand in for hosts. Use the real peer protocol, CLI,
# stream pipeline and state machine without a live VM, SSH or system ZFS.
set -eo pipefail
cd "$(dirname "$0")/.."
setvar(){ printf -v "$1" '%s' "$2"; }
for lib in util config help cmd run datastore device profile zfs backup migration; do . "./lib/vm-$lib"; done
(
    VM_CONFIG=""
    if migration::early_announce; then exit 1; fi
    for value in no typo 1; do
        VM_CONFIG="migration_early_announce=$value"
        if migration::early_announce; then exit 1; fi
    done
    VM_CONFIG=migration_early_announce=yes
    migration::early_announce
    if migration::preserve_rx; then exit 1; fi
    for value in no typo 1; do
        VM_CONFIG="migration_preserve_rx=$value"
        if migration::preserve_rx; then exit 1; fi
    done
    VM_CONFIG=migration_preserve_rx=yes
    migration::preserve_rx
    if migration::early_announce; then exit 1; fi
)
fixture=$(mktemp -d)
trap 'rm -rf "$fixture"' EXIT
log="$fixture/events"
VM_HOST_ARCH=amd64 VM_ZFS=1 VM_DATASTORE_LIST=default VM_ZFS_DATASET=src/vms
vm_dir="$fixture/src"
src="$vm_dir/demo"
dst="$fixture/dst/demo"
fault=
host=src
fail(){ echo "migration: $*" >&2; cat "$fixture/output" "$log" >&2; exit 1; }
seen(){ grep -qF -- "$1" "$log" || fail "expected $1"; }
absent(){ if grep -qF -- "$1" "$log"; then fail "unexpected $1"; fi; }
setup(){
    rm -rf "$fixture"/{src,dst,running,received,staged}
    mkdir -p "$src" "$fixture/dst"
    printf '%s\n' loader=uefi memory=1G disk0_type=virtio-blk disk0_name=disk.img > "$src/demo.conf"
    touch "$src/disk.img" "$fixture/running"
    : > "$log"
    fault="$1"
}
run(){ (cmd::parse migrate "$@" demo target) >"$fixture/output" 2>&1 || fail "rejected $*"; }
reject(){
    if (cmd::parse migrate "$@" demo target) >"$fixture/output" 2>&1; then fail "accepted $*"; fi
    absent 'src destroy'
}
profile::guard(){ "$@"; }
backup::lock_guest(){ :; }
vm::local_worker_active(){ [ "$host" = src ] && [ -f "$fixture/running" ]; }
device::guest_has_vm(){ vm::local_worker_active; }
device::guest_is_running(){ vm::local_worker_active; }
vm::bhyve_pid(){ vm::local_worker_active && echo 450; }
util::process_start(){ echo "${writer_start:-original}"; }
sleep(){ :; }
core::stop_one(){
    echo stop >> "$log"
    [ "$fault" != stop ] || return 1
    [ "$fault" = timeout ] || rm -f "$fixture/running"
}
util::check_bhyve_suspend(){ [ "$fault" != disabled ]; }
sysctl(){ echo "fake kernel and CPU"; }
sha256(){ [ "$#" != 1 ] || cat >/dev/null; echo fake; }
bhyvectl(){
    local path="${2#*=}"
    echo "$host bhyvectl $*" >> "$log"
    case "$2" in
        '') echo '--suspend-delta=<file>' ;;
        --check-snapshot) [ "$fault" != device ] ;;
        --check-precopy-track) [ "$host" = src ] && [ "$fault" != device ] && [ "$fault" != untracked ] ;;
        --precopy=*) echo seed > "$path" ;;
        --precopy-track=*)
            [ "$fault" != track ] && [ -f "$fixture/running" ] || return 1
            echo tracked > "$path" ;;
        --precopy-refresh=*)
            [ -f "$fixture/running" ] && [ -f "$src/.vm-migration/seed" ] &&
                [ "$(cat "$path")" = tracked ] && [ "$fault" != refresh ] || return 1
            echo refreshed >> "$path" ;;
        --suspend-delta=*)
            [ "$fault" != suspend ] || return 1
            echo delta >> "$path"
            echo state > "$path.kern"
            [ "$fault" = partial ] || echo meta > "$path.meta"
            rm "$fixture/running"
            rm -f "$src/suspending.lock" ;;
        --get-vm-pid) [ "$fault" != ipc ] ;;
        *) return 1 ;;
    esac
}
core::__start(){
    echo "start $1" >> "$log"
    [ ! -e "$fixture/running" ] && [ "$host" = dst ] || return 1
    if [ -d "$dst/.vm-migration" ]; then
        grep -q delta "$dst/.vm-migration/ram" && migration::claim "$dst/.vm-migration" || return 1
    fi
    [ "$fault" != start ]
}
profile::guest_started(){ return 0; }
profile::wait_started(){ [ "$fault" != worker ]; }
zpool(){ return 1; }
zfs(){
    local last="${!#}"
    echo "$host $*" >> "$log"
    case "$*" in
        'list -H -d 1 -o name dst/vms')
            echo dst/vms
            if [ -f "$fixture/received" ] || [ "$fault" = collision ]; then echo dst/vms/demo; fi ;;
        'list -H -r -t filesystem,volume -o name,type -s name src/vms/demo')
            printf 'src/vms/demo\tfilesystem\n'
            if [ "$fault" = child ] || { [ "$fault" = final_child ] && [ -f "$src/.vm-migration/complete" ]; }; then
                printf 'src/vms/demo/data\tvolume\n'
            fi ;;
        'list -H -r -t filesystem,volume -o name src/vms/demo') echo src/vms/demo ;;
        get*' origin '*) if [ "$fault" = clone ]; then printf 'src/vms/demo\tsrc/images/base@original\n'; else echo -; fi ;;
        get*' encryption '*) [ "$fault" != encryption ] || return 1; printf '%s\n' "${fixture_encryption-off}" ;;
        get*' guid '*)
            if [ "$5" = name,value ]; then printf '%s\t' "$last"; fi
            if [[ "$fault:$last" = final_guid_error:dst/vms/demo@*-s2 ]]; then echo 99; return 1; fi
            if [[ "$fault:$last" = resume_guid_error:dst/vms/demo@*-s2 ]] && [ -f "$src/.vm-migration/handoff" ]; then
                echo 99; return 1
            fi
            if [ "$host" = dst ] && { [ "$fault" = guid ] ||
                { [ "$fault" = child ] && [[ "$last" = */data@* ]]; } ||
                { [ "$fault" = refresh_guid ] && [[ "$last" = *-s1b ]]; } ||
                { [ "$fault" = final ] && [[ "$last" = *-s2 ]]; }; }; then echo 100; else echo 99; fi ;;
        'get -H -p -o property,value written@'*',mounted,canmount,mountpoint dst/vms/demo')
            [ "$host" = dst ] || return 1
            local written="${6%%,*}" bytes=0 mounted=no canmount=noauto path="$dst"
            case "$fault" in
                resume_snap) written=written@other ;;
                resume_dirty) bytes=1 ;;
                resume_mounted) mounted=yes ;;
                resume_canmount) canmount=on ;;
                resume_path) path="$dst/other" ;;
                resume_column) mounted=$'no\textra' ;;
                warm_changed) if [ -f "$fixture/changed" ]; then bytes=1; fi ;;
            esac
            # Deliberately return the properties out of order.
            printf 'mountpoint\t%s\n%s\t%s\nmounted\t%s\n' "$path" "$written" "$bytes" "$mounted"
            [ "$fault" = resume_missing ] || printf 'canmount\t%s\n' "$canmount"
            case "$fault" in
                resume_duplicate) printf 'mounted\tno\n' ;;
                resume_unknown) printf 'readonly\toff\n' ;;
                resume_error) return 1 ;;
            esac ;;
        get*' written@'*)
            case "$fault:$*" in
                dirty:*|refresh_dirty:*-s1b\ *) echo 1 ;;
                written_error:*) echo 0; return 255 ;;
                *) echo 0 ;;
            esac ;;
        get*' mounted '*)
            if [ -d "$dst" ] && [ "$fault" != unmounted ]; then echo yes; else echo no; fi ;;
        'snapshot -r '*|'destroy -r '*|'set canmount=on '*) : ;;
        'send -v '*|'send -p '*)
            printf 'zfs stream\n'
            [ "$fault" != send ] && [[ "$fault:$last" != refresh_send:*-s1b && "$fault:$last" != final_send:*-s2 ]] ;;
        'receive '*)
            cat > "$fixture/received"
            [ "$fault" != receive ] || return 1
            if [ "$fault" = final_receive ] && [ -f "$src/.vm-migration/complete" ]; then return 1; fi
            case "$*" in
                *-u*)
                    [[ "$*" = *canmount=noauto* ]] || return 1
                    # The receiver sees the sent image, without subsequent
                    # local changes to the source handoff record.
                    rm -rf "$fixture/staged"
                    cp -R "$src" "$fixture/staged" || return 1
                    case "$fault" in
                        changed) echo cpu=2 >> "$src/demo.conf" ;;
                        marker) touch "$src/.vm-migration/ready" ;;
                    esac ;;
                *) mkdir -p "$vm_dir/${last##*/}"; cp "$src/demo.conf" "$src/disk.img" "$vm_dir/${last##*/}/" ;;
            esac ;;
        'mount dst/vms/demo') cp -R "$fixture/staged" "$dst" ;;
        *) echo "unexpected zfs $*" >&2; return 1 ;;
    esac
}
ssh() (
    # A real peer starts a new shell and must enable its own pipeline checks.
    set +o pipefail
    local vm_dir="$fixture/dst" host=dst VM_ZFS_DATASET=dst/vms
    [ "$1" != -n ] || { shift; exec </dev/null; }
    [ "$1" = -- ] && [ "$2" = target ] || exit 1
    shift 2
    if [ "$fault" = ssh ]; then exit 255; fi
    if [ "$fault" = arch ]; then VM_HOST_ARCH=arm64; fi
    if [ "${9:-}" = '&&' ]; then
        [ "$#" -eq 17 ] && [[ "${17}" =~ ^dst/vms/demo@.+-(s1|s1b|s2)$ ]] &&
            [ "$*" = "zfs receive -u -x mountpoint -o canmount=noauto dst/vms/demo && zfs get -H -p -o name,value guid ${17}" ] || exit 1
        [ "$fault" != compound_denied ] || exit 1
        zfs receive -u -x mountpoint -o canmount=noauto dst/vms/demo || exit 1
        local rc=0 reply
        reply=$(zfs get -H -p -o name,value guid "${17}") || rc=$?
        if [[ "${17}" != *-s2 ]]; then
            [ "$fault" = seed_extra ] || { echo "$reply"; exit "$rc"; }
            printf '%s\nextra\n' "$reply"
            exit 0
        fi
        case "$fault" in
            receipt_lost) echo "$reply"; exit 255 ;;
            receipt_empty) exit 0 ;;
            receipt_snap) printf 'dst/vms/demo@other-s2\t99\n' ;;
            receipt_dataset) printf 'dst/vms/other@%s\t99\n' "${17##*@}" ;;
            receipt_space) printf '%s 99\n' "${17}" ;;
            receipt_extra) printf '%s\nextra\n' "$reply" ;;
            *) echo "$reply" ;;
        esac
        exit "$rc"
    elif [[ "$*" = 'vm migrate -cd default prepare demo '* && "$fault" = warm_receipt_* ]]; then
        shift
        reply=$(cmd::parse "$@") || exit 1
        case "$fault" in
            warm_receipt_lost) echo "$reply"; exit 255 ;;
            warm_receipt_wrong) echo "${reply/|99|/|999|}"; exit 0 ;;
            warm_receipt_extra) printf '%s\nextra\n' "$reply"; exit 0 ;;
        esac
    elif [ "$*" = 'vm migrate -cd default check-zstd demo final-guid-v1' ]; then
        case "$fault" in
            legacy|legacy_bad) exit 1 ;;
            codec_version) echo zstd-ldm-v2; exit 0 ;;
            codec_extra) printf 'zstd-ldm-v1+final-guid-v1\nextra\n'; exit 0 ;;
            codec_lost) echo zstd-ldm-v1+final-guid-v1; exit 255 ;;
            codec_empty) exit 255 ;;
            codec_error) echo zstd-ldm-v1+final-guid-v1; exit 1 ;;
        esac
    elif [ "$*" = 'vm migrate -cd default check-zstd demo' ] && [ "$fault" = legacy_bad ]; then
        echo zstd-ldm-v2; exit 0
    elif [[ "$*" = 'vm migrate -cd default receive-zstd demo dst/vms/demo final-guid-v1 '* && "$fault" = receipt_* ]]; then
        shift
        reply=$(cmd::parse "$@") || exit 1
        case "$fault" in
            receipt_lost) echo "$reply"; exit 255 ;;
            receipt_empty) exit 0 ;;
            receipt_snap) echo 'final-guid-v1|other-s2|99'; exit 0 ;;
            receipt_extra) printf '%s\nextra\n' "$reply"; exit 0 ;;
        esac
    fi
    case "$1" in
        vm) shift; cmd::parse "$@" ;;
        zfs|zpool) "$@" ;;
        *) exit 1 ;;
    esac
)

# Shared two-host fixture for focused migration tests.
if [[ "${BASH_SOURCE[0]}" != "$0" ]]; then return 0; fi

# A guest or worker can appear while waiting for the lifecycle lock. Probe
# once under that lock, after reading the received image and before mount.
(
    vm_dir="$fixture/dst" VM_ZFS_DATASET=dst/vms host=dst
    profile::guard(){
        local locked=yes
        [ "$1" = migration::resume ] || return 1
        "$@"
    }
    device::guest_has_vm(){
        echo "guest ${locked:-no}" >>"$log"
        [ "${locked:-no}" = yes ] && [ "$fault" = running ]
    }
    vm::local_worker_active(){
        echo "worker ${locked:-no}" >>"$log"
        [ "${locked:-no}" = yes ] && [ "$fault" = launching ]
    }
    for f in running launching; do
        setup "$f"
        if (cmd::parse migrate -cd default resume demo id-s2 99) >"$fixture/output" 2>&1; then
            fail "accepted a $f guest on resume"
        fi
        grep -q 'destination guest is already in use' "$fixture/output" || fail "missed $f guest"
        absent 'guest no'; absent 'worker no'; absent 'dst mount '; absent 'start demo'
        [ "$(grep -c '^guest yes$' "$log")" = 1 ] || fail "unexpected guest scan count"
        if [ "$f" = launching ]; then
            [ "$(grep -c '^worker yes$' "$log")" = 1 ] || fail "unexpected worker scan count"
        fi
    done
    # Other peer actions still reject an existing worker before preflight.
    vm::local_worker_active(){ return 0; }
    if (cmd::parse migrate -cd default inspect demo live new) >"$fixture/output" 2>&1; then
        fail "inspect accepted a busy guest"
    fi
    grep -q 'destination guest is already in use' "$fixture/output" || fail 'inspect missed active worker'
)

setup
run -p -l
seen "src bhyvectl --vm=demo --check-snapshot"
absent 'src snapshot'
absent 'stop'
[ ! -e "$src/.vm-migration" ] || fail "preflight changed storage"
for f in arch collision ssh disabled device; do setup "$f"; reject -l; absent 'src snapshot'; done
for opt in -n -x -1 -2 -t; do setup; reject -l "$opt"; absent 'src snapshot'; done
for setting in passthru4=1/0/0 disk2_dev=custom disk2_dev=9p usb1_bus=2 input1_path=/dev/input/event2; do
    setup; echo "$setting" >> "$src/demo.conf"; reject -p; absent 'src snapshot'
done
setup; touch "$src/demo.save"; reject -p
setup; rm "$src/disk.img"; reject -p
setup unmounted; rm "$fixture/running"; reject -x
setup; rm "$fixture/running"; run -x; seen 'src destroy -r src/vms/demo'
setup; echo otherhost > "$src/run.lock"; rm "$fixture/running"; reject -p
setup; reject -d 'bad store'
setup; reject -2 -i '../bad'
for f in guid child send receive; do setup "$f"; reject -x; absent stop; absent 'start demo'; done
for f in stop timeout final; do setup "$f"; reject -x; seen stop; absent 'start demo'; done
for f in start worker; do setup "$f"; reject -x; seen 'start demo'; done
setup; run -t -x
seen 'start demo'; seen 'src destroy -r src/vms/demo'
[ "$(grep -c 'src snapshot' "$log")" = 3 ] || fail "missing stage"
setup; run -1; absent stop; absent 'start demo'
base=$(sed -n 's/^src snapshot -r .*@//p' "$log")
run -2 -i "$base" -n
seen stop; absent 'start demo'; seen "send -v -R -i src/vms/demo@$base"
setup; rm "$fixture/running"; run -r demo2
[ -f "$fixture/dst/demo2/demo2.conf" ] || fail "rename"
absent stop; absent 'start demo'
for f in dirty suspend partial final ipc; do
    setup "$f"; reject -l; absent stop
    [ "$f" = ipc ] || absent 'start demo'
    [ -d "$src/.vm-migration" ] || fail "missing source fence"
    status=$(cmd::parse migrate recover status demo)
    case "$f" in
        dirty) [[ "$status" = *cancel-seed* ]] || fail "incomplete seed not identified" ;;
        suspend|partial) [[ "$status" = *'No confirmed checkpoint'* ]] || fail "uncertain suspend" ;;
        final) [[ "$status" = *'Checkpoint files present'* ]] || fail "complete checkpoint" ;;
        ipc) [[ "$status" = *'Outcome uncertain'* ]] || fail "ambiguous handoff" ;;
    esac
    if [ "$f" != dirty ]; then
        id=$(awk '/^Attempt / { print $2 }' <<< "$status")
        if (cmd::parse migrate recover cancel-seed demo "$id") >"$fixture/output" 2>&1; then fail "cancel after $f"; fi
        [ -d "$src/.vm-migration" ] || fail "lost guard after $f"
    fi
done
setup dirty; reject -l
guard="$src/.vm-migration"
id=$(device::file_get "$guard/seed" attempt)
refuse_cancel(){
    if (cmd::parse migrate recover cancel-seed demo "$1") >"$fixture/output" 2>&1; then fail "unsafe cancellation"; fi
    [ -e "$guard/seed" ] || fail "failed cancellation lost metadata"
}
refuse_cancel stale
writer_start=reused refuse_cancel "$id"
rm "$fixture/running"; refuse_cancel "$id"; touch "$fixture/running"
touch "$src/demo.save"; refuse_cancel "$id"; rm "$src/demo.save"
touch "$guard/unknown"; refuse_cancel "$id"; rm "$guard/unknown"
touch "$guard/ready"; refuse_cancel "$id"; rm "$guard/ready"
cp "$guard/seed" "$fixture/seed"
sed 's/^guid=.*/guid=other/' "$fixture/seed" > "$guard/seed"; refuse_cancel "$id"
cp "$fixture/seed" "$guard/seed"
mv "$guard/ram" "$fixture/ram"; ln -s "$fixture/ram" "$guard/ram"
refuse_cancel "$id"
rm "$guard/ram"; mv "$fixture/ram" "$guard/ram"
(
    # Exercise both real operation locks under the private test root.
    VM_TEST_ROOT="$fixture"
    . ./lib/vm-backup
    . ./lib/vm-profile
    mkdir -p "$fixture/run/backup"
    ( util::lock_fd 4 0; refuse_cancel "$id" ) 4>>"$fixture/run/backup/guest-demo.lock"
    ( util::lock_fd 4 0; refuse_cancel "$id" ) 4>>"$fixture/run/profile.lock"
    cmd::parse migrate recover cancel-seed demo "$id" > "$fixture/output"
)
[ ! -e "$guard" ] && [ -e "$fixture/running" ] && [ -d "$fixture/staged" ] || fail "seed cleanup"
absent 'src destroy'; absent 'start demo'; absent 'suspend-delta='
cmd::parse migrate recover status demo | grep -q 'no local migration guard'
setup ipc; reject -l
guard="$dst/.vm-migration"
[ -e "$guard/consumed" ] || fail "worker didn't claim the restore"
if migration::claim "$guard"; then fail "claimed a consumed checkpoint"; fi
cp "$guard/consumed" "$guard/ready"
if migration::claim "$guard"; then fail "claimed conflicting markers"; fi
rm "$guard/ready"
ln -s "$guard/consumed" "$guard/ready"
if migration::claim "$guard"; then fail "claimed a linked marker"; fi
(
    vm_dir="$fixture/dst" VM_ZFS_DATASET=dst/vms host=dst
    if (cmd::parse migrate recover status demo) >"$fixture/output" 2>&1; then fail "accepted conflicting markers"; fi
    rm "$guard/ready"
    cmd::parse migrate recover status demo | grep -q 'already claimed'
)
# A failed final metadata check must leave the source fenced and the
# destination unmounted, even when the query printed valid values.
for f in resume_guid_error resume_snap resume_dirty resume_mounted resume_canmount resume_path \
    resume_column resume_missing resume_duplicate resume_unknown resume_error; do
    setup "$f"; reject -l
    [ "$f" = resume_guid_error ] || seen 'dst get -H -p -o property,value written@'
    absent 'dst mount '; absent 'start demo'
    [ -f "$src/.vm-migration/handoff" ] && [ ! -e "$dst" ] || fail "lost fence after $f"
done
setup; run -l
id=$(device::file_get "$src/.vm-migration/complete" attempt)
seen "dst get -H -p -o property,value written@$id-s2,mounted,canmount,mountpoint dst/vms/demo"
[ "$(grep -c '^dst get -H -p -o property,value ' "$log")" = 1 ] || fail 'repeated resume metadata check'
seen 'src bhyvectl --vm=demo --precopy='
absent '--precopy-track='
absent '--precopy-refresh='
seen 'src bhyvectl --vm=demo --suspend-delta='
seen 'dst receive -u -x mountpoint -o canmount=noauto'
seen 'start demo'; seen 'dst bhyvectl --vm=demo --get-vm-pid'
seen 'dst set canmount=on'; absent stop
[ ! -d "$dst/.vm-migration" ] && [ -e "$src/.vm-migration/complete" ] || fail "checkpoint lifecycle"
cmd::parse migrate recover status demo | grep -q 'acknowledged resume'
if ( VM_DS_PATH="$vm_dir"; _name=demo; vm::lock_locked ) > "$fixture/block" 2>&1; then fail "unfenced source"; fi
grep -q 'migration pending' "$fixture/block" || fail "missing source guard"

# -D requests a running refresh, never a silent fallback to ordinary -l.
for opt in -D -Dt -lDt -lD1 -lDn -lDx; do setup; reject "$opt"; absent 'src snapshot'; done
for f in device untracked; do
    setup "$f"; reject -lD
    seen 'src bhyvectl --vm=demo --check-precopy-track'
    absent 'src snapshot'; absent 'src bhyvectl --vm=demo --precopy'
    [ ! -e "$src/.vm-migration" ] || fail 'unsupported tracker changed storage'
done
setup; run -lDp -d default
seen 'src bhyvectl --vm=demo --check-precopy-track'
absent 'src snapshot'; absent 'src bhyvectl --vm=demo --precopy'
grep -q 'tracked RAM refresh' "$fixture/output" || fail 'plan omitted running refresh'
[ ! -e "$src/.vm-migration" ] || fail 'tracked preflight changed storage'
for f in track guid dirty written_error changed marker refresh refresh_send refresh_guid refresh_dirty; do
    setup "$f"; reject -lD
    absent 'src bhyvectl --vm=demo --suspend-delta='; absent 'start demo'; absent stop
    [ -f "$src/.vm-migration/seed" ] && [ -f "$fixture/running" ] || fail "lost seed or writer on $f"
    case "$f" in
        track|guid|dirty|written_error|changed|marker) absent 'src bhyvectl --vm=demo --precopy-refresh=' ;;
        refresh) absent '-s1b' ;;
        *) seen 'src bhyvectl --vm=demo --precopy-refresh=' ;;
    esac
    [ "$f" != marker ] || continue
    id=$(device::file_get "$src/.vm-migration/seed" attempt)
    cmd::parse migrate recover cancel-seed demo "$id" > "$fixture/output" || fail "cancel after $f"
    [ ! -e "$src/.vm-migration" ] && [ -f "$fixture/running" ] || fail "seed cleanup after $f"
    absent 'src destroy'
done
setup; run -lD
id=$(device::file_get "$src/.vm-migration/complete" attempt)
base=src/vms/demo@"$id"
seen 'src bhyvectl --vm=demo --precopy-track='
seen 'src bhyvectl --vm=demo --precopy-refresh='
seen "src send -p -i $base-s1 $base-s1b"
seen "src send -p -i $base-s1b $base-s2"
seen 'src bhyvectl --vm=demo --suspend-delta='
seen 'start demo'; absent stop
[ "$(cat "$fixture/staged/.vm-migration/ram")" = $'tracked\nrefreshed\ndelta' ] || fail 'wrong final RAM'
[ "$(grep -c '^dst receive -u -x mountpoint -o canmount=noauto' "$log")" = 3 ] || fail 'missing fenced receive'
for stage in s1 s1b; do
    seen "dst get -H -p -o value written@$id-$stage dst/vms/demo"
    seen "src destroy -r $base-$stage"
done
[ -f "$src/.vm-migration/confirmed" ] && [ ! -e "$dst/.vm-migration" ] || fail 'tracked migration handoff'
echo 'migration: ok'
