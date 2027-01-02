#!/bin/bash
# SPDX-License-Identifier: BSD-2-Clause
# Use the real probe, sender, peer and receive pipelines. Start each shell
# without pipefail so the test cannot supply a missing production check.
source "$(dirname "$0")/migration-mux.sh"
set +o pipefail

encode='-q -1 --single-thread --long=26 --check -c'
decode='-q -d -c -M64M --no-pass-through'
codec(){
    local header
    if [ -x /usr/bin/zstd ]; then
        /usr/bin/zstd "$@"
    elif [ "$*" = "$encode" ]; then
        # Minimal framed stream for hosts without the native CLI.
        printf 'mock-zstd\n'
        cat
    else
        IFS= read -r header && [ "$header" = mock-zstd ] && cat
    fi
}

zstd(){
    local operation phase=probe
    [ ! -f "$src/.vm-migration/seed" ] || phase=seed
    [ ! -f "$src/.vm-migration/complete" ] || phase=final
    case "$*" in
        "$encode") operation=encode ;;
        "$decode") operation=decode ;;
        *) echo "unexpected codec options: $*" >&2; return 1 ;;
    esac
    echo "$host $phase $operation" >> "$log"
    if [ "$fault:$host:$phase:$operation" = corrupt:src:probe:decode ]; then
        codec "$@" >/dev/null || return 1
        printf 'corrupt'
        return 0
    fi
    # Fail after delivering *all* bytes, so a downstream command can
    # succeed even when a checksum or upstream exit status is bad.
    codec "$@" || return 1
    [ "$fault" != "$host-$phase-$operation" ] || return 42
}

check='vm migrate -cd default check-zstd demo'
receive='vm migrate -cd default receive-zstd demo dst/vms/demo'
fenced='dst receive -u -x mountpoint -o canmount=noauto dst/vms/demo'
setup; run -l
absent 'probe encode'; absent 'check-zstd'; absent 'receive-zstd'
seen 'direct -- target zfs receive'
for opt in -Z -Zp -tZ -lZn; do setup; reject "$opt"; absent 'src snapshot'; done

setup; run -lZDMCp -d default; cleaned
seen "mux -n -- target $check final-guid-v1"
for side in src dst; do seen "$side probe encode"; seen "$side probe decode"; done
absent 'src snapshot'; absent 'receive-zstd'
[ ! -e "$src/.vm-migration" ] || fail 'codec preview created a guard'

for f in src-probe-encode src-probe-decode dst-probe-encode dst-probe-decode corrupt \
    codec_version codec_extra codec_lost codec_empty codec_error legacy_bad; do
    setup "$f"; reject -lZ
    absent 'src snapshot'; absent 'src bhyvectl --vm=demo --precopy'; absent 'receive-zstd'
    if [ "$f" != legacy_bad ] && grep -qxF "direct -n -- target $check" "$log"; then fail "downgrade on $f"; fi
    [ ! -e "$src/.vm-migration" ] || fail "failed probe touched source on $f"
done

# Only the exact datastore and guest pair can be a destination.
refuse_peer(){
    if ssh -- target vm migrate -cd default receive-zstd demo "$@" </dev/null >"$fixture/output" 2>&1; then
        fail "accepted receiver arguments $*"
    fi
    absent 'dst receive '; absent 'dst probe decode'
}
setup
reply=$(ssh -n -- target vm migrate -cd default check-zstd demo) || fail 'receiver probe'
[ "$reply" = zstd-ldm-v1 ] || fail 'unexpected receiver protocol'
setup
refuse_peer
refuse_peer src/vms/demo
refuse_peer dst/vms/other
refuse_peer dst/vms/demo@seed
refuse_peer dst/vms/demo extra
refuse_peer dst/vms/demo final-guid-v1
refuse_peer dst/vms/demo final-guid-v1 ../bad-s2
refuse_peer dst/vms/demo final-guid-v1 demo-s1
refuse_peer dst/vms/demo final-guid-v1 demo-s2 extra
refuse_peer dst/vms/demo final-guid-v2 demo-s2
if printf 'zfs stream\n' | ssh -- target vm migrate -cd default receive-zstd demo dst/vms/demo >"$fixture/output" 2>&1; then
    fail 'receiver accepted an uncompressed stream'
fi
seen 'dst probe decode'
[ ! -s "$fixture/received" ] || fail 'decoder passed raw bytes through'

# An old peer refuses extended checks. Both streams and the separate GUID
# query must then retain the original wire format.
setup legacy; run -lZ
id=$(device::file_get "$src/.vm-migration/complete" attempt)
seen "direct -n -- target $check final-guid-v1"
grep -qxF "direct -n -- target $check" "$log" || fail 'missing legacy probe'
[ "$(grep -cxF "direct -- target $receive" "$log")" = 2 ] || fail 'changed legacy stream'
seen "direct -n -- target zfs get -H -p -o value guid dst/vms/demo@$id-s2"
seen 'start demo'

