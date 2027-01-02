#!/bin/bash
# Exercises PCI group, ownership, reset, and profile handoff logic
# without a FreeBSD host. Run from the repository root:
#   bash tests/device-profile.sh

set -eo pipefail

cd "$(dirname "$0")/.."

ROOT=$(mktemp -d)
trap 'rm -rf "$ROOT"' EXIT

setvar() { eval "$1=\"\$2\""; }
help::show() { echo "help: $*" >&2; return 1; }

# shellcheck disable=SC1091
. ./lib/vm-util
# shellcheck disable=SC1091
. ./lib/vm-config
. ./lib/vm-datastore
. ./lib/vm-run
. ./lib/vm-native
# shellcheck disable=SC1091
. ./lib/vm-device
# shellcheck disable=SC1091
. ./lib/vm-profile
. ./lib/vm-wizard

fail() {
    echo "FAIL: $*" >&2
    exit 1
}

eq() {
    local _got="$1" _want="$2" _msg="$3"
    [ "${_got}" = "${_want}" ] || fail "${_msg}: got '${_got}', want '${_want}'"
}

# Check one batched FreeBSD stat call including incomplete and failed reads.
(
    VM_TEST_ROOT=""
    a="$ROOT/private"
    b="$ROOT/with space"
    c="$ROOT/staging"
    mkdir "$a" "$b" "$c"
    ln -s "$a" "$ROOT/link"
    stat(){
        [ "$#" = 5 ] && [ "$1" = -f ] && [ "$2" = '%u %Lp' ] &&
            [ "$3" = "$a" ] && [ "$4" = "$b" ] && [ "$5" = "$c" ] || return 1
        printf '%s\n' "$rows"
        return "${stat_rc:-0}"
    }
    good=$'0 700\n0 0755\n0 750'
    rows=$good
    device::trusted_runtime_dirs "$a" "$b" "$c" || fail 'valid runtime permissions'
    for rows in $'1 700\n0 700\n0 700' $'0 700\n0 720\n0 700' $'0 700\n0 700\n0 702' \
        $'0 700\n0 700' "$good"$'\n0 700' $'0 700\n0 bad\n0 700'; do
        if device::trusted_runtime_dirs "$a" "$b" "$c"; then fail 'accepted invalid runtime permissions'; fi
    done
    rows=$good
    stat_rc=1
    if device::trusted_runtime_dirs "$a" "$b" "$c"; then fail 'accepted failed stat'; fi
    VM_TEST_ROOT="$ROOT"
    if device::trusted_runtime_dirs "$a" "$b" "$ROOT/link"; then fail 'accepted linked runtime directory'; fi
)

vm_dir="${ROOT}/vm"
VM_DS_PATH="${vm_dir}"
VM_DATASTORE_LIST=default
VM_TEST_ROOT="${ROOT}"
VM_HOST_ARCH=amd64
mkdir -p "${vm_dir}/.config/profiles" "${vm_dir}/cachyos" "${ROOT}/cfg" "${ROOT}/acs" "${ROOT}/vmm"
touch "${ROOT}/firmware.fd"
vm::firmware_path(){ printf '%s\n' "${ROOT}/firmware.fd"; }
sysctl(){
    case "$*" in
        *hw.vmm.maxcpu*) echo 64 ;;
        *hw.ncpu*) echo 16 ;;
        *hw.physmem*) echo 34359738368 ;;
        *dev.ppt.0.available*)
            if [ -f "${ROOT}/ppt-recovered" ]; then echo 1; else echo 0; fi ;;
        *) return 1 ;;
    esac
}

