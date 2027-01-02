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
. ./lib/vm-native
. ./lib/vm-slirp
. ./lib/vm-device
. ./lib/vm-zfs
. ./lib/vm-profile
. ./lib/vm-jail
. ./lib/vm-backup
. ./lib/vm-migration
. ./lib/vm-core
. ./lib/vm-os
. ./lib/vm-perf
. ./lib/vm-metrics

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
cc -Wall -Wextra -Werror -o "${LIB}/vm-waitchange" src/vm-waitchange.c
if "${LIB}/vm-waitchange" 5 -q </dev/null; then exit 1; else test "$?" -eq 2; fi

# Use the real native sysrc/truncate tools and verify a failed create
# cannot leave an incomplete guest behind on either storage backend.
(
    vm_dir="${fixture}/plain"
    VM_TEST_ROOT="" VM_ZFS="" VM_ZFS_DATASET="" VM_DATASTORE_LIST=default
    VM_EXAMPLES="$(pwd)/sample-templates"
    mkdir -p "${vm_dir}/.templates"
    vm_template=linux-workstation
    boot_loader=uefi
    case "${VM_HOST_ARCH}" in arm64|aarch64) vm_template=linux-arm64-large; boot_loader=uboot ;; esac
    plain_cpus=8
    if limit=$(util::vcpu_limit) && [ "${limit}" -lt "${plain_cpus}" ]; then plain_cpus="${limit}"; fi
    must core::create -t "${vm_template}" -c "${plain_cpus}" -m 1G -s 4M plainvm
    test "$(sysrc -inqf "${vm_dir}/plainvm/plainvm.conf" cpu)" = "${plain_cpus}"
    test "$(sysrc -inqf "${vm_dir}/plainvm/plainvm.conf" cpu_cores)" = auto
    test "$(stat -f %z "${vm_dir}/plainvm/disk0.img")" = 4194304
    if [ "${VM_HOST_ARCH}" = amd64 ]; then
        mkdir "${fixture}/share"
        echo intact > "${fixture}/share/file"
        must core::create -t linux -s 4M -E nvme -R "work=${fixture}/share" devices
        conf="${vm_dir}/devices/devices.conf"
        test "$(sysrc -inqf "${conf}" disk0_type)" = nvme
        test "$(sysrc -inqf "${conf}" disk1_type)" = virtio-9p
        test "$(sysrc -inqf "${conf}" disk1_opts)" = ro
        test "$(cat "${fixture}/share/file")" = intact
    fi
    cat > "${vm_dir}/.templates/broken.conf" <<EOF
loader=${boot_loader}
cpu=1
memory=128M
disk0_type=virtio-blk
disk0_name=disk0.img
disk0_size=4M
disk1_type=virtio-blk
disk1_name=disk1.img
disk1_size=invalid
EOF
    if core::create -t broken brokenvm >/dev/null 2>&1; then exit 1; fi
    test ! -e "${vm_dir}/brokenvm"
)
mkdir -p "${vm_dir}/.templates"
cp "${fixture}/plain/.templates/broken.conf" "${vm_dir}/.templates/broken.conf"
if core::create -t broken brokenzfs >/dev/null 2>&1; then exit 1; fi
test ! -e "${vm_dir}/brokenzfs"
if zfs list -H "${pool}/guests/brokenzfs" >/dev/null 2>&1; then exit 1; fi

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

# Check local snapshot properties and the read-only .zfs view on FreeBSD.
# A new volume should not affect restoration of an older, complete set.
zfs create "${pool}/guests/recovery"
zfs create -s -V 4M "${pool}/guests/recovery/disk1"
cat > "${vm_dir}/recovery/recovery.conf" << EOF
loader=uefi
disk0_name=disk0.img
disk1_dev=sparse-zvol
disk1_name=disk1
EOF
printf 'before\n' > "${vm_dir}/recovery/disk0.img"
must cmd::parse snapshot create recovery@before
printf 'after\n' > "${vm_dir}/recovery/disk0.img"
zfs create -s -V 4M "${pool}/guests/recovery/later"
must cmd::parse snapshot verify recovery@before
must cmd::parse snapshot restore recovery@before restored
test "$(cat "${vm_dir}/recovery/disk0.img")" = after
test "$(cat "${vm_dir}/restored/disk0.img")" = before
test -f "${vm_dir}/restored/restored.conf"
test "$(zfs get -H -o value origin "${pool}/guests/restored/disk1")" = "${pool}/guests/recovery/disk1@before"
test "$(zfs get -H -o value userrefs "${pool}/guests/recovery@before")" = 0
if zfs list -H "${pool}/guests/restored/later" >/dev/null 2>&1; then exit 1; fi
must cmd::parse snapshot create recovery@incomplete
zfs destroy "${pool}/guests/recovery/later@incomplete"
if cmd::parse snapshot restore recovery@incomplete partial >/dev/null 2>&1; then exit 1; fi
test ! -e "${vm_dir}/partial"
test "$(zfs get -H -o value userrefs "${pool}/guests/recovery@incomplete")" = 0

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

