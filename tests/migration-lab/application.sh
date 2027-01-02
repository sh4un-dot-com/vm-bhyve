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
cp /lab/linux-boot.raw "$dir/boot.raw"
truncate -s 4M "$dir/scratch.raw"
/lab/migration observer >/tmp/guest-observer.log 2>&1 &
observer=$!
/lab/app-guest "$g" >"/tmp/$g.log" 2>&1 &
pid=$!
for i in $(jot 60); do
    [ ! -f /tmp/app-ready ] || break
    kill -0 "$pid" && kill -0 "$observer" || break
    sleep 1
done
[ -f /tmp/app-ready ] || { echo "Guest never acknowledged five writes"; exit 1; }
ifconfig bridge0 addr | grep -q '^58:9c:fc:01:52:03 .* tap0 '
bhyvectl --vm="$g" --check-snapshot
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
test "$end" -gt "$begin"
echo "PAIR BYTES $mode $((end-begin))"
pause=$(obytes < /tmp/before-pause)
test "$pause" -gt "$begin" && test "$end" -gt "$pause" || exit 1
echo "PAIR CUTOVER BYTES $mode $((end-pause))"
if ! wait "$observer"; then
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
echo 'PAIR PASS'
