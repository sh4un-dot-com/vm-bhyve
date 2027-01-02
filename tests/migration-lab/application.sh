#!/bin/sh
# SPDX-License-Identifier: BSD-2-Clause
# Exercise an established TCP connection and acknowledged writes on one VM.
set -eu
[ "$(uname -s)" = FreeBSD ] && [ "$(hostname)" = sender ] &&
    [ -f /lab/app-mode ] && [ "$(sysctl -n kern.vm_guest)" = kvm ] || exit 1
ssh(){ /usr/bin/ssh -F /lab/client.conf "$@"; }
obytes(){
    awk '
        NR==1 {for (i=1;i<=NF;i++) if ($i=="Obytes") col=i}
        $3 ~ /^<Link/ && col {print $col;exit}'
}
sent(){ netstat -ibn -I vtnet0 | obytes; }
for i in $(jot 12); do
    ssh peer true && break
    sleep 1
done
test "$(ssh peer hostname)" = receiver
g=guestlinux
mode=$(cat /lab/app-mode)
cpus=$(cat /lab/app-cpus)
echo "PAIR CPUS $cpus"
dir=/tmp/vms/guests/$g
if [ -f /lab/app-recordsize ]; then
    zfs create -o "recordsize=$(cat /lab/app-recordsize)" pool/guests/$g
else
    zfs create pool/guests/$g
fi
recordsize=$(zfs get -H -p -o value recordsize pool/guests/$g)
echo "PAIR RECORDSIZE $recordsize"
printf '%s\n' loader=uefi "cpu=$cpus" memory=384M \
    disk0_type=virtio-blk disk0_name=boot.raw \
    disk1_type=virtio-blk disk1_name=scratch.raw \
    network0_type=virtio-net network0_mac=58:9c:fc:01:52:03 > "$dir/$g.conf"
if [ -f /lab/app-early ]; then
    echo migration_early_announce=yes >> "$dir/$g.conf"
    echo 'PAIR EARLY yes'
else
    echo 'PAIR EARLY no'
fi
if [ -f /lab/app-rx ]; then
    echo migration_preserve_rx=yes >> "$dir/$g.conf"
    echo 'PAIR RX yes'
else
    echo 'PAIR RX no'
fi
cp /lab/linux-boot.raw "$dir/boot.raw"
truncate -s 4M "$dir/scratch.raw"
/lab/migration observer >/tmp/guest-observer.log 2>&1 &
observer=$!
set -- "$g"
if [ -f /lab/app-rx ]; then set -- "$@" -o migration.preserve_rx=true; fi
/lab/app-guest "$@" >"/tmp/$g.log" 2>&1 &
pid=$!
for i in $(jot 60); do
    [ ! -f /tmp/app-ready ] || break
    kill -0 "$pid" && kill -0 "$observer" || break
    sleep 1
