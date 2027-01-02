#!/bin/bash
# Exercise the template, creation and PCI paths without booting a guest.
set -eo pipefail
cd "$(dirname "$0")/.."
fixture=$(mktemp -d)
trap 'rm -rf "$fixture"' EXIT
fail(){ echo "guest-devices: $*" >&2; exit 1; }
reject(){ if ( "$@" ) >"${fixture}/error" 2>&1; then fail "accepted: $*"; fi; }
setvar(){ printf -v "$1" '%s' "$2"; }
for module in util config core run native profile slirp perf metrics guest os; do
    . "./lib/vm-${module}"
done
VM_HOST_ARCH=amd64
VM_EXAMPLES="$(pwd)/sample-templates"
vm_dir="${fixture}/guests"
VM_DS_PATH="${vm_dir}"
share="${fixture}/share"
mkdir -p "${vm_dir}/.templates" "${share}"
echo unchanged > "${share}/data"

# Stand in for FreeBSD services. Keep the real parser, sparse file creation,
# cloud-init generation and atomic guest config updates.
datastore::get_guest(){ return 1; }
datastore::get(){ [ "$1" = default ]; }
uuidgen(){ echo test-uuid; }
vm::generate_static_mac(){ return 0; }
sysctl(){ case "$*" in *hw.vmm.maxcpu*) echo 64 ;; *) return 1 ;; esac; }
slirp::supported(){ return 0; }
config::set(){ config::apply_settings "${vm_dir}/$1/$1.conf" "$2=\"$3\""; }
sysrc(){
    [ "$1" = -inxqf ] || return 1
    sed "/^$3=/d" "$2" > "$2.tmp" && mv "$2.tmp" "$2"
}
bhyve(){
    case "$*" in
        '-s help') printf 'virtio-blk\nvirtio-9p\nnvme\n' ;;
        '-o help') printf 'pci.B.S.F.num_queues\npci.B.S.F.io_threads\n' ;;
        *) return 1 ;;
    esac
}

native::feature nvme
native::feature virtio-9p
core::create -t debian -s 2M -E nvme -R "work=${share}" -C -b slirp dev || fail create
config::load "${vm_dir}/dev/dev.conf"
for setting in disk0_type=nvme disk0_queues= disk0_io_threads= disk1_type=virtio-9p \
    disk1_dev=9p "disk1_name=work=${share}" disk1_opts=ro disk2_name=seed.iso network0_backend=slirp; do
    grep -Fxq "${setting}" <<< "${VM_CONFIG}" || fail "missing ${setting}"
done
[ "$(wc -c < "${vm_dir}/dev/disk0.img")" -eq 2097152 ]
[ "$(cat "${share}/data")" = unchanged ]
vm::validate_disks dev
(
    VM_CONFIG="disk0_type=nvme
disk0_dev=custom
disk0_name=${share}"
    reject vm::validate_disks dev
)
_name=dev _bus=0 _slot=4 _func=0 _maxslots=31 _firmware=yes _devices=""
vm::bhyve_device_disks || fail "PCI generation"
case "${_devices}" in
    *" -s 0:4:0,nvme,${vm_dir}/dev/disk0.img -s 0:5:0,virtio-9p,work=${share},ro -s 0:6:0,ahci-cd,${vm_dir}/dev/seed.iso") ;;
    *) fail "unexpected devices: ${_devices}" ;;
esac
(
    NATIVE_PCI=virtio-blk NATIVE_PCI_AVAILABLE="" NATIVE_PCI_MISSING=""
    reject vm::validate_disks dev
    grep -q "lacks nvme" "${fixture}/error"
)
mv "${share}" "${share}.offline"
reject vm::validate_disks dev
reject vm::bhyve_device_disks
mv "${share}.offline" "${share}"

# A hand-written share in a template consumes no datastore space. Preserve
# bhyve's default for existing writable shares and append new shares read-only.
cat > "${vm_dir}/.templates/shared.conf" <<EOF
loader=uefi
cpu=1
memory=1G
disk0_type=virtio-blk
disk0_name=disk0.img
disk0_size=1M
disk1_type=virtio-9p
disk1_dev=9p
disk1_name=existing=${share}
EOF
[ "$(perf::template_bytes "${vm_dir}/.templates/shared.conf")" -eq 1048576 ]
core::create -t shared -R "extra=${share}" custom || fail "template share"
config::load "${vm_dir}/custom/custom.conf"
vm::validate_disks custom
grep -Fxq "disk2_name=extra=${share}" <<< "${VM_CONFIG}"
grep -Fxq "disk2_opts=ro" <<< "${VM_CONFIG}"
util::log_and_write(){ echo "$4" >> "${fixture}/device.map"; }
guest::__map_all_disks || fail "GRUB map generation"
[ ! -e "${fixture}/device.map" ]
reject core::create -t shared -R "existing=${share}" duplicate
[ ! -e "${vm_dir}/duplicate" ]

ln -s / "${fixture}/root-link"
for bad in "${share}" "x=relative" "x=/" "x=${fixture}/root-link" "x=${share}/missing" "x=${share}/data" "x=${share},rw" \
    "x=${share} x" "x=${share}#ext" "x=${share}*" "x=${share}=extra" "=bad" "$(printf '%0257d' 0)=${share}"; do
    reject core::create -t linux -R "${bad}" invalid
    [ ! -e "${vm_dir}/invalid" ]
done
reject core::create -t linux -E virtio-9p invalid
reject core::create -t linux -R "a=${share}" -R "b=${share}" invalid
for wrong in 's/disk1_dev=9p/disk1_dev=file/' 's/virtio-9p/virtio-blk/' 's/disk1_/disk2_/'; do
    sed "${wrong}" "${vm_dir}/.templates/shared.conf" > "${vm_dir}/.templates/bad.conf"
    reject core::create -t bad invalid
done
echo 'disk1_opts=readonly' >> "${vm_dir}/.templates/shared.conf"
reject core::create -t shared invalid
cp sample-templates/linux.conf "${vm_dir}/.templates/tuned.conf"
echo 'disk0_queues=4' >> "${vm_dir}/.templates/tuned.conf"
reject core::create -t tuned -E nvme invalid
echo 'disk2_name=data.img' >> "${vm_dir}/.templates/tuned.conf"
reject core::create -t tuned -R "extra=${share}" invalid
[ ! -e "${vm_dir}/invalid" ]

# Check the catalog's real argument forwarding and that it leaves local
# templates intact, including the Windows firmware and TPM requirements.
OS_TEMPLATE=windows11 OS_DISK=2M OS_CPU=4 OS_MEMORY=8G OS_DEPLOY_EMULATION=nvme
OS_DEPLOY_SHARE="work=${share}"
os::create_guest win || fail "catalog creation"
cmp "${vm_dir}/.templates/windows11.conf" sample-templates/windows11.conf
config::load "${vm_dir}/win/win.conf"
for setting in disk0_type=nvme disk1_opts=ro uefi_vars=yes tpm=swtpm; do
    grep -Fxq "${setting}" <<< "${VM_CONFIG}"
done
core::create -t freebsd-cloud -s 2M -E nvme bsd || fail "FreeBSD creation"
grep -Fxq 'disk0_type="nvme"' "${vm_dir}/bsd/bsd.conf"
VM_HOST_ARCH=arm64
reject core::create -t linux-arm64 -E nvme arm
echo "guest-devices: ok"
