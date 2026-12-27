#!/bin/sh
# Exercise the workstation schema, device renderer and shared reservations.
set -e
cd "$(dirname "$0")/.."
LIB=$(pwd)
setvar() { eval "$1=\"\$2\""; }
for lib in util config datastore cmd device run native profile; do
    . "./lib/vm-${lib}"
done
fixture=$(mktemp -d)
trap 'rm -rf "${fixture}"' EXIT
VM_TEST_ROOT="${fixture}"
vm_dir="${fixture}/vm"
VM_DS_PATH="${vm_dir}"
VM_DATASTORE_LIST=default
VM_HOST_ARCH=amd64
_name=gaming
mkdir -p "${vm_dir}/${_name}"
config="${vm_dir}/${_name}/${_name}.conf"
cat > "${config}" <<'CONFIG'
loader=uefi
cpu=4
memory=8G
virtio_modern=auto
desktop_display=venus
desktop_agent=auto
disk0_type=virtio-blk
disk0_name=disk0.img
disk0_queues=auto
disk0_io_threads=auto
network0_type=virtio-net
network0_rx_direct=auto
cache_warm=128M
io_affinity=0-1
CONFIG
schema='config.dump
config.validate
pci.B.S.F.modern
pci.B.S.F.evdev_serial
pci.B.S.F.num_queues
pci.B.S.F.queues
pci.B.S.F.io_threads
pci.B.S.F.rx_direct
memory.host_reserve
memory.numa_local
io.cpuset
pci.B.S.F.cache_profile
pci.B.S.F.rfb_mode
pci.B.S.F.fps
pci.B.S.F.port.N.mode
pci.B.S.F.renderer
pci.B.S.F.resource_memory
pci.B.S.F.viewer
pci.B.S.F.host_visible
pci.B.S.F.slot.N.plugtime
pci.B.S.F.balloon_size'
(
    grep_marker="${fixture}/grep-calls"
    grep(){
        printf 'x\n' >> "${grep_marker}"
        command grep "$@"
    }
    NATIVE_SCHEMA_LOADED=yes
    NATIVE_SCHEMA='pci.B.S.F.modern'
    NATIVE_SCHEMA_AVAILABLE=''
    NATIVE_SCHEMA_MISSING=''
    native::has pci.B.S.F.modern
    native::has pci.B.S.F.modern
    if native::has pci.B.S.F.missing; then exit 1; fi
    if native::has pci.B.S.F.missing; then exit 1; fi
    grep_calls=$(wc -l < "${grep_marker}")
    [ "${grep_calls}" -eq 2 ]
)
mapping=1
remote_mapping=1
bhyve(){
    case "$*" in
        '-o help') printf '%s\n' "${schema}" ;;
        '-s help') printf 'virtio-gpu\nivshmem\nxhci\nvirtio-input\nvirtio-balloon\n' ;;
        *'-o config.dump=true'*) printf 'name=%s\n' "${_name}"; return 1 ;;
        *) return 1 ;;
    esac
}
sysctl(){ case "$*" in '-n hw.vmm.user_mem_mapping') echo "${mapping}" ;; '-n hw.vmm.remote_user_mem') echo "${remote_mapping}" ;; '-n hw.hibernate.required_bytes') echo 17179869184 ;; '-n hw.hibernate.polled_writer') echo "${polled_writer:-1}" ;; '-n hw.vmm.mem_reclaim'|'-n hw.vmm.balloon_ctl') echo 1 ;; *) return 1 ;; esac; }
config::load "${config}"
(
    _bus=0 _slot=4 _maxslots=32 _devices="" NATIVE_DISPLAY=off
    VM_CONFIG="xhci_mouse=no"
    vm::bhyve_device_mouse
    [ -z "${_devices}" ] && [ "${_slot}" = 4 ] || exit 1
    VM_CONFIG="xhci_mouse=yes"
    vm::bhyve_device_mouse
    [ "${_devices}" = " -s 0:4:0,xhci,tablet" ]
    NATIVE_DISPLAY=venus
    VM_CONFIG="xhci_mouse_serial=desktop-Primary_01"
    vm::bhyve_device_mouse
    [ "${_devices}" = " -s 0:4:0,xhci,tablet -s 0:5:0,xhci,tablet=serial=desktop-Primary_01" ]
    saved="${_devices}"
    for serial in "" "a,b" "a=b" "two words" "12345678901234567890123456789012"; do
        VM_CONFIG="xhci_mouse_serial=${serial}"
        if vm::bhyve_device_mouse; then exit 1; fi
        [ "${_devices}" = "${saved}" ] && [ "${_slot}" = 6 ] || exit 1
    done
)
native::validate
features=$(native::features -T)
for feature in network-queues numa-local venus venus-remote-map hibernate-storage hibernate-polled; do
    printf '%s\n' "${features}" | grep -Fx "$(printf '%s\tYes' "${feature}")" >/dev/null