cat > "${ROOT}/pciconf-l" << 'EOF'
hostb0@pci0:0:0:0: class=0x060000 rev=0x00 hdr=0x00 vendor=0x8086 device=0x0100 subvendor=0x8086 subdevice=0x0100
pcib1@pci0:0:1:0: class=0x060400 rev=0x00 hdr=0x01 vendor=0x8086 device=0x1901 subvendor=0x8086 subdevice=0x1901
pcib2@pci0:0:1:1: class=0x060400 rev=0x00 hdr=0x01 vendor=0x8086 device=0x1902 subvendor=0x8086 subdevice=0x1902
pcib3@pci0:0:1:2: class=0x060400 rev=0x00 hdr=0x01 vendor=0x8086 device=0x1903 subvendor=0x8086 subdevice=0x1903
vgapci0@pci0:0:2:0: class=0x030000 rev=0x00 hdr=0x00 vendor=0x8086 device=0x4680 subvendor=0x8086 subdevice=0x4680
vgapci1@pci0:1:0:0: class=0x030000 rev=0xa1 hdr=0x00 vendor=0x10de device=0x2484 subvendor=0x10de subdevice=0x2484
none0@pci0:1:0:1: class=0x040300 rev=0xa1 hdr=0x00 vendor=0x10de device=0x228b subvendor=0x10de subdevice=0x228b
xhci1@pci0:2:0:0: class=0x0c0330 rev=0x00 hdr=0x00 vendor=0x1b21 device=0x2142 subvendor=0x1b21 subdevice=0x2142
nvme0@pci0:3:0:0: class=0x010802 rev=0x00 hdr=0x00 vendor=0x144d device=0xa80a subvendor=0x144d subdevice=0xa80a
xhci2@pci0:4:0:0: class=0x0c0330 rev=0x00 hdr=0x00 vendor=0x1b21 device=0x2142 subvendor=0x1b21 subdevice=0x2142
EOF

# Bridge windows: secondary/subordinate in bytes 1 and 2 of register 0x18.
printf '0x00010100\n' > "${ROOT}/cfg/0-1-0.18"
printf '0x00020200\n' > "${ROOT}/cfg/0-1-1.18"
printf '0x00030300\n' > "${ROOT}/cfg/0-1-2.18"
printf '0x10de2484\n' > "${ROOT}/cfg/1-0-0.00"
printf '0x10de228b\n' > "${ROOT}/cfg/1-0-1.00"
: > "${ROOT}/acs/0-1-1"

eq "$(device::key_of "pci0:1:0:0")" "1-0-0" "selector key"
eq "$(device::key_of "1/0/0")" "1-0-0" "bsf key"
eq "$(device::group_of 1/0/0)" "br:0/1/0" "gpu group"
eq "$(device::group_of 1/0/1)" "br:0/1/0" "audio group"
eq "$(device::group_of 2/0/0)" "acs:2/0" "usb group"
eq "$(device::group_of 3/0/0)" "br:0/1/2" "nvme group"
eq "$(device::group_of 0/2/0)" "slot:0/2" "igpu group"

members=$(device::group_members "br:0/1/0" | sort | tr '\n' ' ')
eq "${members}" "1/0/0 1/0/1 " "gpu group members"

gap=$(device::group_gap 1/0/0 "1/0/0" | tr '\n' ' ')
eq "${gap}" "1/0/1 " "partial group leaves the audio function"

gap=$(device::group_gap 1/0/0 "1/0/0 1/0/1" || true)
eq "${gap}" "" "full gpu group has no gap"

device::is_console_bsf 0/2/0 || fail "vgapci0 should be the console"
if device::is_console_bsf 1/0/0; then
    fail "the second vgapci is not the console"
fi
device::bsf_is_storage 3/0/0 || fail "nvme should be storage"
if device::bsf_is_storage 1/0/0; then
    fail "gpu is not storage"
fi

# Guest config: both GPU functions, strict, not yet on ppt.
VM_CONFIG=$(printf '%s\n' \
    'passthru0=1/0/0=7:0' \
    'passthru1=1/0/1' \
    'passthru_strict=yes' \
    'passthru_reset=yes' \
    'passthru_rebind=yes')

bsfs=$(device::guest_bsfs | tr '\n' ' ')
eq "${bsfs}" "1/0/0 1/0/1 " "equals sign is stripped from the guest slot"

if device::preflight cachyos 2>"${ROOT}/pre1.err"; then
    fail "preflight should fail before the card is on ppt"
fi
grep -q "not ppt" "${ROOT}/pre1.err" || fail "preflight did not mention ppt: $(cat "${ROOT}/pre1.err")"

