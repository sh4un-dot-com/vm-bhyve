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
. ./lib/vm-device
. ./lib/vm-core
. ./lib/vm-profile
. ./lib/vm-network-info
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
echo "native: ok"
