#!/bin/sh
# SPDX-License-Identifier: BSD-2-Clause
# Build an ephemeral ISO with lab-only keys. Never expose either NIC.
set -eu
cd "$(dirname "$0")"
[ "$(uname -s)" = Linux ] && [ -r /dev/kvm ] && [ -w /dev/kvm ] ||
    { echo 'Requires Linux with Intel KVM and nested VMX' >&2; exit 1; }
: "${BASE:?set BASE to a clean FreeBSD amd64 staging root}"
: "${BUILD:?set BUILD to the matching snapshot-enabled binaries}"
: "${SRC:?set SRC to the Adamantium source checkout}"
[ -f "$BASE/boot/cdboot" ] && [ ! -e "$BASE/lab" ] || exit 1
work=$(mktemp -d /tmp/vm-transfer.XXXXXXXX)
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM
d="$work/cd"
mkdir "$d"
cp -a "$BASE/." "$d/"
mkdir "$d/lab"
cp -R ../../lib "$d/lab/"
install -m 555 "$BUILD/bhyve" "$BUILD/bhyvectl" "$d/usr/sbin/"
install -m 555 "$BUILD/libvmmapi.so.7" "$d/usr/lib/"
install -m 555 "$BUILD/vmm.ko" "$d/boot/kernel/vmm.ko"
install -m 555 "$BUILD/vm-lockfd" "$d/lab/"
install -m 555 vm "$d/usr/bin/vm"
install -m 555 rc "$d/etc/rc"
install -m 555 compare.sh "$d/lab/runpair"
cc -c "$SRC/tools/regression/vmm/snapshot-precopy/pit.S" -o "$work/pit.o"
objcopy -O binary -j .text "$work/pit.o" "$d/lab/pit.bin"
[ "$(wc -c < "$d/lab/pit.bin")" -eq 65536 ]
cat > "$d/boot/loader.conf" <<'EOF'
console="comconsole"
comconsole_speed="115200"
autoboot_delay="0"
beastie_disable="YES"
vfs.root.mountfrom="cd9660:/dev/cd0"
vfs.mountroot.timeout="10"
zfs_load="YES"
vmm_load="YES"
EOF
ssh-keygen -q -t ed25519 -N '' -f "$d/lab/client"
ssh-keygen -q -t ed25519 -N '' -f "$d/lab/server"
echo "192.0.2.1 $(cat "$d/lab/server.pub")" > "$d/lab/known_hosts"
cat > "$d/lab/server.conf" <<'EOF'
ListenAddress 192.0.2.1
HostKey /lab/server
AuthorizedKeysFile /lab/client.pub
PermitRootLogin prohibit-password
PasswordAuthentication no
KbdInteractiveAuthentication no
AuthenticationMethods publickey
UsePAM no
UseDNS no
PermitTTY no
DisableForwarding yes
PidFile /tmp/sshd.pid
EOF
cat > "$d/lab/client.conf" <<'EOF'
Host peer
 HostName 192.0.2.1
 User root
 BatchMode yes
 IdentitiesOnly yes
 IdentityFile /lab/client
 StrictHostKeyChecking yes
 UserKnownHostsFile /lab/known_hosts
 ConnectTimeout 3
EOF
xorriso -as mkisofs -R -uid 0 -gid 0 -V ADAMPAIR -b boot/cdboot \
    -no-emul-boot -o "$work/pair.iso" "$d" >"$work/iso.log" 2>&1 ||
    { tail -10 "$work/iso.log"; exit 1; }
if ! python3 boot.py "$work" "${RTT_MS:-40}"; then
    tail -35 "$work/src.log" "$work/dst.log"
    exit 1
fi
grep -E '^PAIR|^real [0-9]|RAM bytes|compressed|falling back|reusing' "$work/src.log"