done
( polled_writer=0; if native::feature hibernate-polled; then exit 1; fi )
(
    remote_mapping=0
    native::feature venus
    if native::feature venus-remote-map; then exit 1; fi
)
native::modern
[ "$(native::gpu_bytes)" -gt 2147483648 ]
_opts="" _devices="" _bus=0 _slot=4 _maxslots=31
native::run_options
case "${_opts}" in *'memory.host_reserve=2G'*'io.cpuset=0-1'*) ;; *) exit 1 ;; esac
(
    _cpu_domain=1 _pin_options='-p 0:4 -p 1:6' _cpu_pool="" _bhyve_options=""
    native::run_options
    [ -z "${_cpu_domain}" ]
    case "${_opts}" in *'memory.numa_local=true'*) ;; *) exit 1 ;; esac
)
for mode in pool legacy explicit; do
    (
        _cpu_domain=1 _pin_options='-p 0:4 -p 1:6' _cpu_pool="" _bhyve_options=""
        case "${mode}" in
            pool) _cpu_pool=4,6 ;;
            legacy) NATIVE_SCHEMA_LOADED=yes NATIVE_SCHEMA="" ;;
            explicit) _bhyve_options='-o domains.0.domain_policy=prefer:0' ;;
        esac
        native::run_options
        [ "${_cpu_domain}" = 1 ]
        case "${_opts}" in *'memory.numa_local=true'*) exit 1 ;; esac
    )
