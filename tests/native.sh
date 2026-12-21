#!/bin/sh
# Check the locking primitive and TSV writer under the host's actual sh.
set -e
cd "$(dirname "$0")/.."
. ./lib/vm-util
fixture=$(mktemp -d)
holder=
cleanup() {
    if [ -n "${holder}" ]; then
        touch "${fixture}/release"
        wait "${holder}" || true
    fi
    rm -rf "${fixture}"
}
trap cleanup EXIT
cc -Wall -Wextra -Werror -o "${fixture}/vm-lockfd" src/vm-lockfd.c
LIB="${fixture}"

(
    util::lock_fd 8 0
    touch "${fixture}/ready"
    while [ ! -e "${fixture}/release" ]; do sleep 0.05; done
) 8>>"${fixture}/lock" &
holder=$!
i=0
while [ ! -e "${fixture}/ready" ] && [ "${i}" -lt 100 ]; do
    sleep 0.05
    i=$((i + 1))
done
[ -e "${fixture}/ready" ] || exit 1
if ( util::lock_fd 8 0 ) 8>>"${fixture}/lock"; then
    echo "FAIL: a second descriptor acquired a held lock" >&2
    exit 1
fi
touch "${fixture}/release"
wait "${holder}"
holder=
( util::lock_fd 8 0 ) 8>>"${fixture}/lock"

actual=$(util::tsv_row "long value" "$(printf 'tab\tback\\\\slash\nnext')" "")
expected=$(printf 'long value\ttab\\tback\\\\\\\\slash\\nnext\t')
[ "${actual}" = "${expected}" ] || { echo "FAIL: TSV escaping: ${actual}" >&2; exit 1; }

# Exercise actual machine-readable guest/profile output, even with long
# names and missing optional runtime columns.
setvar() { eval "$1=\"\$2\""; }
. ./lib/vm-config
. ./lib/vm-cmd
. ./lib/vm-datastore
. ./lib/vm-run
. ./lib/vm-native
. ./lib/vm-device
. ./lib/vm-core
. ./lib/vm-profile
. ./lib/vm-network-info
. ./lib/vm-slirp
VM_TEST_ROOT="${fixture}"
vm_dir="${fixture}/vm"
VM_DATASTORE_LIST=default
VM_DS_PATH="${vm_dir}"
guest=guest-with-a-name-beyond-the-human-column-width
mkdir -p "${vm_dir}/${guest}" "${vm_dir}/.config/profiles"
printf 'loader=uefi\ncpu=2\nmemory=2G\n' > "${vm_dir}/${guest}/${guest}.conf"
printf 'description="A long profile with spaces"\n' > "${vm_dir}/.config/profiles/${guest}.conf"
vm::running_load() { VM_RUN_BHYVE=; VM_RUN_LOAD=; }
util::check_bhyve_suspend() { return 1; }
rows=$(set +e; core::list -T)
printf '%s\n' "${rows}" | awk -F '\t' -v name="${guest}" '
    NR==1 { if ($1!="NAME" || $NF!="SUSPEND") exit 1 }
    NR==2 { if ($1!=name || $8!="Stopped" || NF!=11) exit 1; found=1 }
    END { if (!found) exit 1 }
' || { echo "FAIL: guest TSV" >&2; exit 1; }
profiles=$(profile::list -T)
printf '%s\n' "${profiles}" | awk -F '\t' -v name="${guest}" '
    NR==2 { if ($1==name && $2=="A long profile with spaces") found=1 }
    END { if (!found) exit 1 }