# Exercise the same unmounted receive and packed RAM file updates that
# stateful migration uses. No active VMM or network peer is required.
(
    source_ds="${pool}/guests/precopy"
    target_ds="${pool}/replicas/precopy"
    ram="${vm_dir}/precopy/.vm-migration/ram"
    must zfs create "${source_ds}"
    mkdir -m 700 "${ram%/*}"
    truncate -s 1M "${ram}"
    must zfs snapshot "${source_ds}@seed"
    must backup::transfer "${source_ds}@seed" "" localhost "${target_ds}" "" "" -p filesystem live
    test "$(zfs get -H -o value mounted "${target_ds}")" = no
    test "$(zfs get -H -o value canmount "${target_ds}")" = noauto
    printf 'changed' | dd of="${ram}" bs=1 seek=8192 conv=notrunc 2>/dev/null
    must zfs snapshot "${source_ds}@final"
    must backup::transfer "${source_ds}@final" "${source_ds}@seed" localhost "${target_ds}" "" "" -p filesystem live
    test "$(zfs get -H -o value mounted "${target_ds}")" = no
    test "$(zfs get -H -p -o value written@final "${target_ds}")" = 0
    test "$(zfs get -H -p -o value guid "${target_ds}@final")" = "$(zfs get -H -p -o value guid "${source_ds}@final")"
    must migration::resume_properties "${target_ds}" final "${fixture}/store/replicas/precopy"
    must zfs mount "${target_ds}"
    if migration::resume_properties "${target_ds}" final "${fixture}/store/replicas/precopy"; then exit 1; fi
    cmp "${ram}" "${fixture}/store/replicas/precopy/.vm-migration/ram"
)

# Model the one compound SSH command explicitly, without evaluating
# command text. Restrict both the receive and query to this fixture.
migration_zfs_ssh(){
    local target="$1"
    shift
    if [ "${9:-}" != '&&' ]; then
        "$@"
        return $?
    fi
    [ "$#" -eq 17 ] && [ "${17%@*}" = "${target}" ] && zfs::valid_snapshot "${17##*@}" &&
        [ "$*" = "zfs receive -u -x mountpoint -o canmount=noauto ${target} && zfs get -H -p -o name,value guid ${17}" ] || return 1
    zfs receive -u -x mountpoint -o canmount=noauto "${target}" &&
        zfs get -H -p -o name,value guid "${17}"
}

# Run both halves of the command on separate real ZFS trees. Stand in
# for the SSH transport and bhyve process, including its one-shot claim.
if [ "${VM_HOST_ARCH}" = amd64 ] && [ -x /usr/sbin/bhyve ]; then
(
    must zfs create "${pool}/guests/mobile"
    mkdir -p "${fixture}/vmm" "${fixture}/peer/vmm"
    touch "${fixture}/vmm/mobile"
    printf '%s\n' loader=uefi disk0_type=virtio-blk disk0_name=disk.img > "${vm_dir}/mobile/mobile.conf"
    printf 'initial\n' > "${vm_dir}/mobile/disk.img"
    vm::local_worker_active(){ device::guest_has_vm "$1"; }
    vm::worker_active(){ vm::local_worker_active "$1"; }
    vm::bhyve_pid(){ vm::local_worker_active "$1" && echo 555; }
    util::process_start(){ echo fake-start; }
    util::check_bhyve_suspend(){ return 0; }
    bhyvectl(){
        local file="${2#*=}"
        case "$2" in
            '') echo '--suspend-delta=<file>' ;;
            --check-snapshot|--get-vm-pid) device::guest_has_vm mobile ;;
            --precopy=*) printf seed > "${file}" ;;
            --suspend-delta=*)
                printf delta >> "${file}"
                printf kernel > "${file}.kern"
                printf meta > "${file}.meta"
                printf changed > "${vm_dir}/mobile/disk.img"
                rm "${fixture}/vmm/mobile" "${vm_dir}/mobile/suspending.lock" ;;
            *) return 1 ;;
        esac
    }
    core::__start(){
        local dir="${vm_dir}/mobile/.vm-migration"
        [ ! -e "${fixture}/vmm/mobile" ] && [ "$(cat "${dir}/ram")" = seeddelta ] &&
            migration::claim "${dir}" && ! migration::claim "${dir}" &&
            touch "${VM_TEST_ROOT}/vmm/mobile"
    }
    ssh() (
        [ "$1" != -n ] || { shift; exec </dev/null; }
        [ "$1" = -- ] && [ "$2" = localhost ] || exit 1
        shift 2
        VM_TEST_ROOT="${fixture}/peer"
        VM_ZFS_DATASET="${pool}/replicas"
        vm_dir="${fixture}/store/replicas"
        case "$1" in
            zfs) migration_zfs_ssh "${pool}/replicas/mobile" "$@" ;;
            vm) shift; cmd::parse "$@" ;;
            *) exit 1 ;;
        esac
    )
    must cmd::parse migrate -lp mobile localhost
    test ! -d "${vm_dir}/mobile/.vm-migration"
    must cmd::parse migrate -l mobile localhost
    test -f "${vm_dir}/mobile/.vm-migration/complete"
    test ! -e "${fixture}/store/replicas/mobile/.vm-migration"
    test "$(cat "${fixture}/store/replicas/mobile/disk.img")" = changed
    test -e "${fixture}/peer/vmm/mobile"
    echo "migration-zfs: ok"
)
fi