done
_type=virtio-blk _num=0
native::disk_options
case "${_opts}" in *'modern=true,num_queues=4,io_threads=4,cache_profile='*) ;; *) exit 1 ;; esac
_emulation=virtio-net _devices=nic
native::network_options
[ "${_devices}" = nic,modern=true,rx_direct=true ]
(
    VM_CONFIG="${VM_CONFIG}
network0_queues=auto"
    native::validate
    _devices=nic
    native::network_options
    [ "${_devices}" = nic,modern=true,queues=4 ]
    VM_CONFIG=$(printf '%s\n' "${VM_CONFIG}" | sed 's/^network0_queues=.*/network0_queues=17/')
    if native::validate 2>/dev/null; then exit 1; fi
    VM_CONFIG=$(printf '%s\n' "${VM_CONFIG}" | sed 's/^network0_queues=.*/network0_queues=2/')
    native::validate
    _devices=nic
    native::network_options
    [ "${_devices}" = nic,modern=true,queues=2 ]
    NATIVE_SCHEMA_LOADED=''
    schema=$(printf '%s\n' "${schema}" | grep -v -F 'pci.B.S.F.queues')
    if native::validate 2>/dev/null; then exit 1; fi
    VM_CONFIG=$(printf '%s\n' "${VM_CONFIG}" | sed 's/^network0_queues=.*/network0_queues=auto/')
    native::validate
    _devices=nic
    native::network_options
    [ "${_devices}" = nic,modern=true,rx_direct=true ]
)
(
    VM_CONFIG="${VM_CONFIG}
network0_adaptive_batch=auto"
    native::validate
    _devices=nic
    native::network_options
    [ "${_devices}" = nic,modern=true,rx_direct=true ]
    VM_CONFIG=$(printf '%s\n' "${VM_CONFIG}" | sed 's/adaptive_batch=auto/adaptive_batch=yes/')
    if native::validate 2>/dev/null; then exit 1; fi
    NATIVE_SCHEMA_LOADED=''
    schema="${schema}
pci.B.S.F.adaptive_batch
pci.B.S.F.batch_size"
    features=$(native::features -T)
    for feature in batch-size adaptive-batch; do
        printf '%s\n' "${features}" | grep -Fxq "$(printf '%s\tYes' "${feature}")"
    done
    VM_CONFIG="${VM_CONFIG}
network0_queues=2
network0_batch_size=32"
    native::validate
    _devices=nic
    native::network_options
    [ "${_devices}" = nic,modern=true,queues=2,batch_size=32,adaptive_batch=true ]
    valid="${VM_CONFIG}"
    for bad in batch_size=1025 batch_size=0 batch_size=x adaptive_batch=bogus type=e1000; do
        VM_CONFIG=$(printf '%s\n' "${valid}" | sed "s/^network0_${bad%%=*}=.*/network0_${bad}/")
        if native::validate 2>/dev/null; then exit 1; fi
    done
)
_native_view="${fixture}/display"
native::add_devices
case "${_devices}" in *'virtio-gpu,'*'renderer=venus'*'host_visible=4G'*'virtio-console,modern=true'*) ;; *) exit 1 ;; esac
case "${_opts}" in *'port.1.name=org.qemu.guest_agent.0'*'port.1.mode=0600'*) ;; *) exit 1 ;; esac
(
    VM_CONFIG=$(printf '%s\n' "${VM_CONFIG}" | sed 's/^desktop_display=.*/desktop_display=ivshmem/')
    native::validate
    [ "$(native::display_bytes)" = 134217728 ]
    _devices="" _opts="" _slot=4
    native::add_devices
    case "${_devices}" in *'ivshmem,size=128M,viewer=true'*'virtio-console'*) ;; *) exit 1 ;; esac
)
(
    VM_CONFIG="${VM_CONFIG}
input0_path=/dev/input/event7
input0_serial=gamepad:01
usb0_bus=1
usb0_address=2
usb0_vendor=0x1234
usb0_product=0x5678
usb0_serial=serial-1"
    native::validate
    _devices="" _opts="" _bus=0 _slot=30 _maxslots=31
    native::add_host_devices
    case "${_devices}" in *'0:30:0,virtio-input,/dev/input/event7'*'1:0:0,xhci'*) ;; *) exit 1 ;; esac
    case "${_opts}" in *'pci.1.0.0.slot.1.device=hostusb'*'pci.1.0.0.slot.1.serial=serial-1'*) ;; *) exit 1 ;; esac
    case "${_opts}" in *'pci.0.30.0.evdev_serial=gamepad:01'*) ;; *) exit 1 ;; esac
    (
        NATIVE_SCHEMA=$(printf '%s\n' "${NATIVE_SCHEMA}" | grep -v evdev_serial)
        NATIVE_SCHEMA_AVAILABLE=''
        NATIVE_SCHEMA_MISSING=''
        if native::validate >/dev/null 2>&1; then exit 1; fi
        VM_CONFIG=$(printf '%s\n' "${VM_CONFIG}" | grep -v '^input0_serial=')
        native::validate
    )
    for bad in 'pad,ro' 'pad=2' 'two words' "$(printf '%080d' 0)"; do
        (
            VM_CONFIG=$(printf '%s\n' "${VM_CONFIG}" | sed "s/^input0_serial=.*/input0_serial=$bad/")
            if native::validate >/dev/null 2>&1; then exit 1; fi
            exit 0
        )
    done
    VM_CONFIG=$(printf '%s\n' "${VM_CONFIG}" | sed 's/^usb0_address=.*/usb0_address=auto/')
    native::validate
    vmusb(){
        [ "$*" = "resolve 1 0x1234 0x5678 serial-1" ] || return 1
        echo 17
    }
    _opts="" _slot=4
    native::add_host_devices
    case "${_opts}" in *'slot.1.address=17 '*) ;; *) exit 1 ;; esac
    vmusb(){ return 1; }
    if native::add_host_devices; then exit 1; fi
    VM_CONFIG=$(printf '%s\n' "${VM_CONFIG}" | sed '/^usb0_serial=/d')
    if native::validate 2>/dev/null; then exit 1; fi
    VM_CONFIG=$(printf '%s\n' "${VM_CONFIG}" | sed 's/^usb0_address=.*/usb0_address=128/')
    if native::validate 2>/dev/null; then exit 1; fi
)
(
    VM_CONFIG="${VM_CONFIG}
balloon_size=auto"
    native::validate
    [ "${NATIVE_BALLOON}" = 0 ]
    _devices="" _opts="" _slot=4
    native::add_devices
    case "${_devices}" in *'virtio-balloon,balloon_size=0,page_reporting=true'*) ;; *) exit 1 ;; esac
    VM_CONFIG="${VM_CONFIG}
