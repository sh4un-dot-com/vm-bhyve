#!/bin/bash
# Exercise the real worker entry point under simulated bhyve and PCI commands.
set -eo pipefail
cd "$(dirname "$0")/.."
repo=$(pwd)
ROOT=$(mktemp -d)
worker_pid=
cleanup() {
    if [ -n "$worker_pid" ]; then
        touch "${ROOT}/allow_boot" "${ROOT}/stop"
        wait "$worker_pid" 2>/dev/null || true
    fi
    rm -rf "$ROOT"
}
trap cleanup EXIT

mkdir -p "${ROOT}/vm/alpha" "${ROOT}/vm/beta" "${ROOT}/vmm"
printf '%s\n' 'ppt0@pci0:1:0:0: class=0x030000' > "${ROOT}/pciconf-l"
for guest in alpha beta; do
    cat > "${ROOT}/vm/${guest}/${guest}.conf" <<'EOF'
loader=uefi
cpu=2
memory=2G
disk0_name=disk0.img
passthru0=1/0/0
EOF
done

cat > "${ROOT}/worker" <<'EOF'
#!/bin/bash
repo="$1"
VM_TEST_ROOT="$2"
vm_dir="${VM_TEST_ROOT}/vm"
VM_DATASTORE_LIST=default
VM_HOST_ARCH=amd64
mode="$3"
shift 3
setvar() { eval "$1=\"\$2\""; }
. "${repo}/lib/vm-util"
. "${repo}/lib/vm-config"
. "${repo}/lib/vm-datastore"
. "${repo}/lib/vm-cmd"
. "${repo}/lib/vm-device"
. "${repo}/lib/vm-run"
. "${repo}/lib/vm-native"
sysctl(){ case "$*" in *hw.vmm.maxcpu*) echo 64 ;; *) return 1 ;; esac; }
uuidgen() { echo mock-uuid; }
config::set() { return 0; }
util::check_bhyve_iommu() { return 0; }
util::check_bhyve_suspend() { return 1; }
util::log_rotate() { return 0; }
vm::uefi() { [ "${mode}" = early-failure ] && exit 15; _firmware=yes; }
vm::bhyve_device_comports() { return 0; }
vm::bhyve_device_basic() { return 0; }
vm::bhyve_device_disks() { return 0; }
vm::bhyve_device_networking() { _taplist=mocktap; touch "${VM_TEST_ROOT}/tap-${_name}"; }
vm::bhyve_device_rand() { return 0; }
vm::bhyve_device_fbuf() { return 0; }
vm::bhyve_device_mouse() { return 0; }
vm::bhyve_device_sound() { return 0; }
vm::bhyve_device_console() { return 0; }
vm::prestart() { return 0; }
rctl::set() { return 0; }
ifconfig() { rm -f "${VM_TEST_ROOT}/tap-${_name}"; }
vm::loader_pids() { return 1; }
vm::bhyve_pid() {
    [ -e "${VM_TEST_ROOT}/process-$1" ] && echo "$$"
}
vm::tpm_prepare() {
    touch "${VM_TEST_ROOT}/reserved-${_name}"
    for ((i=0; i<200; i++)); do
        [ -e "${VM_TEST_ROOT}/allow_boot" ] && return 0
        sleep 0.05
    done
    return 1
}
bhyve() {
    touch "${VM_TEST_ROOT}/vmm/${_name}" "${VM_TEST_ROOT}/process-${_name}"
    for ((i=0; i<200; i++)); do
        [ -e "${VM_TEST_ROOT}/stop" ] && break
        sleep 0.05
    done
    rm -f "${VM_TEST_ROOT}/process-${_name}"
    [ "${mode}" = monitor-race ] || rm -f "${VM_TEST_ROOT}/vmm/${_name}"
    return 1
}
bhyvectl() {
    if [ "${mode}" = monitor-race ]; then
        touch "${VM_TEST_ROOT}/destroy-raced"
        rm -f "${VM_TEST_ROOT}/vmm/${_name}"
        return 1
    fi
    return 1
}
vm::run "$@"
EOF

fail() { echo "FAIL: $*" >&2; exit 1; }
wait_file() {
    local i
    for ((i=0; i<100; i++)); do
        [ -e "$1" ] && return 0
        sleep 0.05
    done
    fail "timed out waiting for $1"
}

# Early firmware failure must release the guest lock even when no device
# has been constructed yet.
if bash "${ROOT}/worker" "$repo" "$ROOT" early-failure alpha >"${ROOT}/early.log" 2>&1; then
    fail "early failure returned success"
fi
[ ! -e "${ROOT}/vm/alpha/run.lock" ] || fail "early failure leaked guest lock"
[ ! -e "${ROOT}/vm/alpha/run.state" ] || fail "early failure leaked run state"
[ ! -e "${ROOT}/profile-run/vm-bhyve/alpha" ] || fail "early failure leaked host registry"

# A worker owns its guest and PCI device before creating a VMM.
bash "${ROOT}/worker" "$repo" "$ROOT" normal alpha >"${ROOT}/alpha.log" 2>&1 &
worker_pid=$!
wait_file "${ROOT}/reserved-alpha"
wait_file "${ROOT}/profile-run/vm-bhyve/alpha"
[ ! -e "${ROOT}/vmm/alpha" ] || fail "fixture started too soon"
if bash "${ROOT}/worker" "$repo" "$ROOT" normal alpha >"${ROOT}/same.log" 2>&1; then
    fail "a second instance acquired the same guest"
fi
if bash "${ROOT}/worker" "$repo" "$ROOT" normal beta >"${ROOT}/beta.log" 2>&1; then
    fail "another guest acquired a device reserved during startup"
fi
[ "$(head -n 1 "${ROOT}/run/owners/1-0-0")" = alpha ] || fail "owner changed"
[ -f "${ROOT}/tap-alpha" ] || fail "rejected start removed active worker resources"
[ ! -e "${ROOT}/vm/beta/run.lock" ] || fail "rejected start leaked its lock"
[ ! -e "${ROOT}/tap-beta" ] || fail "rejected start leaked its tap"
touch "${ROOT}/allow_boot"
wait_file "${ROOT}/vmm/alpha"
touch "${ROOT}/stop"
wait "$worker_pid" || true
worker_pid=
[ ! -e "${ROOT}/vm/alpha/run.lock" ] || fail "normal exit leaked guest lock"
[ ! -e "${ROOT}/run/owners/1-0-0" ] || fail "normal exit leaked owner"
[ ! -e "${ROOT}/tap-alpha" ] || fail "normal exit leaked tap"
[ ! -e "${ROOT}/profile-run/vm-bhyve/alpha" ] || fail "normal exit leaked host registry"
# Monitor mode may retire the VMM between the existence check and destroy.
bash "${ROOT}/worker" "$repo" "$ROOT" monitor-race alpha >"${ROOT}/monitor-race.log" 2>&1 || true
[ -f "${ROOT}/destroy-raced" ] || fail "monitor retirement fixture did not exercise destroy"
[ ! -e "${ROOT}/vm/alpha/run.lock" ] || fail "monitor retirement leaked guest lock"
[ ! -e "${ROOT}/profile-run/vm-bhyve/alpha" ] || fail "monitor retirement leaked host registry"
[ ! -e "${ROOT}/run/owners/1-0-0" ] || fail "monitor retirement leaked PCI owner"
echo "lifecycle: ok"