done
[ -f /tmp/app-ready ] || { echo "Guest never acknowledged five writes"; exit 1; }
ifconfig bridge0 addr | grep -q '^58:9c:fc:01:52:03 .* tap0 '
bhyvectl --vm="$g" --check-snapshot
if [ "$mode" = local ]; then
    # Leave the observer and TAP on the sender throughout the checkpoint.
    snap="$dir/.zfs/snapshot/live"
    vm snapshot create -lp "$g@live"
    kill -0 "$pid"
    test ! -e "$dir/.vm-migration"
    test ! -e "$snap"
    /usr/bin/time -p vm snapshot create -l "$g@live"
    echo "confirmed $(/lab/migration clock)" >> /tmp/app-phases
    rc=0
    wait "$pid" || rc=$?
    test "$rc" = 5
    test ! -e "$dir/.vm-migration"
    test ! -e "$dir/suspending.lock"
    test -e "/dev/vmm/$g"
    touch /tmp/app-restored
    vm snapshot verify "$g@live"
    test -s "$snap/.vm-migration/checkpoint"
    test ! -e "$snap/.vm-migration/ready"
    if ! wait "$observer"; then
        cat /tmp/guest-observer.log /tmp/app-phases
        exit 1
    fi
    cat /tmp/guest-observer.log
    rm /tmp/guest-observer.log
    sed 's/^/APP TIME /' /tmp/app-phases
    count=$(cat /tmp/app-count)
    id=$(cat /tmp/app-id)
    if [ "$cpus" = 2 ]; then
        marker="BHYVE_MIGRATION_SMP count=$count run=$id"
        grep -Fq "$marker" /tmp/guest-console.log
        echo "PAIR SMP $marker"
    fi

    # Independently verify every acknowledged record after stopping the
    # resumed process. The first five were durable before preflight.
    bhyvectl --vm="$g" --precopy=/tmp/app-final
    bhyvectl --vm="$g" --suspend-delta=/tmp/app-final
    for i in $(jot 10); do [ -e "/dev/vmm/$g" ] || break; sleep 1; done
    test ! -e "/dev/vmm/$g"
    /lab/migration verify "$dir/scratch.raw" "$count" "$id"
    cmp "$dir/boot.raw" "$snap/boot.raw"
    dd if="$snap/scratch.raw" of=/tmp/captured bs=4096 count=5
    dd if="$dir/scratch.raw" of=/tmp/resumed bs=4096 count=5
    cmp /tmp/captured /tmp/resumed
    # Recovery must use the snapshot's disk bytes, including the older
    # scratch data. Never give a recovery guest the live guest's identity.
    recovery=/tmp/vms/guests/guestrecovery
    vm snapshot restore -d "$g@live" guestrecovery
    test ! -e /dev/vmm/guestrecovery
    test ! -e "$recovery/.vm-migration"
    test "$(zfs get -H -o value origin pool/guests/guestrecovery)" = -
    grep -q '^uuid=.' "$recovery/guestrecovery.conf"
    if grep -q '^network' "$recovery/guestrecovery.conf"; then exit 1; fi
    cmp "$snap/boot.raw" "$recovery/disk0.img"
    cmp "$snap/scratch.raw" "$recovery/disk1.img"
    vm snapshot verify "$g@live"
    if [ -f /lab/app-timing ]; then
        echo "PAIR LAUNCH $(cat /tmp/receiver-launch)"
        sed -n -e 's/^bhyve restore: /PAIR RESTORE /p' \
            -e 's/^bhyve ram bulk: /PAIR RAM BULK /p' \
            -e 's/^bhyve ram usage: /PAIR RAM USAGE /p' "/tmp/$g.log"
    fi
    echo 'PAIR DISK RECOVERY'
    echo 'PAIR LOCAL SNAPSHOT'
    echo 'PAIR PASS'
    exit 0
fi
if [ -f /lab/app-warm ]; then
    mode="${mode}W"
    vm migrate "-${mode}p" "$g" peer
    kill -0 "$pid"
    test ! -e "$dir/.vm-migration"
fi
echo "PAIR TRANSFER $mode"
(
    # Use the same monotonic clock as the observer, without adding a
    # network probe that might itself change the forwarding tables.
    until [ -f /tmp/before-pause ]; do sleep 0.1; done
    for i in $(jot 1200); do
        if ifconfig bridge0 addr | grep -q '^58:9c:fc:01:52:03 .* vtnet0 '; then
            echo "moved $(/lab/migration clock)" >> /tmp/app-phases
            exit 0
        fi
        sleep 0.05
    done
    exit 1
) &
watcher=$!
trap 'kill "$watcher" 2>/dev/null || :' EXIT
begin=$(sent)
/usr/bin/time -p vm migrate "-$mode" "$g" peer
end=$(sent)
test -f "$dir/.vm-migration/confirmed"
test ! -e "/dev/vmm/$g"
rc=0
wait "$pid" || rc=$?
test "$rc" = 5
touch /tmp/app-restored
if [ -f /lab/app-warm ]; then
    ssh peer 'left=$(find /var/run/vm-bhyve -name "prepare.*" -print) && test -z "$left"'
    echo 'PAIR PREPARED'