# Partial strict list fails closed on the group, and also on ppt.
VM_CONFIG=$(printf '%s\n' 'passthru0=1/0/0' 'passthru_strict=yes')
if device::preflight cachyos 2>"${ROOT}/pre2.err"; then
    fail "strict preflight should reject a partial GPU group"
fi
grep -q "1/0/1" "${ROOT}/pre2.err" || fail "partial group was not reported: $(cat "${ROOT}/pre2.err")"

# Handoff of the whole GPU group, then the guest may start.
VM_CONFIG=$(printf '%s\n' \
    'passthru0=1/0/0' \
    'passthru1=1/0/1' \
    'passthru_strict=yes' \
    'passthru_reset=yes')

device::handoff_one 1/0/0 cachyos gaming || fail "handoff gpu"
device::handoff_one 1/0/1 cachyos gaming || fail "handoff audio"
grep -q "set driver -f pci0:1:0:0 ppt" "${ROOT}/devctl.log" || fail "gpu was not bound to ppt"
grep -q "set driver -f pci0:1:0:1 ppt" "${ROOT}/devctl.log" || fail "audio was not bound to ppt"
eq "$(device::file_get "$(device::handoff_file 1/0/0)" driver)" "vgapci1" "original gpu driver kept"

if ! device::preflight cachyos 2>"${ROOT}/pre3.err"; then
    fail "preflight should pass after handoff: $(cat "${ROOT}/pre3.err")"
fi

# A second guest cannot take the card while the first owns it.
device::claim_all cachyos || fail "cachyos claim"
if device::owner_claim fedora 1/0/0; then
    fail "fedora claimed a device cachyos holds"
fi
eq "$(device::owner_get 1/0/0)" "cachyos" "owner unchanged after rejected claim"

# Preflight is read-only. A stale reservation is replaced only by the
# worker's locked claim operation.
device::owner_clear 1/0/0
device::owner_clear 1/0/1
echo fedora > "$(device::owner_file 1/0/0)"
if ! device::preflight cachyos 2>"${ROOT}/pre4.err"; then
    fail "stale owner should be cleared: $(cat "${ROOT}/pre4.err")"
fi
eq "$(device::owner_get 1/0/0)" "fedora" "preflight preserved stale record"
device::claim_all cachyos || fail "claim should replace stale owner"
eq "$(device::owner_get 1/0/0)" "cachyos" "claim replaced stale record"

# A live reservation must also block a competing start before /dev/vmm
# exists. A stopped check cannot clear it.
if device::owner_claim fedora 1/0/0; then
    fail "second guest took a startup reservation"
fi
if device::preflight fedora 2>"${ROOT}/reserved.err"; then
    fail "preflight ignored startup reservation"
fi
eq "$(device::owner_get 1/0/0)" "cachyos" "startup owner preserved"

# Reset runs only for a quirk that says yes, and only after config space answers.
cat > "${ROOT}/quirks" << 'EOF'
# comment
1/0/0 yes this card has survived a guest reboot
1/0/1 no audio function reset hangs
2/0/0 no
EOF
VM_TEST_QUIRKS="${ROOT}/quirks"
eq "$(device::quirk_reset 1/0/0)" "yes" "gpu quirk"
eq "$(device::quirk_reset 1/0/1)" "no" "audio quirk"
eq "$(device::quirk_reset 9/9/9)" "unknown" "missing quirk"

: > "${ROOT}/devctl.log"
device::reset_for_guest cachyos || fail "reset_for_guest"
grep -q "reset -d pci0:1:0:0" "${ROOT}/devctl.log" || fail "allowed reset did not run"
if grep -q "reset -d pci0:1:0:1" "${ROOT}/devctl.log"; then
    fail "disallowed audio reset ran"
fi
grep -q "skip reset of 1/0/1" "${VM_DS_PATH}/cachyos/vm-bhyve.log" \
    || fail "skipped reset was not logged"

VM_TEST_CFG_FAILS=100
if device::reset_to_ppt 1/0/0; then
    fail "reset should fail while config space is 0xffffffff"
fi
unset VM_TEST_CFG_FAILS
printf 'ffffffff \n' > "${ROOT}/cfg/1-0-0.00"
if device::reset_to_ppt 1/0/0; then
    fail "reset accepted the bare all-ones register returned by pciconf"