' || { echo "FAIL: profile TSV" >&2; exit 1; }
printf 'network0_mac="58:9c:fc:00:01:02"\nssh_user="debian"\n' >> "${vm_dir}/${guest}/${guest}.conf"
printf '? (192.0.2.10) at 58:9c:fc:0:1:2 on bridge0 expires in 30 seconds [ethernet]\n' > "${fixture}/arp"
config::load "${vm_dir}/${guest}/${guest}.conf"
VM_NEIGHBORS=$(network::neighbors)
network::guest_addresses Running
[ "${VM_GUEST_IP}" = "192.0.2.10" ] || { echo "FAIL: native MAC lookup" >&2; exit 1; }
printf '0 58:9c:fc:00:01:02 198.51.100.10 guest *\n1 58:9c:fc:00:01:02 198.51.100.11 expired *\n' > "${fixture}/dnsmasq.leases"
VM_NEIGHBORS=$(network::neighbors)
network::guest_addresses Running
[ "${VM_GUEST_IP}" = "192.0.2.10,198.51.100.10" ] || { echo "FAIL: current DHCP lease lookup" >&2; exit 1; }
printf 'guest_ip="2001:db8::10/64"\ntags="work dev"\n' >> "${vm_dir}/${guest}/${guest}.conf"
rows=$(set +e; core::list -J -a)
printf '%s\n' "${rows}" | grep -q '"IP":"2001:db8::10"' || { echo "FAIL: JSON IP column" >&2; exit 1; }
inventory=$(set +e; network::inventory --list)
printf '%s\n' "${inventory}" | grep -q '"ansible_host":"2001:db8::10"' || { echo "FAIL: Ansible host" >&2; exit 1; }
printf '%s\n' "${inventory}" | grep -q '"tag_work"' || { echo "FAIL: Ansible tag group" >&2; exit 1; }
util::validate_cidr '2001:db8::10/64'
if util::validate_cidr '192.0.2.256/24'; then exit 1; fi

# Exercise limits above the former catalog ceiling using the native shell.
VM_HOST_ARCH=amd64
sysctl(){ case "$*" in *hw.vmm.maxcpu*) echo 512 ;; *hw.ncpu*) echo 64 ;; *hw.physmem*) echo 68719476736 ;; *) return 1 ;; esac; }
[ "$(util::vcpu_limit)" = 512 ]
util::validate_cpu_count 384
if util::validate_cpu_count 513 2>/dev/null; then exit 1; fi
[ "$(util::cpu_count '384,sockets=1,cores=192,threads=2')" = 384 ]
if util::cpu_count '384,sockets=1,cores=32,threads=2'; then exit 1; fi
VM_CONFIG='cpu=384
cpu_sockets=1
cpu_cores=auto
cpu_threads=1
memory=32G'
vm::__cpu topology
[ "${topology}" = 384,sockets=1,cores=384,threads=1 ]
slirp::supported(){ [ -z "$1" ] || setvar "$1" ""; return 0; }
util::limits -J | grep -q '"MAX_VCPUS":"512"'

# The read-only dry run should work without creating ownership records.
printf 'description="Preview only"\n' > "${vm_dir}/.config/profiles/preview.conf"
profile::plan -J preview | grep -q '"STATE":"Ready"'
[ ! -e "$(device::runtime_path)" ]

# Configure a NAT NIC and its forwarding rules with the same renderer
# used for real guest creation. Neither a bridge nor a tap is involved.
rules='tcp:127.0.0.1:2222-:22;udp:127.0.0.1:2200-:2200 tcp:127.0.0.1:33890-:3389'
normalized='tcp:127.0.0.1:2222-:22;udp:127.0.0.1:2200-:2200;tcp:127.0.0.1:33890-:3389'
[ "$(slirp::normalize_rules "${rules}")" = "${normalized}" ]
for invalid in 'tcp:127.0.0.256:2222-:22' 'tcp:0127.0.0.1:2222-:22' 'tcp:127.0.0.1:65536-:22' \
    'tcp:127.0.0.1:2222-:22;tcp::2222-:23' 'tcp:127.0.0.1:2222-:22,mac=ff'; do
    if slirp::normalize_rules "${invalid}" >/dev/null 2>&1; then echo "FAIL: invalid SLIRP rule accepted" >&2; exit 1; fi
