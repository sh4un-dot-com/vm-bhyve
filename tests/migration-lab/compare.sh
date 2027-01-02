#!/bin/sh
# SPDX-License-Identifier: BSD-2-Clause
set -e
[ "$(uname -s)" = FreeBSD ] && [ "$(hostname)" = sender ] &&
    [ -f /lab/client.conf ] && [ "$(sysctl -n kern.vm_guest)" = kvm ] || exit 1
ssh(){ /usr/bin/ssh -F /lab/client.conf "$@"; }
obytes(){
    awk 'NR==1 {for (i=1;i<=NF;i++) if ($i=="Obytes") col=i}
        $3 ~ /^<Link/ && col {print $col;exit}'
}
sent(){ netstat -ibn -I vtnet0 | obytes; }
netstat -ibn -I vtnet0
for i in $(jot 12); do
    ssh peer true && break
    sleep 1
done
ssh peer hostname
modes="l lM lC lMC"
if [ -f /lab/track ]; then modes="$modes lDMC"; fi
if [ -x /lab/burst ]; then modes="lMC lDMC"; fi
if [ -f /lab/disk-pattern ]; then
    pattern=$(cat /lab/disk-pattern)
    echo "PAIR DISK $pattern"
    modes="lMC lMCZ"
    if [ -f /lab/track ] || [ -x /lab/burst ]; then modes="lMC lDMC lDMCZ"; fi
    # Reuse identical guest disk bytes across all modes in this run.
    case "$pattern" in
        repeat)
            dd if=/dev/urandom of=/tmp/chunk bs=1m count=4
            cat /tmp/chunk /tmp/chunk /tmp/chunk /tmp/chunk > /tmp/disk ;;
        unique) dd if=/dev/urandom of=/tmp/disk bs=1m count=16 ;;
        *) exit 1 ;;
    esac
    test "$(stat -f %z /tmp/disk)" = 16777216
else
    yes "lab test 0123456789 fixed workload" | head -c 16777216 > /tmp/disk
fi
for mode in $modes; do
    g=guest$mode
    dir=/tmp/vms/guests/$g
    zfs create pool/guests/$g
    printf '%s\n' loader=uefi cpu=1 memory=64M disk0_type=virtio-blk disk0_name=disk.img > "$dir/$g.conf"
    cp /tmp/disk "$dir/disk.img"
    bhyve -HP -c 1 -m 64M -s 0,hostbridge -s "2,virtio-blk,$dir/disk.img" \
        -s 31,lpc -l bootrom,/lab/rom.bin "$g" >"/tmp/$g.log" 2>&1 &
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
    if [ -x /lab/burst ]; then
        pause=$(obytes < /tmp/before-pause)
        rm /tmp/before-pause
        test "$pause" -gt "$begin"
        test "$end" -gt "$pause"
        echo "PAIR CUTOVER BYTES $mode $((end-pause))"
        /lab/burst final "$dir/.vm-migration/ram"
    fi
    # Subtract the authentication for the measurement command itself.
    after=$(ssh peer grep -c 'Accepted' /tmp/sshd.log)
    echo "PAIR AUTH $mode $((after-before-1))"
    case "$mode" in *M*) test "$((after-before-1))" -eq 1 ;; esac
    test -f "$dir/.vm-migration/confirmed"
    test ! -e "/dev/vmm/$g"
    rc=0; wait "$pid" || rc=$?
    test "$rc" = 5
    last=$(od -An -tu4 -j32768 -N4 "$dir/.vm-migration/ram" | tr -d ' ')
    if [ "$mode" = lDMC ] || [ "$mode" = lDMCZ ]; then
        id=$(sed -n 's/^attempt=//p' "$dir/.vm-migration/complete")
        case "$id" in ''|*[!0-9-]*) exit 1 ;; esac
        snap="$dir/.zfs/snapshot/$id"
        seed=$(ssh peer od -An -tu4 -j32768 -N4 "$snap-s1/.vm-migration/ram" | tr -d ' ')
        refresh=$(ssh peer od -An -tu4 -j32768 -N4 "$snap-s1b/.vm-migration/ram" | tr -d ' ')
        echo "PAIR REFRESH $mode $seed $refresh $last"
        test "$seed" -gt 0
        test "$refresh" -gt "$seed"
        test "$last" -gt "$refresh"
        if [ -x /lab/burst ]; then
            ssh peer /lab/burst live "$snap-s1b/.vm-migration/ram"
        fi
    fi
    original=$(sha256 -q "$dir/disk.img")
    received=$(ssh peer sha256 -q "$dir/disk.img")
    test -n "$original" && test "$original" = "$received" || exit 1
    ssh peer bhyvectl --vm="$g" --precopy="/tmp/$g.ram"
    new=$(ssh peer od -An -tu4 -j32768 -N4 "/tmp/$g.ram" | tr -d ' ')
    if [ -x /lab/burst ]; then
        ssh peer /lab/burst final "/tmp/$g.ram"
        echo "PAIR BURST $mode $last $new"
    else
        echo "PAIR PIT $mode $last $new"
    fi
    test "$last" -gt 0
    # An IRQ already past the XMM check can publish one last tick.
    test "$new" -gt "$((last + 1))"
    ssh peer bhyvectl --vm="$g" --suspend-delta="/tmp/$g.ram"
    test -z "$(find /tmp -maxdepth 1 -name 'vm-migrate.*')"
done
echo 'PAIR PASS'
