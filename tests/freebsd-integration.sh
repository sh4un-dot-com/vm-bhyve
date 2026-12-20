#!/bin/sh
# Exercise actual FreeBSD ZFS and jail facilities inside a disposable test
# pool and jail. Intended for the FreeBSD CI VM (root is required).
set -e
[ "$(uname -s)" = FreeBSD ] || { echo "freebsd-integration: skipped (requires FreeBSD)"; exit 0; }
[ "$(id -u)" -eq 0 ] || { echo "freebsd-integration: requires root" >&2; exit 1; }
cd "$(dirname "$0")/.."
. ./lib/vm-util
. ./lib/vm-config
. ./lib/vm-cmd
. ./lib/vm-datastore
. ./lib/vm-run
. ./lib/vm-device
. ./lib/vm-zfs
. ./lib/vm-profile
. ./lib/vm-jail
. ./lib/vm-backup

fixture=$(mktemp -d /tmp/vm-bhyve-native.XXXXXX)
pool="vmtest_$$_$(date +%s)"
jail_name="vmtest_$$_jail"
pool_created=no
jail_created=no
cleanup(){
    if [ "${jail_created}" = yes ]; then jail -r "${jail_name}" || true; fi
    if [ "${pool_created}" = yes ]; then
        if ! zpool destroy "${pool}"; then echo "test pool cleanup failed: ${pool}" >&2; return 1; fi
    fi
    rm -rf "${fixture}"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
must(){
    if ! "$@"; then printf 'FAIL: %s\n' "$*" >&2; exit 1; fi
}

if ! kldstat -qm zfs; then kldload zfs; fi
truncate -s 512M "${fixture}/vdev"
zpool create -o cachefile=none -m "${fixture}/store" "${pool}" "${fixture}/vdev"
pool_created=yes
zfs create "${pool}/guests"
zfs create "${pool}/replicas"
zfs create "${pool}/guests/testguest"
vm_dir="${fixture}/store/guests"
VM_ZFS=1
VM_ZFS_DATASET="${pool}/guests"
VM_DATASTORE_LIST=default
VM_TEST_ROOT="${fixture}"
VM_HOST_ARCH=$(uname -m)
LIB="${fixture}"
cc -Wall -Wextra -Werror -o "${LIB}/vm-lockfd" src/vm-lockfd.c
cat > "${vm_dir}/testguest/testguest.conf" << EOF
loader=uefi
cpu=2
memory=2G
disk0_name=disk0.img
network0_type=virtio-net
network0_mac=58:9c:fc:00:01:02
EOF
printf 'base\n' > "${vm_dir}/testguest/disk0.img"
must cmd::parse snapshot testguest@base
must zfs::snapshot_list -T testguest
must cmd::parse clone testguest@base testclone
test -f "${vm_dir}/testclone/testclone.conf"
test "$(cat "${vm_dir}/testclone/disk0.img")" = base
test "$(zfs get -H -o value origin "${pool}/guests/testclone")" = "${pool}/guests/testguest@base"
printf 'changed\n' > "${vm_dir}/testguest/disk0.img"
must cmd::parse rollback testguest@base
test "$(cat "${vm_dir}/testguest/disk0.img")" = base

# Use genuine zfs send/receive on a second dataset in the disposable pool.
# A local SSH stand-in removes the need for a listening SSH daemon in CI.
ssh(){
    while [ "$#" -gt 0 ] && [ "$1" != localhost ]; do shift; done
    [ "$#" -gt 0 ] || return 1
    shift
    "$@"
}
must cmd::parse backup send testguest@base localhost "${pool}/replicas/testguest"
printf 'incremental\n' > "${vm_dir}/testguest/disk0.img"
must cmd::parse snapshot testguest@next
must cmd::parse backup send -i base testguest@next localhost "${pool}/replicas/testguest"
test "$(zfs get -H -p -o value guid "${pool}/replicas/testguest@next")" = "$(zfs get -H -p -o value guid "${pool}/guests/testguest@next")"

must cmd::parse snapshot testguest@auto-20200101
must cmd::parse snapshot testguest@auto-20200102
must cmd::parse snapshot retain -f testguest 1
if zfs list "${pool}/guests/testguest@auto-20200101" >/dev/null 2>&1; then exit 1; fi
zfs get -H -o value creation "${pool}/guests/testguest@base" >/dev/null
zfs get -H -o value creation "${pool}/guests/testguest@auto-20200102" >/dev/null

# Native jail discovery and presence checks, with an empty persistent jail.
mkdir "${fixture}/jailroot"
jail -c name="${jail_name}" path="${fixture}/jailroot" persist ip4=disable ip6=disable
jail_created=yes
VM_TEST_ROOT=""
must jail::running "${jail_name}"
jail::list -T | awk -F '\t' -v name="${jail_name}" '$1==name && $3=="Running" {found=1} END {exit !found}'
jail -r "${jail_name}"
jail_created=no
echo "freebsd-integration: ok"