fi
test "$end" -gt "$begin"
echo "PAIR BYTES $mode $((end-begin))"
pause=$(obytes < /tmp/before-pause)
test "$pause" -gt "$begin" && test "$end" -gt "$pause" || exit 1
echo "PAIR CUTOVER BYTES $mode $((end-pause))"
# Preserve two samples *before* the observer drops a timed-out connection.
# A single sleeping RIP after a timeout says little about timer delivery.
# Leave the normal fast path alone, including the socket's 60 s timeout.
(
    for sample in 1 2; do
        sleep 5
        kill -0 "$observer" 2>/dev/null || exit 0
        echo "APP STALL sample=$sample sender_ns=$(/lab/migration clock)"
        netstat -an -p tcp | grep 45000 | sed 's/^/APP STALL /' || :
        # Bound the diagnostic connection separately from the observer.
        timeout 4 /usr/bin/ssh -n -F /lab/client.conf peer "
            netstat -ibn -I tap0
            for cpu in \$(jot $cpus 0); do
                bhyvectl --vm=$g --cpu=\$cpu --get-rip --get-rflags --get-intinfo --get-stats
            done" 2>&1 |
            awk '/^tap0|^vcpu|total number of vm exits|hlt was intercepted|timer interrupts generated|rip\[|rflags\[|intinfo/ {
                print "APP STALL", $0
            }'
    done
) &
monitor=$!
rc=0
wait "$observer" || rc=$?
kill "$monitor" 2>/dev/null || :
wait "$monitor" 2>/dev/null || :
if [ "$rc" -ne 0 ]; then
    cat /tmp/guest-observer.log
    cat /tmp/app-phases
    ifconfig bridge0 addr
    netstat -an -p tcp | grep 45000 || :
    ssh peer ifconfig bridge0 addr || :
    ssh peer netstat -ibn -I tap0 || :
    ssh peer bhyvectl --vm="$g" --get-active-cpus --get-debug-cpus --get-suspended-cpus || :
    for cpu in $(jot "$cpus" 0); do
        ssh peer bhyvectl --vm="$g" --cpu="$cpu" --get-rip --get-rflags --get-intinfo || :
    done
    ssh peer tail -n 12 /tmp/guest-console.log || :
    exit 1
fi
cat /tmp/guest-observer.log
wait "$watcher" || { echo "Guest MAC move not observed"; exit 1; }
trap - EXIT
sed 's/^/APP TIME /' /tmp/app-phases
rm /tmp/guest-observer.log
ifconfig bridge0 addr | grep -q '^58:9c:fc:01:52:03 .* vtnet0 '
ssh peer ifconfig bridge0 addr | grep -q '^58:9c:fc:01:52:03 .* tap0 '
echo "PAIR MAC $mode tap0 -> vtnet0"
if [ -f /lab/app-timing ]; then
    # Collect the receiver's own monotonic timestamps after client readback.
    ssh peer 'echo "PAIR ENTRY $(cat /tmp/receiver-entry)"
        echo "PAIR LAUNCH $(cat /tmp/receiver-launch)"
        sed -n -e "s/^bhyve restore: /PAIR RESTORE /p" \
            -e "s/^bhyve ram bulk: /PAIR RAM BULK /p" \
            -e "s/^bhyve ram usage: /PAIR RAM USAGE /p" /tmp/guestlinux.log'
fi
if [ -f /lab/app-rx ]; then
    saved=$(sed -n 's/^vtnet: saved pending TAP frames=\([0-9]*\).*/\1/p' "/tmp/$g.log")
    case "$saved" in
        0) ;;
        [1-8]) ssh peer cat "/tmp/$g.log" | grep -Fq "vtnet: staged pending TAP frames=$saved" ;;
        *) echo "Missing or invalid saved TAP frame count"; exit 1 ;;
    esac
    echo "PAIR RX FRAMES $saved"
fi
if [ "$cpus" = 2 ]; then
    # Reject an older image that never switched the worker between CPUs.
    marker="BHYVE_MIGRATION_SMP count=$(cat /tmp/app-count) run=$(cat /tmp/app-id)"
    ssh peer cat /tmp/guest-console.log | grep -Fq "$marker" ||
        { echo "Missing two-CPU readback marker"; exit 1; }
    echo "PAIR SMP $marker"
fi

# Stop the destination before independently reading its file-backed disks.
ssh peer bhyvectl --vm="$g" --precopy=/tmp/app-final
ssh peer bhyvectl --vm="$g" --suspend-delta=/tmp/app-final
ssh peer 'for i in $(jot 10); do
    [ -e /dev/vmm/guestlinux ] || exit 0
    sleep 1
done
exit 1'
ssh peer /lab/migration verify "$dir/scratch.raw" "$(cat /tmp/app-count)" "$(cat /tmp/app-id)"
original=$(sha256 -q "$dir/boot.raw")
received=$(ssh peer sha256 -q "$dir/boot.raw")
test -n "$original" && test "$original" = "$received" || exit 1
test -z "$(find /tmp -maxdepth 1 -name 'vm-migrate.*')"
if [ -x /lab/reuse ]; then
    # Both files belong to this trial's newly created dataset. Expansion
    # happens on the receiver and the scanner requires exactly two paths.
    ssh peer '/lab/reuse /tmp/vms/guests/guestlinux/.zfs/snapshot/*-s1b/.vm-migration/ram /tmp/vms/guests/guestlinux/.zfs/snapshot/*-s2/.vm-migration/ram'
fi
echo 'PAIR PASS'
