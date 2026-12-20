#!/bin/bash
# Linux/FreeBSD fixtures for interactions that must never touch host jails,
# real storage pools or a remote NAS during the ordinary test suite.
set -eo pipefail
cd "$(dirname "$0")/.."
setvar() { eval "$1=\"\$2\""; }
for lib in util config cmd datastore core run device profile zfs jail network-info backup doctor; do . "./lib/vm-${lib}"; done
fixture=$(mktemp -d)
trap 'rm -rf "$fixture"' EXIT
VM_TEST_ROOT="${fixture}"
vm_dir="${fixture}/vm"
VM_DATASTORE_LIST=default
VM_ZFS=1
VM_ZFS_DATASET=pool/vms
mkdir -p "${vm_dir}/guest" "${fixture}/jails" "${fixture}/bastille/media"
printf 'loader=uefi\ncpu=2\nmemory=2G\nsnapshot_keep=2\n' > "${vm_dir}/guest/guest.conf"
printf 'web\ndb\n' > "${fixture}/jail-configured"
touch "${fixture}/bastille/media/jail.conf"
printf '10 192.0.2.20 - /jail/web\n' > "${fixture}/jails/web"
fail(){ echo "FAIL: $*" >&2; exit 1; }
rows=$(jail::list -T)
printf '%s\n' "${rows}" | awk -F '\t' '$1=="web" && $3=="Running" {web=1} $1=="db" && $3=="Stopped" {db=1} $1=="media" && $2=="Bastille" {b=1} END {exit !(web&&db&&b)}' || fail "native/Bastille jail listing"
jail::dispatch start media
jail::running media || fail "Bastille jail startup"
jail::dispatch stop media
if jail::running media; then fail "Bastille jail stop"; fi

# Simulate ZFS list/destroy while exercising real retention selection and
# preserving snapshots with holds/dependent clones.
cat > "${fixture}/snapshots" << 'EOF'
pool/vms/guest@manual	10	1024	2048	-	0
pool/vms/guest@auto-old	20	1024	2048	-	0
pool/vms/guest@auto-held	30	1024	2048	-	1
pool/vms/guest@auto-new	40	1024	2048	-	0
pool/vms/guest@backup-important	50	1024	2048	-	0
pool/vms/guest/disk0@auto-new	40	1024	2048	-	0
EOF
zfs(){
    case "$1" in
        list) cat "${fixture}/snapshots" ;;
        destroy)
            printf '%s\n' "$*" >> "${fixture}/zfs.log"
            case "$*" in *auto-held*) return 1 ;; esac ;;
        send) printf 'stream data'; [ -z "${FAIL_SEND}" ] ;;
        get) printf '987654\n' ;;
        *) return 1 ;;
    esac
}
preview=$(zfs::snapshot_retain guest 1)
case "${preview}" in *auto-old*auto-held*) ;; *) fail "retention missed old automatic snapshots" ;; esac
case "${preview}" in *manual*|*backup-important*|*disk0*) fail "retention selected unmanaged or descendant snapshots" ;; esac
[ ! -f "${fixture}/zfs.log" ] || fail "preview changed storage"
if zfs::snapshot_retain -f guest 1 >/dev/null 2>&1; then fail "held snapshot deletion failure hidden"; fi
grep -q 'destroy -r pool/vms/guest@auto-old' "${fixture}/zfs.log" || fail "retention failed to prune old snapshot"
if grep -q 'destroy -r pool/vms/guest@auto-held' "${fixture}/zfs.log"; then fail "held snapshot deletion attempted"; fi

ssh(){
    case "$*" in
        *'zfs get'*) printf '%s\n' "${REMOTE_GUID:-987654}" ;;
        *'zfs receive'*) cat > "${fixture}/received"; [ -z "${FAIL_RECEIVE}" ] ;;
        *) return 1 ;;
    esac
}
backup::dispatch send -i base guest@next backup@nas pool/replicas/guest >/dev/null
[ "$(cat "${fixture}/received")" = 'stream data' ] || fail "backup stream lost"
if ( REMOTE_GUID=123; backup::dispatch send -i base guest@next backup@nas pool/replicas/guest ) >/dev/null 2>&1; then fail "mismatched remote base accepted"; fi
if ( FAIL_SEND=yes; backup::dispatch send guest@next backup@nas pool/replicas/guest ) >/dev/null 2>&1; then fail "send failure masked"; fi
if ( FAIL_RECEIVE=yes; backup::dispatch send guest@next backup@nas pool/replicas/guest ) >/dev/null 2>&1; then fail "receive failure masked"; fi

# Diagnostics must report problems without trying to initialize modules or
# migrate core configuration. Use the fixture datastore and mock probes.
VM_HOST_ARCH=amd64
vm_enable=YES
mkdir -p "${vm_dir}/.config" "${vm_dir}/.templates"
printf 'switch_list="public"\n' > "${vm_dir}/.config/system.conf"
cp "${vm_dir}/guest/guest.conf" "${vm_dir}/.templates/default.conf"
kldstat(){ return 1; }
util::check_bhyve_iommu(){ return 1; }
sysctl(){ case "$*" in *hw.physmem*) echo 8589934592 ;; *net.link.tap.up_on_open*) echo 1 ;; *) return 1 ;; esac; }
report=$(doctor::run -J)
case "${report}" in *'"CHECK":"IOMMU","STATUS":"WARN"'*) ;; *) fail "doctor did not report missing IOMMU" ;; esac
case "${report}" in *'"CHECK":"Datastore","STATUS":"OK"'*) ;; *) fail "doctor missed usable datastore" ;; esac
case "${report}" in *'"CHECK":"Guest guest","STATUS":"OK"'*) ;; *) fail "doctor missed guest configuration" ;; esac
echo "workspace-features: ok"
