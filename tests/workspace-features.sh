#!/bin/bash
# Linux/FreeBSD fixtures for interactions that must never touch host jails,
# real storage pools or a remote NAS during the ordinary test suite.
set -eo pipefail
cd "$(dirname "$0")/.."
setvar() { eval "$1=\"\$2\""; }
for lib in util config cmd datastore core run native device profile zfs jail network-info backup doctor slirp; do . "./lib/vm-${lib}"; done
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
        list)
            case "$*" in *filesystem,volume*) printf 'pool/vms/guest\tfilesystem\n' ;; *) cat "${fixture}/snapshots" ;; esac ;;
        destroy)
            printf '%s\n' "$*" >> "${fixture}/zfs.log"
            case "$*" in *auto-held*) return 1 ;; esac ;;
        send) printf '%s\n' "$*" >> "${fixture}/zfs.log"; printf 'stream data'; [ -z "${FAIL_SEND}" ] ;;
        hold|release) printf '%s\n' "$*" >> "${fixture}/zfs.log" ;;
        get)
            case "$*" in
                *'name,value origin'*)
                    if [ -n "${EXTERNAL_ORIGIN}" ]; then printf 'pool/vms/guest\tpool/images/base@seed\n'; else printf 'pool/vms/guest\t-\n'; fi ;;
                *) printf '987654\n' ;;
            esac ;;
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
        *'zfs get'*)
            if [ -n "${EXTERNAL_ORIGIN}" ] && [ ! -f "${fixture}/independent-received" ]; then return 1; fi
            printf '%s\n' "${REMOTE_GUID:-987654}" ;;
        *'zfs receive'*)
            ( util::lock_fd 9 0 ) 9>>"${fixture}/run/profile.lock" || fail "backup held global lifecycle lock during receive"
            if ( util::lock_fd 4 0 ) 4>>"${fixture}/run/backup/guest-guest.lock"; then fail "backup did not hold guest lock"; fi
            cat > "${fixture}/received"
            if [ -n "${EXTERNAL_ORIGIN}" ]; then touch "${fixture}/independent-received"; fi
            [ -z "${FAIL_RECEIVE}" ] ;;
        *) return 1 ;;
    esac
}
backup::dispatch send -i base guest@next backup@nas pool/replicas/guest >/dev/null
[ "$(cat "${fixture}/received")" = 'stream data' ] || fail "backup stream lost"
if ( REMOTE_GUID=123; backup::dispatch send -i base guest@next backup@nas pool/replicas/guest ) >/dev/null 2>&1; then fail "mismatched remote base accepted"; fi
if ( FAIL_SEND=yes; backup::dispatch send guest@next backup@nas pool/replicas/guest ) >/dev/null 2>&1; then fail "send failure masked"; fi
if ( FAIL_RECEIVE=yes; backup::dispatch send guest@next backup@nas pool/replicas/guest ) >/dev/null 2>&1; then fail "receive failure masked"; fi
mbuffer(){ cat; }
backup::dispatch send -c -l 40M guest@next backup@nas pool/replicas/guest >/dev/null
grep -q 'send -v -R -c pool/vms/guest@next' "${fixture}/zfs.log" || fail "compressed send option lost"
grep -q 'release -r .*pool/vms/guest@next' "${fixture}/zfs.log" || fail "backup hold not released"
( EXTERNAL_ORIGIN=1; backup::dispatch send guest@next backup@nas pool/replicas/guest ) >/dev/null
grep -q 'send -v -p pool/vms/guest@next' "${fixture}/zfs.log" || fail "external clone backup requires independent full stream"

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
switch::id(){ return 1; }
vm::firmware_path(){ printf '%s\n' "${fixture}/firmware.fd"; }
touch "${fixture}/firmware.fd"
report=$(doctor::run -J)
case "${report}" in *'"CHECK":"IOMMU","STATUS":"WARN"'*) ;; *) fail "doctor did not report missing IOMMU" ;; esac
case "${report}" in *'"CHECK":"Datastore","STATUS":"OK"'*) ;; *) fail "doctor missed usable datastore" ;; esac
case "${report}" in *'"CHECK":"Guest guest","STATUS":"OK"'*) ;; *) fail "doctor missed guest configuration" ;; esac
rm "${fixture}/firmware.fd"
report=$(doctor::run -J)
case "${report}" in *'"CHECK":"Guest guest","STATUS":"WARN","DETAILS":"missing firmware'*) ;; *) fail "doctor missed missing guest firmware" ;; esac
echo "workspace-features: ok"