setup; run -lZ
id=$(device::file_get "$src/.vm-migration/complete" attempt)
seen "direct -n -- target $check final-guid-v1"
grep -qxF "direct -- target $receive" "$log" || fail 'changed seed stream'
seen "direct -- target $receive final-guid-v1 $id-s2"
seen "direct -n -- target zfs get -H -p -o value guid dst/vms/demo@$id-s1"
absent "direct -n -- target zfs get -H -p -o value guid dst/vms/demo@$id-s2"
[ "$(grep -cxF "dst get -H -p -o value guid dst/vms/demo@$id-s2" "$log")" = 2 ] || fail 'missing GUID recheck'
[ "$(grep -cxF "src get -H -p -o value guid src/vms/demo@$id-s2" "$log")" = 1 ] || fail 'repeated source query'
seen "direct -- target vm migrate -cd default resume demo $id-s2 99"
absent 'direct -- target zfs receive'
for phase in seed final; do seen "src $phase encode"; seen "dst $phase decode"; done
[ "$(grep -cxF "$fenced" "$log")" = 2 ] || fail 'missing fenced receive'
grep -qx 'zfs stream' "$fixture/received" || fail 'stream round trip'
seen 'start demo'

setup; run -lZDMC -d default; cleaned
id=$(device::file_get "$src/.vm-migration/complete" attempt)
[ "$(grep -cxF "mux -- target $receive" "$log")" = 2 ] || fail 'changed seed or refresh stream'
seen "mux -- target $receive final-guid-v1 $id-s2"
absent "mux -n -- target zfs get -H -p -o value guid dst/vms/demo@$id-s2"
[ "$(grep -cxF "$fenced" "$log")" = 3 ] || fail 'missing tracked fenced receive'
[ "$(grep -c '^src send -p -c -L -i ' "$log")" = 2 ] || fail 'missing native compression'
seen 'src bhyvectl --vm=demo --precopy-refresh='
seen 'start demo'

for f in src-seed-encode dst-seed-decode send receive; do
    setup "$f"; reject -lZ
    seen "$fenced"; absent 'src bhyvectl --vm=demo --suspend-delta='; absent 'start demo'
    [ -f "$src/.vm-migration/seed" ] && [ -f "$fixture/running" ] || fail "lost writer or seed on $f"
    grep -qx 'zfs stream' "$fixture/received" || fail "receiver lost data before $f"
    status=$(cmd::parse migrate recover status demo)
    [[ "$status" = *cancel-seed* ]] || fail "no seed recovery on $f"
done
for f in src-final-encode dst-final-decode final final_child final_send final_guid_error \
    receipt_lost receipt_empty receipt_snap receipt_extra; do
    setup "$f"; reject -lZ
    seen 'src bhyvectl --vm=demo --suspend-delta='; absent 'start demo'
    seen "$receive final-guid-v1 "
    [ -f "$src/.vm-migration/complete" ] && [ ! -f "$fixture/running" ] || fail "lost checkpoint on $f"
    [ ! -e "$src/.vm-migration/handoff" ] || fail "premature handoff on $f"
    absent 'vm migrate -cd default resume '
done
setup resume_guid_error; reject -lZ
seen 'vm migrate -cd default resume '; absent 'dst mount '; absent 'start demo'
[ -f "$src/.vm-migration/handoff" ] || fail 'lost source fence after unconfirmed resume'
if [ -x /usr/bin/zstd ]; then
    # Repeated bytes well beyond the ordinary level-one window should
    # match even when the contents of one block are incompressible.
    setup
    head -c 4194304 /dev/urandom > "$fixture/block"
    cat "$fixture/block" "$fixture/block" > "$fixture/payload"
    migration::encode < "$fixture/payload" > "$fixture/frame"
    bytes=$(wc -c < "$fixture/frame")
    [ "$bytes" -lt 5242880 ] || fail 'missing long-distance matches'
    migration::decode < "$fixture/frame" > "$fixture/output"
    cmp "$fixture/payload" "$fixture/output" || fail 'lossy round trip'
    # A real truncated footer may still yield all payload bytes.
    if head -c "$((bytes - 2))" "$fixture/frame" |
        ssh -- target vm migrate -cd default receive-zstd demo dst/vms/demo >"$fixture/output" 2>&1; then
        fail 'receiver ignored truncated Zstandard footer'
    fi
fi
echo 'migration-zstd: ok'