done
(
    VM_CONFIG='network0_slirp_hostfwd=tcp:127.0.0.1:2222-10.0.2.20:22'
    _network_config_ipaddress=10.0.2.20/24
    slirp::cloud_network
    [ "${_network_config_gateway4}" = 10.0.2.2 ]
    [ "${_network_config_nameservers}" = 10.0.2.3 ]
)
changes=$(slirp::settings 0 virtio-net "${rules}")
changes="${changes}
guest_ip=\"\"
cpu=\"384\"
memory=\"32G\""
config::apply_settings "${vm_dir}/${guest}/${guest}.conf" "${changes}"
config::load "${vm_dir}/${guest}/${guest}.conf"
vm::validate_resources
vm::validate_networks
sockstat(){ printf '%s\n' 'USER COMMAND PID FD PROTO LOCAL ADDRESS FOREIGN ADDRESS' 'nobody test 99 3 tcp4 *:2222 *:*'; }
if vm::validate_networks start 2>/dev/null; then echo "FAIL: occupied SLIRP port accepted" >&2; exit 1; fi
sockstat(){ return 1; }
vm::validate_networks start
switch::provision(){ echo "FAIL: SLIRP used a TAP backend" >&2; exit 1; }
_name="${guest}" _slot=4 _bus=0 _maxslots=31 _func=0 _devices="" _taplist=""
vm::bhyve_device_networking
[ -z "${_taplist}" ]
case "${_devices}" in *"0:4:0,virtio-net,slirp,open,hostfwd=${normalized},mac=58:9c:fc:00:01:02"*) ;; *) exit 1 ;; esac

# A stale neighbor entry from a previous bridged configuration must not
# become a reachable address. Ansible receives the local forwarded port.
vm::running_load(){ VM_RUN_BHYVE="123 ${guest}"; VM_RUN_LOAD=""; }
rows=$(set +e; core::list -J -a)
printf '%s\n' "${rows}" | grep -q '"IP":"-","IP_SOURCE":"SLIRP forwarding"'
printf '%s\n' "${rows}" | grep -q '"SSH_HOST":"127.0.0.1","SSH_PORT":"2222"'
inventory=$(set +e; network::inventory --host "${guest}")
printf '%s\n' "${inventory}" | grep -q '"ansible_host":"127.0.0.1","ansible_port":2222'

# Reject a second NIC using an overlapping host listener.
VM_CONFIG="${VM_CONFIG}
network1_type=virtio-net
network1_backend=slirp
network1_slirp_hostfwd=tcp:0.0.0.0:2222-:22"
if vm::validate_networks 2>/dev/null; then echo "FAIL: cross-NIC port collision accepted" >&2; exit 1; fi

# A partially populated AHCI controller on the second PCI bus must retain
# its bus number, and bus/slot/function collisions must fail preflight.
VM_CONFIG='ahci_device_limit=8'
i=0
while [ "${i}" -lt 28 ]; do
    VM_CONFIG="${VM_CONFIG}
disk${i}_name=disk${i}.img
disk${i}_type=virtio-blk"
    i=$((i + 1))
done
VM_CONFIG="${VM_CONFIG}
disk28_name=disk28.img
disk28_type=ahci-hd"
_slot=4 _bus=0 _maxslots=31 _func=0 _devices="-s 0,hostbridge -s 31,lpc" _firmware=yes
# vm::bhyve_device_disks tolerates optional unset config values.
set +e
vm::bhyve_device_disks
set -e
[ "$(vm::pci_layout "${_devices}")" = 1 ]
case "${_devices}" in *'-s 1:1:0,ahci,hd:'*) ;; *) echo "FAIL: AHCI controller lost its bus" >&2; exit 1 ;; esac
if vm::pci_layout '-s 0,hostbridge -s 0:0:0,passthru,1/0/0' 2>/dev/null; then exit 1; fi
if vm::pci_layout '-s 1:5:8,virtio-net,tap0' 2>/dev/null; then exit 1; fi

# Verify the JSON infrastructure lists, including a dual-stack switch.
(
    LIB="$(pwd)/lib"
    . ./lib/vm-switch
    VM_CORE_CONFIG='switch_list=dual
type_dual=standard
addr_dual=192.0.2.1/24
addr6_dual=2001:db8::1/64
private_dual=no'
    switch::find(){ setvar "$1" vm0; }
    switch::list -J | grep -q '"ADDRESS":"192.0.2.1/24,2001:db8::1/64"'
    VM_DATASTORE_LIST=default
    datastore::list -J | grep -q '"NAME":"default"'
)
echo "native: ok"