fi
printf '10de2484 \n' > "${ROOT}/cfg/1-0-0.00"
device::reset_to_ppt 1/0/0 || fail "valid bare register was rejected"
device::is_storage 0x010000 mps0 || fail "SCSI controller must be protected"

# Storage in the same bridge group is refused even after a successful bind.
cp "${ROOT}/pciconf-l" "${ROOT}/pciconf-l.ok"
cat >> "${ROOT}/pciconf-l" << 'EOF'
nvme1@pci0:1:0:2: class=0x010802 rev=0x00 hdr=0x00 vendor=0x144d device=0xa809 subvendor=0x144d subdevice=0xa809
EOF
if device::preflight cachyos 2>"${ROOT}/pre5.err"; then
    fail "storage sharing the GPU bridge must block start"
fi
grep -q "storage" "${ROOT}/pre5.err" || fail "storage group was not reported: $(cat "${ROOT}/pre5.err")"
mv "${ROOT}/pciconf-l.ok" "${ROOT}/pciconf-l"

cat > "${vm_dir}/cachyos/cachyos.conf" << 'EOF'
loader=uefi
cpu=4
memory=4G
passthru0=1/0/0
passthru1=1/0/1
passthru_strict=yes
passthru_rebind=yes
EOF
mkdir -p "${vm_dir}/fedora" "${vm_dir}/usbbox"
cp "${vm_dir}/cachyos/cachyos.conf" "${vm_dir}/fedora/fedora.conf"
cat > "${vm_dir}/usbbox/usbbox.conf" << 'EOF'
loader=uefi
cpu=2
memory=2G
passthru0=2/0/0
passthru_strict=yes
passthru_rebind=yes
EOF

# Profile apply hands the group over, and applying it twice does not flap.
cat > "${vm_dir}/.config/profiles/gaming.conf" << 'EOF'
description="Gaming"
start="cachyos"
stop=""
handoff="1/0/0 1/0/1"
snapshot="no"
bootenv="no"
allow_console="no"
EOF
cat > "${vm_dir}/.config/profiles/desktop.conf" << 'EOF'
description="Desktop"
start=""
stop="cachyos"
handoff=""
snapshot="no"
bootenv="no"
allow_console="no"
EOF

# Drop the handoff records from the direct calls above so apply records them.
rm -rf "${ROOT}/run"
: > "${ROOT}/devctl.log"

profile::apply gaming >"${ROOT}/apply1.out"
grep -q "Profile gaming is active" "${ROOT}/apply1.out" || fail "gaming apply did not finish: $(cat "${ROOT}/apply1.out")"
[ -f "${ROOT}/vmm/cachyos" ] || fail "gaming guest was not marked running"
eq "$(profile::active_name)" "gaming" "active profile"
lines=$(wc -l < "${ROOT}/devctl.log")
if device::restore_except "" 2>/dev/null; then
    fail "restore should refuse devices owned by a running guest"
fi
eq "$(wc -l < "${ROOT}/devctl.log")" "${lines}" "live guest was left attached"
# Protect guests started by older releases even when no owner file exists.
device::owner_clear 1/0/0
if device::handoff_one 1/0/0 fedora dev 2>/dev/null; then
    fail "live legacy guest lost its GPU"
fi
device::owner_claim cachyos 1/0/0 || fail "restore simulated owner"
grep -q "set driver -f pci0:1:0:0 ppt" "${ROOT}/devctl.log" || fail "profile did not bind the gpu"

# Console and storage handoff are refused before any start.
cat > "${vm_dir}/.config/profiles/bad-console.conf" << 'EOF'
description="bad"
start="cachyos"
handoff="0/2/0"
snapshot="no"
bootenv="no"
EOF
if profile::check bad-console >"${ROOT}/check.out" 2>"${ROOT}/check.err"; then
    fail "console handoff should fail check"
fi
grep -q "console" "${ROOT}/check.err" || fail "console refusal missing: $(cat "${ROOT}/check.err")"

cat > "${vm_dir}/.config/profiles/bad-disk.conf" << 'EOF'
description="bad"
start="cachyos"
handoff="3/0/0"
snapshot="no"
bootenv="no"
EOF
if profile::check bad-disk >"${ROOT}/check2.out" 2>"${ROOT}/check2.err"; then
    fail "disk handoff should fail check"
