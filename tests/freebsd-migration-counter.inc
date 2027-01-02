# SPDX-License-Identifier: BSD-2-Clause
# Sourced in a subshell by freebsd-integration.sh in a disposable lab.
# The 64 KiB test firmware increments a 32-bit counter at GPA 0x8000.
set -e
[ "${pool_created:-no}" = yes ] && [ "${VM_HOST_ARCH}" = amd64 ] &&
    [ -f "${VM_MIGRATION_TEST_ROM}" ] && [ "$(stat -f %z "${VM_MIGRATION_TEST_ROM}")" = 65536 ] ||
    { echo "migration-counter: requires amd64 and a 65536-byte VM_MIGRATION_TEST_ROM" >&2; exit 1; }

counter_guest="counter$$_${fixture##*.}"
counter_source="${fixture}/store/guests/${counter_guest}"
counter_target="${fixture}/store/replicas/${counter_guest}"
counter_probe="${fixture}/store/resumed-ram"
counter_pid=""
counter_started=""
counter_owned=no
counter_socket="/var/run/bhyve/${counter_guest}"
VM_TEST_ROOT="${fixture}/counter-source"
mkdir -p "${VM_TEST_ROOT}/vmm" "${fixture}/counter-peer/vmm"

counter_ctl(){ bhyvectl --vm="${counter_guest}" "$@"; }
counter_read(){ od -An -tu4 -j32768 -N4 "$1" | tr -d ' '; }
counter_cleanup(){
    if [ -n "${counter_pid}" ] && util::process_matches "${counter_pid}" "${counter_started}"; then
        kill -KILL "${counter_pid}" 2>/dev/null || true
        wait "${counter_pid}" 2>/dev/null || true
    fi
    if [ "${counter_owned}" = yes ] && [ -c "/dev/vmm/${counter_guest}" ]; then
        counter_ctl --destroy || echo "migration-counter: check lab VMM ${counter_guest}" >&2
    fi
    if [ "${counter_owned}" = yes ] && [ -S "${counter_socket}" ]; then rm "${counter_socket}"; fi
}
trap counter_cleanup EXIT
trap 'exit 1' HUP INT TERM

counter_boot(){
    local attempt=0 actual log="${VM_TEST_ROOT}/bhyve.log"
    [ -z "${counter_pid}" ] && [ ! -e "/dev/vmm/${counter_guest}" ] &&
        [ ! -e "${counter_socket}" ] && [ ! -L "${counter_socket}" ] || return 1
    bhyve -HP -c 1 -m 64M -s 0,hostbridge -s "2,virtio-blk,${vm_dir}/${counter_guest}/disk.img" \
        -s 31,lpc -l "bootrom,${VM_MIGRATION_TEST_ROM}" \
        "$@" "${counter_guest}" 6>&- 9>&- >"${log}" 2>&1 &
    counter_pid=$!
    counter_started=$(util::process_start "${counter_pid}") || { cat "${log}" >&2; return 1; }
    while [ "${attempt}" -lt 60 ]; do
        actual=$(counter_ctl --get-vm-pid 2>/dev/null | awk '/^vm pid:/ {print $NF}')
        if [ "${actual}" = "${counter_pid}" ]; then
            counter_owned=yes
            touch "${VM_TEST_ROOT}/vmm/${counter_guest}"
            return 0
        fi
        kill -0 "${counter_pid}" 2>/dev/null || break
        sleep 1
        attempt=$((attempt + 1))
    done
    cat "${log}" >&2
    return 1
}

counter_reap(){
    local rc=0
    [ "${counter_owned}" = yes ] || return 1
    wait "${counter_pid}" || rc=$?
    counter_pid=""
    if [ -c "/dev/vmm/${counter_guest}" ]; then counter_ctl --destroy || return 1; fi
    # The suspended bhyve leaves its IPC socket behind. Only unlink our
    # confirmed child's socket once it has exited, before the peer starts.
    if [ -S "${counter_socket}" ]; then rm "${counter_socket}" || return 1; fi
    counter_owned=no
    rm -f "${VM_TEST_ROOT}/vmm/${counter_guest}"
    [ "${rc}" = 5 ] || { echo "migration-counter: expected suspend exit 5, got ${rc}" >&2; return 1; }
}

# Both VMM instances must be children of this shell for wait(1). The
# fixture supplies worker bookkeeping and distinct host registry roots.
profile::guard(){ "$@"; }
util::check_bhyve_suspend(){ return 0; }
vm::local_worker_active(){ device::guest_has_vm "$1"; }
vm::bhyve_pid(){ vm::local_worker_active "$1" && echo "${counter_pid}"; }
device::guest_is_running(){
    if [ "$1" = "${counter_guest}" ] && [ -f "${counter_source}/suspending.lock" ]; then
        counter_reap || exit 1
        rm "${counter_source}/suspending.lock" || exit 1
    fi
    device::guest_has_vm "$1"
}
core::__start(){
    local dir="${counter_target}/.vm-migration"
    [ "$1" = "${counter_guest}" ] && [ "${vm_dir}/$1" = "${counter_target}" ] &&
        [ -f "${counter_source}/.vm-migration/handoff" ] &&
        migration::claim "${dir}" && ! migration::claim "${dir}" &&
        counter_boot -r "${dir}/ram"
}
ssh(){
    local VM_TEST_ROOT="${fixture}/counter-peer" VM_ZFS_DATASET="${pool}/replicas"
    local vm_dir="${fixture}/store/replicas" VM_DS_PATH VM_DS_ZFS_DATASET VM_DS_NAME VM_DS_ZFS
    [ "$1" != -n ] || shift
    [ "$1" = -- ] && [ "$2" = localhost ] || return 1
    shift 2
    case "$1" in
        zfs) migration_zfs_ssh "${pool}/replicas/${counter_guest}" "$@" ;;
        zpool) "$@" ;;
        vm) shift; cmd::parse "$@" ;;
        *) return 1 ;;
    esac
}

must zfs create -o compression=lz4 "${pool}/guests/${counter_guest}"
printf '%s\n' loader=uefi cpu=1 memory=64M disk0_type=virtio-blk disk0_name=disk.img > "${counter_source}/${counter_guest}.conf"
printf 'counter fixture\n' > "${counter_source}/disk.img"
truncate -s 8M "${counter_source}/disk.img"
must counter_boot
sleep 2
must cmd::parse migrate -Clp "${counter_guest}" localhost
must cmd::parse migrate -Cl "${counter_guest}" localhost
test -f "${counter_source}/.vm-migration/confirmed"
test ! -e "${counter_target}/.vm-migration"
cmp "${counter_source}/disk.img" "${counter_target}/disk.img"
counter_id=$(device::file_get "${counter_source}/.vm-migration/complete" attempt)
first=$(counter_read "${counter_target}/.zfs/snapshot/${counter_id}-s1/.vm-migration/ram")
last=$(counter_read "${counter_source}/.vm-migration/ram")
sleep 1
must counter_ctl --precopy="${counter_probe}"
after=$(counter_read "${counter_probe}")
echo "migration-counter: seed=${first} suspended=${last} resumed=${after}"
must counter_ctl --suspend-delta="${counter_probe}"
VM_TEST_ROOT="${fixture}/counter-peer"
must counter_reap
test "${first}" -gt 0
test "${last}" -gt "${first}"
test "${after}" -gt "$((last + 1))"
echo "migration-counter: ok"