# Only in an explicitly provisioned disposable nested-virtualization lab.
if [ -n "${VM_MIGRATION_TEST_ROM:-}" ]; then
    ( . ./tests/freebsd-migration-counter.inc )
fi

must cmd::parse snapshot testguest@auto-20200101
must cmd::parse snapshot testguest@auto-20200102
must cmd::parse snapshot retain -f testguest 1
if zfs list "${pool}/guests/testguest@auto-20200101" >/dev/null 2>&1; then exit 1; fi
zfs get -H -o value creation "${pool}/guests/testguest@base" >/dev/null
zfs get -H -o value creation "${pool}/guests/testguest@auto-20200102" >/dev/null

# Exercise linked deployment with real ZFS snapshots and qemu-img. The
# disposable source image represents a downloaded, verified cloud image.
if command -v qemu-img >/dev/null 2>&1; then
    (
        VM_TEST_ROOT=""
        boot_loader=uefi
        case "${VM_HOST_ARCH}" in arm64|aarch64) boot_loader=uboot ;; esac
        mkdir -p "${vm_dir}/.templates"
        cat > "${vm_dir}/.templates/cloudtest.conf" << EOF
loader=${boot_loader}
cpu=1
memory=128M
disk0_type=virtio-blk
disk0_name=disk0.img
disk0_size=16M
network0_type=virtio-net
network0_switch=public
EOF
        printf 'source-image\n' > "${fixture}/cloud.raw"
        truncate -s 4M "${fixture}/cloud.raw"
        printf 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIEtest test\n' > "${fixture}/key.pub"
        OS_TEMPLATE=cloudtest
        OS_CPU=1
        OS_MEMORY=128M
        OS_DISK=16M
        OS_SUM_KIND=sha256
        OS_SHA=$(sha256 -q "${fixture}/cloud.raw")
        OS_DEPLOY_LINK=1
        VM_STORAGE_PRESET=latency
        must os::deploy_image cloudone "${fixture}/cloud.raw" "${fixture}/key.pub"
        must os::deploy_image cloudtwo "${fixture}/cloud.raw" "${fixture}/key.pub"
        origin=$(zfs get -H -o value origin "${pool}/guests/cloudone")
        test "${origin}" = "$(zfs get -H -o value origin "${pool}/guests/cloudtwo")"
        test "${origin}" != '-'
        test "$(zfs get -H -p -o value recordsize "${pool}/guests/cloudone")" = 16384
        test "$(sed -n 's/^instance-id: //p' "${vm_dir}/cloudone/.cloud-init/meta-data")" != "$(sed -n 's/^instance-id: //p' "${vm_dir}/cloudtwo/.cloud-init/meta-data")"
        printf 'changed\n' | dd of="${vm_dir}/cloudone/disk0.img" conv=notrunc status=none
        test "$(head -c 12 "${vm_dir}/cloudtwo/disk0.img")" = source-image
        if slirp::supported; then
            OS_DEPLOY_BACKEND=slirp
            OS_DEPLOY_HOSTFWD='tcp:127.0.0.1:2222-:22;tcp:127.0.0.1:33890-:3389'
            OS_CPU=1
            must os::deploy_image cloudnat "${fixture}/cloud.raw" "${fixture}/key.pub"
            test "$(sysrc -inqf "${vm_dir}/cloudnat/cloudnat.conf" network0_backend)" = slirp
            test "$(sysrc -inqf "${vm_dir}/cloudnat/cloudnat.conf" network0_slirp_hostfwd)" = "${OS_DEPLOY_HOSTFWD}"
            grep -q 'dhcp4: true' "${vm_dir}/cloudnat/.cloud-init/network-config"
            grep -q 'dhcp6: false' "${vm_dir}/cloudnat/.cloud-init/network-config"
            must zfs::clone cloudnat natclone
            test -z "$(sysrc -inqf "${vm_dir}/natclone/natclone.conf" network0_slirp_hostfwd 2>/dev/null)"
            test "$(sysrc -inqf "${vm_dir}/cloudnat/cloudnat.conf" network0_mac)" != "$(sysrc -inqf "${vm_dir}/natclone/natclone.conf" network0_mac)"
        fi
        perf::bases -T | grep -q "${origin}"
        VM_TEST_ROOT="${fixture}"
        must zfs::snapshot cloudone@first
        must cmd::parse backup send cloudone@first localhost "${pool}/replicas/cloudone"
        test "$(zfs get -H -o value origin "${pool}/replicas/cloudone")" = '-'
        must zfs::snapshot cloudone@second
        must cmd::parse backup send -i first cloudone@second localhost "${pool}/replicas/cloudone"
        test "$(zfs get -H -p -o value guid "${pool}/replicas/cloudone@second")" = "$(zfs get -H -p -o value guid "${pool}/guests/cloudone@second")"
    )
fi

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