fi
grep -q "storage" "${ROOT}/check2.err" || fail "storage refusal missing: $(cat "${ROOT}/check2.err")"

# Second apply is a no-op. Desktop then returns the card to vgapci1.
lines=$(wc -l < "${ROOT}/devctl.log")
profile::apply gaming >"${ROOT}/apply2.out"
grep -q "already active" "${ROOT}/apply2.out" || fail "second apply was not a no-op: $(cat "${ROOT}/apply2.out")"
eq "$(wc -l < "${ROOT}/devctl.log")" "${lines}" "second apply issued devctl"

profile::apply desktop >"${ROOT}/apply3.out"
grep -q "Profile desktop is active" "${ROOT}/apply3.out" || fail "desktop apply failed: $(cat "${ROOT}/apply3.out")"
grep -q "set driver -f pci0:1:0:0 vgapci$" "${ROOT}/devctl.log" || fail "gpu was not returned to the host"
[ ! -f "$(device::handoff_file 1/0/0)" ] || fail "handoff record left behind"
eq "$(profile::active_name)" "desktop" "desktop is active"

# Stop guests that are not configured are skipped without blocking apply.
cat > "${vm_dir}/.config/profiles/absent-stop.conf" << 'EOF'
description="Absent stop"
start=""
stop="notinstalled"
handoff=""
snapshot="yes"
bootenv="no"
allow_console="no"
EOF
profile::check absent-stop >"${ROOT}/absent-check.out" 2>"${ROOT}/absent-check.err" ||
    fail "absent stop guest blocked profile: $(cat "${ROOT}/absent-check.err")"
profile::plan -T absent-stop >"${ROOT}/absent-plan.out"
grep -q $'Skip\tnotinstalled\tAbsent' "${ROOT}/absent-plan.out" ||
    fail "plan omitted absent stop guest skip"
grep -q $'Validation\tabsent-stop\tReady' "${ROOT}/absent-plan.out" ||
    fail "absent stop guest did not validate"
actions_before=$(cat "${ROOT}/actions.log")
profile::apply absent-stop >"${ROOT}/absent-apply.out" ||
    fail "absent stop guest blocked apply: $(cat "${ROOT}/absent-apply.out")"
grep -q "Profile absent-stop is active" "${ROOT}/absent-apply.out" ||
    fail "absent stop profile was not activated"
eq "$(profile::active_name)" "absent-stop" "absent stop profile active"
eq "$(cat "${ROOT}/actions.log")" "${actions_before}" "absent stop guest changed guest actions"

# Start guests still have to exist before a profile can be applied.
cat > "${vm_dir}/.config/profiles/absent-start.conf" << 'EOF'
description="Absent start"
start="notinstalled"
handoff=""
snapshot="no"
EOF
if profile::check absent-start >"${ROOT}/absent-start.out" 2>"${ROOT}/absent-start.err"; then
    fail "absent start guest was accepted"
fi
grep -q "guest notinstalled does not exist" "${ROOT}/absent-start.err" ||
    fail "absent start guest was not explained: $(cat "${ROOT}/absent-start.err")"

# A handoff with no guest to start is refused.
cat > "${vm_dir}/.config/profiles/orphan.conf" << 'EOF'
description="orphan"
start=""
handoff="1/0/0 1/0/1"
snapshot="no"
EOF
if profile::check orphan >"${ROOT}/check3.out" 2>"${ROOT}/check3.err"; then
    fail "handoff without a guest should fail"
fi
grep -q "nowhere to go" "${ROOT}/check3.err" || fail "orphan handoff was not explained"

# A failed switch must restore the previous guest's devices and state.
profile::apply gaming >/dev/null
cat > "${vm_dir}/.config/profiles/dev.conf" << 'EOF'
start="fedora"
stop="cachyos"
handoff="1/0/0 1/0/1"
snapshot="no"
EOF
eval "$(declare -f profile::start_guest | sed '1s/profile::start_guest/profile::start_guest_real/')"
profile::start_guest() {
    [ "$1" = fedora ] && return 1
    profile::start_guest_real "$@"
}
if profile::apply dev >"${ROOT}/failed.out" 2>"${ROOT}/failed.err"; then
    fail "profile reported success after guest startup failed"
