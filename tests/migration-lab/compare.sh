#!/bin/sh
# SPDX-License-Identifier: BSD-2-Clause
set -e
[ "$(uname -s)" = FreeBSD ] && [ "$(hostname)" = sender ] &&
    [ -f /lab/client.conf ] && [ "$(sysctl -n kern.vm_guest)" = kvm ] || exit 1
ssh(){ /usr/bin/ssh -F /lab/client.conf "$@"; }
sent(){
    netstat -ibn -I vtnet0 | awk 'NR==1 {for (i=1;i<=NF;i++) if ($i=="Obytes") col=i}
        $3 ~ /^<Link/ && col {print $col;exit}'
}
netstat -ibn -I vtnet0
for i in $(jot 12); do
    ssh peer true && break
    sleep 1
done
ssh peer hostname
for mode in l lM lC lMC; do
    g=guest$mode
    dir=/tmp/vms/guests/$g
    zfs create pool/guests/$g
    printf '%s\n' loader=uefi cpu=1 memory=64M disk0_type=virtio-blk disk0_name=disk.img > "$dir/$g.conf"
    yes "lab test 0123456789 fixed workload" | head -c 16777216 > "$dir/disk.img"
    bhyve -HP -c 1 -m 64M -s 0,hostbridge -s "2,virtio-blk,$dir/disk.img" \
        -s 31,lpc -l bootrom,/lab/pit.bin "$g" >"/tmp/$g.log" 2>&1 &
    pid=$!
    sleep 2
    bhyvectl --vm="$g" --check-snapshot
    before=$(ssh peer grep -c 'Accepted' /tmp/sshd.log)
    echo "PAIR TRANSFER $mode"
    begin=$(sent)
    /usr/bin/time -p vm migrate "-$mode" "$g" peer
    end=$(sent)
    test "$end" -gt "$begin"
    echo "PAIR BYTES $mode $((end-begin))"
    # Subtract the authentication for the measurement command itself.
    after=$(ssh peer grep -c 'Accepted' /tmp/sshd.log)
    echo "PAIR AUTH $mode $((after-before-1))"
    if [ "$mode" = lMC ] || [ "$mode" = lM ]; then test "$((after-before-1))" -eq 1; fi
    test -f "$dir/.vm-migration/confirmed"
    test ! -e "/dev/vmm/$g"
    rc=0; wait "$pid" || rc=$?
    test "$rc" = 5
    last=$(od -An -tu4 -j32768 -N4 "$dir/.vm-migration/ram" | tr -d ' ')
    original=$(sha256 -q "$dir/disk.img")
    received=$(ssh peer sha256 -q "$dir/disk.img")
    test -n "$original" && test "$original" = "$received" || exit 1
    ssh peer bhyvectl --vm="$g" --precopy="/tmp/$g.ram"
    new=$(ssh peer od -An -tu4 -j32768 -N4 "/tmp/$g.ram" | tr -d ' ')
    echo "PAIR PIT $mode $last $new"
    test "$last" -gt 0
    test "$new" -gt "$last"
    ssh peer bhyvectl --vm="$g" --suspend-delta="/tmp/$g.ram"
    test -z "$(find /tmp -maxdepth 1 -name 'vm-migrate.*')"
done
echo 'PAIR PASS'