wired_memory=yes"
    native::settings
    [ "${NATIVE_BALLOON}" = off ]
    VM_CONFIG=$(printf '%s\n' "${VM_CONFIG}" | sed 's/^balloon_size=.*/balloon_size=1G/')
    if native::validate 2>/dev/null; then exit 1; fi
)
mapping=0
if native::validate 2>/dev/null; then exit 1; fi
mapping=1
(
    # First setting wins, so replace the value in the fixture config.
    VM_CONFIG=$(printf '%s\n' "${VM_CONFIG}" | sed 's/^desktop_display=.*/desktop_display=2d/')
    VM_CONFIG="${VM_CONFIG}
desktop_resolution=3840x2160
desktop_scanout_memory=1M"
    if native::validate 2>/dev/null; then exit 1; fi
)
# Auto policies also permit a stock bhyve installation.
(
    schema='' NATIVE_SCHEMA_LOADED=''
    VM_CONFIG='loader=uefi
cpu=4
desktop_display=auto
desktop_agent=auto
virtio_modern=auto
disk0_type=virtio-blk
disk0_queues=auto
disk0_io_threads=auto
network0_type=virtio-net
network0_rx_direct=auto'
    native::validate
    [ "${NATIVE_DISPLAY}:${NATIVE_AGENT}" = off:no ]
    if native::modern; then exit 1; fi
)
# Both managers reject an active name or a sleep transaction before startup.
common=$(device::common_root)
mkdir -p "${common}/guests/gaming/active"
printf 'gaming\n' > "${common}/guests/gaming/active/vm"
if device::locked native::claim_guest_locked gaming 2>/dev/null; then exit 1; fi
rm -rf "${common}/guests/gaming"
touch "${common}/sleep.guard"
if profile::guard true 2>/dev/null; then exit 1; fi
if device::locked native::claim_guest_locked gaming 2>/dev/null; then exit 1; fi
rm "${common}/sleep.guard"
device::locked native::claim_guest_locked gaming
[ "$(device::file_get "$(native::registry_file gaming)" manager)" = vm-bhyve ]
(
    vm::local_worker_active(){ return 0; }
    bhyvectl(){ printf '%s\n' "$*" > "${fixture}/balloon-control"; }
    native::balloon_control gaming
    grep -q -- '--get-balloon' "${fixture}/balloon-control"
    native::balloon_control gaming 512M
    grep -q -- '--set-balloon=512M' "${fixture}/balloon-control"
    if native::balloon_control gaming invalid 2>/dev/null; then exit 1; fi
)
# Reserve and compare resources using the same access/key format as vmprofile.
record=$(native::resource_file gaming)
resources=$(printf 'w\tpath:/shared/disk\nr\tpath:/shared/iso')
device::locked native::reserve_resources_locked "${resources}"
[ "$(cat "${record}")" = "${resources}" ]
printf 'w\tpath:/shared/iso\n' > "${record%/*}/development"
if device::locked native::reserve_resources_locked "${resources}" 2>/dev/null; then exit 1; fi
printf 'r\tpath:/shared/iso\n' > "${record%/*}/development"
device::locked native::reserve_resources_locked "${resources}"
# A live native profile must also block a manager PCI device or disk claim.
mkdir -p "${common}/guests/dev/active"
printf 'dev\n' > "${common}/guests/dev/active/vm"
printf 'pci0:1:0:0 nvidia\n' > "${common}/guests/dev/active/devices"
[ "$(native::profile_owner 1/0/0)" = dev ]
printf 'w\tpath:/shared/disk\n' > "${common}/guests/dev/active/resources"
if device::locked native::reserve_resources_locked "${resources}" 2>/dev/null; then exit 1; fi
rm -rf "${common}/guests/dev"
# The viewer journal survives incomplete cleanup, allowing safe recovery.
native::settings
native::view_prepare
native::view_phase running
[ "$(device::file_get "${_native_view}/state" phase)" = running ]
[ "$(device::file_get "${_native_view}/state" shared_device)" = gpu ]
touch "${_native_view}/unexpected"
if device::locked native::release_guest_locked gaming 2>/dev/null; then exit 1; fi
[ -f "${_native_view}/state" ]
rm "${_native_view}/unexpected"
touch "${_native_view}/state.XYZabc"
device::locked native::release_guest_locked gaming
[ ! -e "${_native_view}" ] && [ ! -e "${record}" ] && [ ! -e "$(native::registry_file gaming)" ]
echo 'workstation-native: ok'