fi
eq "$(profile::active_name)" "gaming" "previous profile recovered"
[ -e "${ROOT}/vmm/cachyos" ] || fail "previous guest not restarted"
eq "$(device::owner_get 1/0/0)" "cachyos" "previous GPU owner recovered"

# The map must record each start guest's actual PCI devices.
profile::apply desktop >/dev/null
cat > "${vm_dir}/.config/profiles/multi.conf" << 'EOF'
start="cachyos usbbox"
stop=""
handoff="1/0/0 1/0/1 2/0/0"
snapshot="no"
EOF
profile::apply multi >/dev/null
eq "$(device::owner_get 1/0/0)" "cachyos" "GPU owner"
eq "$(device::owner_get 2/0/0)" "usbbox" "USB owner"
eq "$(device::file_get "$(device::handoff_file 2/0/0)" guest)" "usbbox" "USB handoff target"

# Preview and generate a new profile without touching devices or guests.
mkdir -p "${vm_dir}/newguest"
printf 'loader=uefi\ncpu=4\nmemory=8G\n' > "${vm_dir}/newguest/newguest.conf"
actions_before=$(cat "${ROOT}/actions.log")
devices_before=$(cat "${ROOT}/devctl.log")
wizard::list -T > "${ROOT}/wizard-list"
grep -q 'host console GPU' "${ROOT}/wizard-list" || fail "wizard did not identify console conflict"
wizard::plan newgaming newguest 1/0/0 2/0/0 4/0/0 > "${ROOT}/wizard-plan"
grep -q 'stop="cachyos usbbox"' "${ROOT}/wizard-plan" || fail "wizard missed conflicting owners"
grep -q 'passthru1="1/0/1"' "${ROOT}/wizard-plan" || fail "wizard omitted GPU audio function"
[ ! -e "${vm_dir}/.config/profiles/newgaming.conf" ] || fail "preview wrote a profile"
profile::guard wizard::create newgaming newguest 1/0/0 2/0/0 4/0/0 >/dev/null
grep -q 'handoff="1/0/0 1/0/1 2/0/0 4/0/0"' "${vm_dir}/.config/profiles/newgaming.conf" || fail "wizard profile incomplete"
profile::plan -T newgaming > "${ROOT}/generated-plan"
grep -q $'Validation\tnewgaming\tReady' "${ROOT}/generated-plan" || fail "generated profile did not pass preflight"
grep -q '8G memory' "${ROOT}/generated-plan" || fail "plan omitted resources"
printf 'loader=uefi\ncpu=65\nmemory=8G\n' > "${vm_dir}/newguest/newguest.conf"
profile::plan -T newgaming > "${ROOT}/oversized-plan"
grep -q 'exceed the host' "${ROOT}/oversized-plan" || fail "profile omitted host vCPU limit"
actions_before=$(cat "${ROOT}/actions.log")
if profile::apply newgaming >/dev/null 2>&1; then fail "profile accepted an oversized guest"; fi
eq "$(cat "${ROOT}/actions.log")" "${actions_before}" "oversized target did not stop another guest"
eq "$(cat "${ROOT}/actions.log")" "${actions_before}" "preview and wizard did not change guests"
eq "$(cat "${ROOT}/devctl.log")" "${devices_before}" "preview and wizard did not change PCI bindings"
if ( wizard::plan unsafe newguest 0/2/0 ) >/dev/null 2>&1; then fail "wizard accepted host console GPU"; fi
profile::plan -T bad-console > "${ROOT}/blocked-plan"
grep -q $'Validation\tbad-console\tBlocked' "${ROOT}/blocked-plan" || fail "invalid dry run was marked ready"

# A lock file alone must never satisfy startup readiness.
rm -f "${ROOT}/vmm/fedora"
touch "${vm_dir}/fedora/run.lock"
if profile::wait_started fedora; then
    fail "run.lock was accepted as a started guest"
fi
rm -f "${vm_dir}/fedora/run.lock"

