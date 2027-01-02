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
case "${APP_GAP_LIMIT_MS:-}" in
    '') ;;
    0*|*[!0-9]*|??????????*) echo 'APP_GAP_LIMIT_MS must be a positive integer up to 9 digits' >&2; exit 1 ;;
    *) [ -n "${APP:-}" ] || { echo 'APP_GAP_LIMIT_MS requires APP' >&2; exit 1; } ;;
esac
case "${APP_CPUS:-1}" in
    1) ;;
    2) [ -n "${APP:-}" ] || { echo 'APP_CPUS=2 requires APP' >&2; exit 1; } ;;
    *) echo 'APP_CPUS must be 1 or 2' >&2; exit 1 ;;
esac
case "${APP_EARLY:-0}" in
    0) ;;
    1) [ -n "${APP:-}" ] || { echo 'APP_EARLY requires APP' >&2; exit 1; } ;;
    *) echo 'APP_EARLY must be 0 or 1' >&2; exit 1 ;;
esac
case "${APP_RX:-0}" in
    0) ;;
    1) [ -n "${APP:-}" ] || { echo 'APP_RX requires APP' >&2; exit 1; } ;;
    *) echo 'APP_RX must be 0 or 1' >&2; exit 1 ;;
esac
case "${APP_WARM:-0}/${APP:-}" in
    0/*|1/l*) ;;
    *) echo 'APP_WARM=1 requires a migration APP workload' >&2; exit 1 ;;
esac
case "${APP_TIMING:-0}/${APP:-}" in
    0/*|1/l*) ;;
    *) echo 'APP_TIMING=1 requires an APP workload' >&2; exit 1 ;;
esac
case "${APP_BULK:-0}/${APP_TIMING:-0}" in
    0/*|1/1) ;;
    1/*) echo 'APP_BULK=1 requires APP_TIMING=1' >&2; exit 1 ;;
    *) echo 'APP_BULK must be 0 or 1' >&2; exit 1 ;;
esac
case "${APP_REUSE:-0}/${APP:-}" in
    0/*) ;;
    1/lDMC|1/lDMCZ) [ -x "$BUILD/reuse" ] || { echo 'Missing reuse' >&2; exit 1; } ;;
    *) echo 'APP_REUSE=1 requires APP=lDMC or APP=lDMCZ' >&2; exit 1 ;;
esac
case "${APP_RECORDSIZE:-}" in
    '') ;;
    4K|8K|16K|32K|64K|128K)
        [ -n "${APP:-}" ] || { echo 'APP_RECORDSIZE requires APP' >&2; exit 1; } ;;
    *) echo 'Choose a power of two from 4K through 128K for APP_RECORDSIZE' >&2; exit 1 ;;
esac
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
case "${APP:-}" in
    '') install -m 555 compare.sh "$d/lab/runpair" ;;
    local|l|lM|lMC|lDMC|lMCZ|lDMCZ)
        [ "${TRACK:-0}/${PROGRESS:-0}/${DISK:-text}" = 0/0/text ] ||
            { echo 'APP runs separately from the firmware workloads' >&2; exit 1; }
        install -m 555 application.sh "$d/lab/runpair"
        install -m 555 app-guest "$BUILD/migration" "$d/lab/"
        install -m 444 "$BUILD/linux-boot.raw" "$BUILD/BHYVE_UEFI.fd" "$d/lab/"
        echo "$APP" > "$d/lab/app-mode"
        echo "${APP_CPUS:-1}" > "$d/lab/app-cpus"
        if [ "${APP_EARLY:-0}" = 1 ]; then touch "$d/lab/app-early"; fi
        if [ "${APP_RX:-0}" = 1 ]; then touch "$d/lab/app-rx"; fi
        if [ "${APP_WARM:-0}" = 1 ]; then touch "$d/lab/app-warm"; fi
        if [ "${APP_TIMING:-0}" = 1 ]; then touch "$d/lab/app-timing"; fi
        if [ "${APP_BULK:-0}" = 1 ]; then touch "$d/lab/app-bulk"; fi
        if [ "${APP_REUSE:-0}" = 1 ]; then install -m 555 "$BUILD/reuse" "$d/lab/"; fi
        if [ -n "${APP_RECORDSIZE:-}" ]; then
            echo "$APP_RECORDSIZE" > "$d/lab/app-recordsize"
        fi
        ;;
    *) echo 'APP must be local, l, lM, lMC, lDMC, lMCZ or lDMCZ' >&2; exit 1 ;;
esac
case "${PROGRESS:-0}" in
    0) ;;
    1) install -m 555 "$BUILD/progress" "$d/lab/" ;;
    *) echo 'PROGRESS must be 0 or 1' >&2; exit 1 ;;
esac
case "${DISK:-text}" in
    text) ;;
    repeat|unique) echo "$DISK" > "$d/lab/disk-pattern" ;;
    *) echo 'DISK must be text, repeat or unique' >&2; exit 1 ;;
esac
rom=pit
case "${TRACK:-0}" in
    0) ;;
    1) touch "$d/lab/track" ;;
    burst)
        rom=burst
        install -m 555 "$BUILD/burst" "$d/lab/"
        ;;
    *) echo 'TRACK must be 0, 1 or burst' >&2; exit 1 ;;
esac
if [ ! -f "$d/lab/app-mode" ]; then
    cc -c "$SRC/tools/regression/vmm/snapshot-precopy/$rom.S" -o "$work/rom.o"
    objcopy -O binary -j .text "$work/rom.o" "$d/lab/rom.bin"
    [ "$(wc -c < "$d/lab/rom.bin")" -eq 65536 ]
fi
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
if ! python3 boot.py "$work" "${RTT_MS:-40}" "${RATE_MBIT:-0}"; then
    grep -E '^APP (STALL|FAILURE) ' "$work/src.log" || :
    tail -n 70 "$work/src.log" "$work/dst.log"
    for log in "$work"/*.qemu.log; do [ ! -s "$log" ] || tail -n 10 "$log"; done
    exit 1
fi
grep -E '^REUSE |^PAIR|^APP (PASS|VERIFY|TCP|STALL) |^real [0-9]|RAM bytes|compressed|matching|falling back|reusing' "$work/src.log"
