#!/bin/bash
# Verify the CLI and cleanup paths with a private, simulated ZFS tree.
set -eo pipefail
cd "$(dirname "$0")/.."
setvar(){ printf -v "$1" '%s' "$2"; }
for lib in util config cmd help datastore run device profile zfs; do . "./lib/vm-${lib}"; done
fixture=$(mktemp -d)
trap 'rm -rf "${fixture}"' EXIT
VM_TEST_ROOT="${fixture}"
vm_dir="${fixture}/guests"
VM_DATASTORE_LIST=default
VM_ZFS=1
VM_ZFS_DATASET=pool/vms
source_vm="${vm_dir}/guest"
point="${source_vm}/.zfs/snapshot/base"
mkdir -p "${point}" "${fixture}/vmm"
cat > "${source_vm}/guest.conf" <<'EOF'
loader=uefi
disk0_name=disk0.img
disk1_name=disk1
disk1_dev=sparse-zvol
network0_type=virtio-net
network0_mac=58:9c:fc:00:00:01
uuid=original
EOF
printf 'old\n' > "${source_vm}/disk0.img"
fail(){ echo "FAIL: $*" >&2; exit 1; }
reject(){
    if ( cmd::parse snapshot "$@" ) > "${fixture}/err" 2>&1; then fail "accepted $*"; fi
    [ ! -e "${fixture}/hold" ] || fail "hold leaked after $*"
}
uuidgen(){ echo fresh-uuid; }
vm::new_mac(){ echo 58:9c:fc:00:00:02; }
util::log(){ :; }
config::set(){
    local file="${vm_dir}/$1/$1.conf"
    sed "/^$2=/d" "${file}" > "${file}.new"
    echo "$2=$3" >> "${file}.new"
    mv "${file}.new" "${file}"
}
zfs(){
    local dest
    case "$*" in
        'list -H -r -t filesystem,volume -o name pool/vms/guest')
            printf 'pool/vms/guest\npool/vms/guest/disk1\n' ;;
        'snapshot -r -o org.vm-bhyve:recovery='*)
            printf '%s\n' "${4#*=}" > "${fixture}/${5##*@}.record"
            cp "${source_vm}/guest.conf" "${source_vm}/disk0.img" "${source_vm}/.zfs/snapshot/${5##*@}/" ;;
        'get -H -s local -o value org.vm-bhyve:recovery '*)
            cat "${fixture}/${8##*@}.record" ;;
        'list -H -p -r -t snapshot -o name,createtxg pool/vms/guest')
            cat "${fixture}/rows" ;;
        'get -H -o value type pool/vms/guest/disk1') echo volume ;;
        'list -H pool/vms/'*) [ "$3" = pool/vms/existing ] ;;
        'hold -r '*) echo "$3 $4" > "${fixture}/hold" ;;
        'release -r '*)
            [ "$(cat "${fixture}/hold")" = "$3 $4" ] || return 1
            rm "${fixture}/hold" ;;
        'clone pool/vms/guest@base pool/vms/'*)
            [ -e "${fixture}/hold" ] || return 1
            dest="${vm_dir}/${3##*/}"
            mkdir "${dest}" && cp -RP "${point}/." "${dest}/" ;;
        'clone pool/vms/guest/disk1@base pool/vms/'*)
            [ -z "${FAIL_CHILD}" ] || return 1
            touch "${vm_dir}/${3#pool/vms/}" ;;
        'destroy -r pool/vms/retry') rm -rf "${vm_dir}/retry" ;;
        *) echo "unexpected zfs $*" >> "${fixture}/unexpected"; return 1 ;;
    esac
}

reject restore guest recovered
reject restore guest@base
reject restore guest@base ../bad
reject verify guest@base@other
reject verify guest@base extra
mkdir "${source_vm}/.vm-migration"
reject create guest@base
grep -q 'pending migration' "${fixture}/err"
rmdir "${source_vm}/.vm-migration"
touch "${source_vm}/guest.save"
reject create guest@base
rm "${source_vm}/guest.save"
touch "${fixture}/vmm/guest"
reject create guest@base
[ ! -f "${fixture}/base.record" ] || fail "captured active guest"
mkdir "${source_vm}/.zfs/snapshot/live"
cmd::parse snapshot create -f guest@live || fail 'forced checkpoint'
grep -qx forced "${fixture}/live.record"
reject verify guest@live
rm "${fixture}/vmm/guest"
cmd::parse snapshot create guest@base
grep -q '^stopped-v1-' "${fixture}/base.record"
printf 'new\n' > "${source_vm}/disk0.img"
echo 'disk2_name=later' >> "${source_vm}/guest.conf"

printf 'pool/vms/guest@base\t50\n' > "${fixture}/rows"
reject restore guest@base missing
grep -q 'missing or changed' "${fixture}/err"
printf 'pool/vms/guest/disk1@base\t99\n' >> "${fixture}/rows"
reject restore guest@base mixed
grep -q 'multiple ZFS transactions' "${fixture}/err"
# A later child and an unrelated snapshot must not be cloned.
printf 'pool/vms/guest/disk1@base\t50\npool/vms/guest@base\t50\npool/vms/guest/later@next\t99\n' > "${fixture}/rows"
cmd::parse snapshot verify guest@base
mkdir "${source_vm}/.vm-migration"
reject restore guest@base pending
for op in 'clone guest@base pending' 'rollback guest@base'; do
    if ( cmd::parse ${op} ) > "${fixture}/err" 2>&1; then fail "ignored pending migration for ${op}"; fi
    grep -q 'pending migration' "${fixture}/err"
done
rmdir "${source_vm}/.vm-migration"
mkdir "${point}/.vm-migration"
reject restore guest@base pending
grep -q 'pending migration' "${fixture}/err"
rmdir "${point}/.vm-migration"
reject restore guest@base guest
reject restore guest@base existing
touch "${fixture}/vmm/active"
reject restore guest@base active
touch "${point}/guest.save"
reject verify guest@base
rm "${point}/guest.save"
mv "${point}/disk0.img" "${fixture}/disk"
reject verify guest@base
ln -s "${fixture}/disk" "${point}/disk0.img"
reject verify guest@base
rm "${point}/disk0.img"
mv "${fixture}/disk" "${point}/disk0.img"
cp "${point}/guest.conf" "${fixture}/captured"
for dev in custom iscsi 9p; do
    echo "disk0_dev=${dev}" >> "${point}/guest.conf"
    reject restore guest@base external
    grep -q "uses ${dev} backing" "${fixture}/err"
    cp "${fixture}/captured" "${point}/guest.conf"
done
FAIL_CHILD=yes reject restore guest@base retry
[ ! -e "${vm_dir}/retry" ] || fail 'partial clone left behind'
cmd::parse snapshot restore guest@base recovered
[ ! -e "${fixture}/hold" ] || fail 'hold leaked after restore'
test -f "${vm_dir}/recovered/disk1"
test "$(cat "${vm_dir}/recovered/disk0.img")" = old
test "$(cat "${source_vm}/disk0.img")" = new
grep -qx uuid=fresh-uuid "${vm_dir}/recovered/recovered.conf"
grep -qx network0_mac=58:9c:fc:00:00:02 "${vm_dir}/recovered/recovered.conf"
grep -qx uuid=original "${source_vm}/guest.conf"
if [ -e "${fixture}/unexpected" ]; then cat "${fixture}/unexpected" >&2; exit 1; fi
echo "snapshots: ok"