# PCI slot calculation distinguishes slots on the same host bus.
_slot=4 _bus=0 _maxslots=31 _opts="" _devices=""
VM_CONFIG=$'passthru0=1/0/0\npassthru1=1/1/0'
vm::bhyve_device_passthru || fail "build passthrough devices"
case "${_devices}" in
    *"0:4:0,passthru,1/0/0"*"0:5:0,passthru,1/1/0"*) ;;
    *) fail "separate physical slots must map to separate virtual slots" ;;
esac

# Resetting a device for a guest must pass that guest to PPT recovery and
# policy restoration instead of an empty name.
mkdir -p "$(device::runtime_path)/owners" "$(device::runtime_path)/ppt-policy"
printf 'cachyos\n' > "$(device::owner_file 1/0/0)"
: > "${ROOT}/devctl.log"
device::devctl set driver -f pci0:1:0:0 ppt0
cat > "${ROOT}/ppt-helper" << EOF
#!/bin/sh
printf '%s\n' "\$*" >> "${ROOT}/ppt-helper.log"
[ "\$1" = ppt-recover ] && : > "${ROOT}/ppt-recovered"
exit 0
EOF
chmod +x "${ROOT}/ppt-helper"
native::resource_helper(){ printf '%s\n' "${ROOT}/ppt-helper"; }
rm -f "${ROOT}/ppt-recovered" "${ROOT}/ppt-helper.log"
device::reset_to_ppt 1/0/0 cachyos || fail "guest reset did not recover its ppt device"
grep -q '^ppt-recover cachyos$' "${ROOT}/ppt-helper.log" \
    || fail "reset lost the guest name in PPT recovery: $(cat "${ROOT}/ppt-helper.log")"

# Plasma edits only the lifecycle fields. A stale editor cannot overwrite
# a newer policy, and saving must not move any guests or service jails.
VM_TEST_ROOT="${ROOT}/policy-host"
mkdir -p "${VM_TEST_ROOT}/vmm"
policy="${vm_dir}/.config/profiles/focus.conf"
cat > "$policy" <<'EOF'
# preserved
description="My work services"
snapshot="no"
bootenv="no"
post_hook="echo done"
perf_reserve_cores="2"
EOF
jail::names(){ printf 'indexer\n'; }
profile::load focus
revision=$(profile::revision)
profile::guard profile::configure_locked focus "$revision" - absent indexer - no yes >/dev/null
grep -qx 'post_hook="echo done"' "$policy" && grep -qx '# preserved' "$policy" &&
    grep -qx 'perf_reserve_cores="2"' "$policy" || fail 'profile edit lost custom settings'
[ ! -f "${VM_TEST_ROOT}/jails/indexer" ] || fail 'saving a profile started a jail'
if profile::guard profile::configure_locked focus "$revision" - - - - no no >/dev/null 2>&1; then
    fail 'stale workspace editor overwrote newer settings'
fi
profile::load focus
revision=$(profile::revision)
for bad in 'unknown - - -' '- - indexer indexer' '- - missing -' '- ,invalid - -' '- bad/name - -'; do
    if profile::guard profile::configure_locked focus "$revision" $bad no no >/dev/null 2>&1; then
        fail "invalid assignment accepted: $bad"
    fi
done
profile::plan -T focus > "${ROOT}/focus-plan"
grep -q 'Silence noncritical' "${ROOT}/focus-plan" || fail 'missing quiet preview'
profile::apply focus "$revision" >/dev/null
[ -f "${VM_TEST_ROOT}/jails/indexer" ] || fail 'applying an edited profile did not start the jail'
profile::guard profile::configure_locked focus "$revision" - - - indexer no no >/dev/null
profile::status -T | grep -q Degraded || fail 'changed profile still reported active'
if profile::apply focus "$revision" >/dev/null 2>&1; then fail 'stale plan applied'; fi
[ -f "${VM_TEST_ROOT}/jails/indexer" ] || fail 'stale plan altered a jail'
profile::apply focus >/dev/null
[ ! -f "${VM_TEST_ROOT}/jails/indexer" ] || fail 'profile did not stop the jail'
profile::status -T | grep -q Active || fail 'edited profile did not reconcile'

echo "device-profile: ok"
