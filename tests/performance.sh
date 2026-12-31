#!/bin/bash
# Exercise performance planning, launch admission and reporting without
# taking CPU/PCI ownership, opening guest disks or running a network test.
set -eo pipefail
cd "$(dirname "$0")/.."
setvar() { eval "$1=\"\$2\""; }
for lib in util config cmd datastore core run native device profile perf metrics rctl network-info os; do . "./lib/vm-${lib}"; done
fixture=$(mktemp -d)
trap 'rm -rf "$fixture"' EXIT
VM_TEST_ROOT="$fixture"
vm_dir="${fixture}/vm"
VM_DATASTORE_LIST=default
VM_HOST_ARCH=amd64
mkdir -p "${vm_dir}/.config/profiles" "${fixture}/vmm"
fail(){ echo "FAIL: $*" >&2; exit 1; }
eq(){ [ "$1" = "$2" ] || fail "$3 (got $1, expected $2)"; }
vm::running_load(){ VM_RUN_BHYVE=; VM_RUN_LOAD=; }
util::check_bhyve_suspend(){ return 1; }
sysctl(){
    case "$*" in
        *kern.sched.topology_spec*) cat "${fixture}/topology" ;;
        *hw.physmem*) echo 17179869184 ;;
        *hw.ncpu*) echo 12 ;;
        *vm.stats.vm.v_wire_count*) echo 1024 ;;
        *vm.stats.vm.v_page_size*) echo 4096 ;;
        *) return 1 ;;
    esac
}
cpuset(){ echo 'pid 1 mask: 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11'; }
{
    echo '<groups>'
    echo '<group level="1" cache-level="3">'
    echo '<cpu count="12" mask="fff">0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11</cpu>'
    echo '<children>'
    for cpu in 0 1 2 3 4 5; do
        echo '<group level="2" cache-level="2">'
        printf '<cpu count="2" mask="0">%s, %s</cpu>\n' "$cpu" "$((cpu + 6))"
        echo '<flags><flag name="THREAD">THREAD group</flag><flag name="SMT">SMT group</flag></flags>'
        echo '</group>'
    done
    echo '</children>'
    echo '</group>'
    echo '</groups>'
} > "${fixture}/topology"
eq "$(perf::topology | tr '\n' ' ')" '0,6 1,7 2,8 3,9 4,10 5,11 ' 'physical sibling groups'
eq "$(perf::pin_options 1,2 2 "$(perf::topology)")" '-p 0:1 -p 1:2' 'bhyve affinity syntax'
domains=$(printf '0 0,1,2,6,7,8\n1 3,4,5,9,10,11\n')
numa_plan=$(perf::allocate "$(perf::topology)" "" 'game 4' 1 0 "${domains}")
eq "$(perf::common_domain "${numa_plan#* }" "${domains}")" 0 'single-domain allocation'
(
    groups=$(perf::topology)
    sysctl(){
        case "$*" in
            '-n vm.ndomains') echo 2 ;;
            *vm.domain.0.stats.free_count*) printf '4096\n1024\n512\n256\n' ;;
            *vm.domain.1.stats.free_count*) printf '4096\n2048\n512\n256\n' ;;
            *) return 1 ;;
        esac
    }
    cpuset(){ case "$3" in 0) echo 'domain 0 mask: 0,1,2,6,7,8' ;; 1) echo 'domain 1 mask: 3,4,5,9,10,11' ;; esac; }
    domains=$(perf::domains)
    eq "${domains}" "$(printf '0 0,1,2,6,7,8 5242880\n1 3,4,5,9,10,11 9437184')" 'per-domain headroom'
    plan=$(perf::allocate "${groups}" "" "$(printf 'game 2 6291456\ndev 2 2097152')" 1 0 "${domains}")
    eq "${plan}" "$(printf 'game 3,4\ndev 1,2')" 'debit memory when planning successive guests'
    plan=$(perf::allocate "${groups}" "3" "game 5 123" 1 0 "${domains}")
    if perf::common_domain "${plan#* }" "${domains}"; then fail 'split guest received a domain'; fi
    plan=$(perf::allocate "${groups}" "" 'game 2 123' 1 0 "$(printf '%s\n' "${domains}" | sed 's/5242880/-/')")
    eq "${plan}" 'game 1,2' 'missing counters retain topology order'
)
if perf::pin_options 1,1 2 "$(perf::topology)" >/dev/null; then fail 'duplicate pins permitted'; fi
if perf::pin_options 99 1 "$(perf::topology)" >/dev/null; then fail 'unavailable host CPU permitted'; fi
for guest in game render background legacy; do
    mkdir -p "${vm_dir}/${guest}"
    printf 'loader="uefi"\ncpu="2"\nmemory="2G"\n# preserve this comment\n' > "${vm_dir}/${guest}/${guest}.conf"
done
cat >> "${vm_dir}/background/background.conf" <<'CONF'
priority=3
limit_rbps=10M
CONF
cat > "${vm_dir}/.config/profiles/gaming.conf" <<'CONF'
start="game render"
stop="legacy"
snapshot=no
perf_reserve_cores=1
perf_reserve_memory=2G
perf_background="background"
perf_background_cores=1
perf_background_cpu=100
perf_background_writebps=20M
CONF
plan=$(perf::plan -T gaming)
if printf '%s\n' "${plan}" | awk -F '\t' '$4=="Blocked" {bad=1} END {exit !bad}'; then fail "plan blocked: ${plan}"; fi
printf '%s\n' "${plan}" | awk -F '\t' '$2=="cpu_affinity" && $3!="" {n=split($3,a,","); for(i=1;i<=n;i++) {c=a[i]%6; if(c==0||c==5||owner[c]!=""&&owner[c]!=$1) bad=1; owner[c]=$1}; guests++} $1=="background" && $2=="cpu_pool" && $3=="5,11" {bg=1} END {exit !(guests==2&&bg&&!bad)}' || fail "nonexclusive allocation: ${plan}"
[ ! -e "${vm_dir}/game/game.conf.perf-new" ] || fail 'preview changed config'
perf::dispatch apply gaming >/dev/null
config::load "${vm_dir}/game/game.conf"
config::get pins cpu_affinity
config::get wired wired_memory
eq "$wired" yes 'wired memory'
[ -n "$pins" ] || fail 'affinity was not persisted'
grep -q '# preserve this comment' "${vm_dir}/game/game.conf" || fail 'unrelated comment lost'
config::load "${vm_dir}/background/background.conf"
config::get pool cpu_pool
eq "$pool" '5,11' 'whole-process background pool'
rctl::configured_value effective priority
eq "$effective" 10 'generated priority override'
rctl::configured_value effective limit_rbps
eq "$effective" 10M 'preserved explicit limit'
rctl::configured_value effective limit_wbps
eq "$effective" 20M 'generated I/O cap'
config::load "${vm_dir}/game/game.conf"
perf::validate_guest game
claim=$(device::locked perf::claim_locked game)
eq "$claim" "$(perf::pin_options "$pins" 2 "$(perf::topology)")" 'worker uses planned pins'
eq "$(perf::record game)" "$pins" 'live allocation record'
touch "${fixture}/vmm/game"
printf 'cpu_affinity=%s\n' "${pins}" >> "${vm_dir}/legacy/legacy.conf"
config::load "${vm_dir}/legacy/legacy.conf"
if perf::validate_guest legacy 2>/dev/null; then fail 'overlapping active CPU group accepted'; fi
config::load "${vm_dir}/background/background.conf"
perf::validate_guest background
rm -f "${fixture}/vmm/game"
# Unknown raw pin syntax and impossible memory reservations block tuning.
printf 'bhyve_options="-p 0:1"\n' >> "${vm_dir}/game/game.conf"
if ! perf::plan -T gaming | awk -F '\t' '$4=="Blocked" {found=1} END {exit !found}'; then fail 'manual affinity was overwritten'; fi
sed '/^bhyve_options=/d' "${vm_dir}/game/game.conf" > "${fixture}/config"
mv "${fixture}/config" "${vm_dir}/game/game.conf"
cat > "${vm_dir}/.config/profiles/too-big.conf" <<'CONF'
start=game
perf_reserve_memory=32G
CONF
if perf::dispatch apply too-big >/dev/null 2>&1; then fail 'impossible memory reserve applied'; fi
# Exercise the real passive sampling path with deterministic process and
# counter data rather than accessing a running bhyve or GPU.
(
    sleep(){ :; }
    timeout(){ return 1; }
    vm::bhyve_pid(){ printf '123\n'; }
    perf::tap_counters(){ :; }
    ps(){
        case "$*" in *pcpu=*) printf '25.0 2048\n' ;; *) command ps "$@" ;; esac
    }
    perf::sysctl(){
        case "$1" in
            kern.cp_time)
                if [ -f "${fixture}/cpu-counter" ]; then printf '20 0 20 0 160\n'; else touch "${fixture}/cpu-counter"; printf '10 0 10 0 80\n'; fi ;;
            hw.physmem) printf '17179869184\n' ;;
            vm.stats.vm.v_page_size) printf '4096\n' ;;
            vm.stats.vm.v_*_count) printf '1024\n' ;;
            *) : ;;
        esac
    }
    metrics=$(perf::sample -T game)
    printf '%s\n' "${metrics}" | awk -F '\t' '$1=="Host_CPU" && $2=="20.00" {host=1} $1=="Guest_CPU" && $2=="25.0" {guest=1} $1=="Guest_RSS" && $2==2097152 {rss=1} END {exit !(host&&guest&&rss)}' || fail "incorrect passive metrics: ${metrics}"
)
# Check report percentiles and zero baselines without sleeping or probing a real host.
perf::sample(){
    util::tsv_row METRIC VALUE UNIT SOURCE
    util::tsv_row Guest_CPU "${sample_value:-10}" percent fixture
    util::tsv_row Guest_RSS 1024 bytes fixture
    util::tsv_row NoData - bytes fixture
}
perf::benchmark -J -n 2 -s baseline game > "${fixture}/baseline.json"
sample_value=20
perf::benchmark -J -n 2 -s latest game > "${fixture}/latest.json"
perf::compare -J game | grep -q '"DELTA_PERCENT":"+100.00"' || fail 'benchmark comparison'
# A streaming status snapshot must remain one valid JSON object per line.
VM_NEIGHBORS=""
profile::status(){ printf '[{"PROFILE":"-","STATE":"Inactive"}]\n'; }
core::watch -n 1 > "${fixture}/watch"
[ "$(wc -l < "${fixture}/watch" | tr -d ' ')" = 1 ] || fail 'watch emitted multiple lines per snapshot'
grep -q '"guests":\[' "${fixture}/watch" || fail 'watch missing guest rows'
grep -q '"profiles":\[{' "${fixture}/watch" || fail 'watch missing workspace rules'
grep -q '"REVISION":' "${fixture}/watch" || fail 'watch missing profile revision'
# Client pipe closure is how the unprivileged Plasma watcher stops the
# privileged helper; verify the portable implementation also exits.
watch_helper="${LIB:-$(pwd)}/vm-waitchange"
if [ ! -x "${watch_helper}" ]; then
    watch_helper="${fixture}/vm-waitchange"
    cc -Wall -Wextra -Werror -o "${watch_helper}" src/vm-waitchange.c
fi
if "${watch_helper}" 5 -q </dev/null; then fail 'watch did not detect closed input'; else [ "$?" = 2 ] || fail 'unexpected watch exit status'; fi
# Datastore selection uses explicit speed preference and capacity.
perf::storage(){ printf 'DATASTORE\tTIER\tAVAILABLE_BYTES\tTYPE\tPATH\nslow\tbulk\t99999999999\tZFS\t/slow\nfast\tfast\t4294967296\tZFS\t/fast\n'; }
eq "$(perf::storage_select 2G)" fast 'fast datastore selection'
eq "$(perf::storage_select 8G)" slow 'capacity fallback'
eq "$(perf::zfs_options latency zvol 'sync=always volblocksize=64K')" 'sync=always compression=lz4 volblocksize=16K' 'durability preserved by storage preset'
printf 'disk0_name=disk0.img\ndisk0_size=2G\ndisk1_name=disk1.img\ndisk1_size=1G\n' > "${fixture}/template"
eq "$(perf::template_bytes "${fixture}/template" 4G)" 5368709120 'multi-disk storage requirement'
eq "$(perf::size_bytes 4096)" 4096 'bare disk size in bytes'
VM_CORE_CONFIG='switch_list=fastnet'
switch::check_name(){ [ "$1" = fastnet ]; }
switch::type(){ setvar "$1" vale; }
switch::id(){ setvar "$1" vale0; }
vm::confirm_stopped(){ return 0; }
vm::has_saved_state(){ return 1; }
vm::new_mac(){ echo 58:9c:fc:00:00:12; }
perf::nic_set game add virtio-net fastnet 1500 >/dev/null
config::load "${vm_dir}/game/game.conf"
config::get model network0_type
eq "$model" virtio-net 'staged virtio NIC'
config::get mtu network0_mtu
eq "$mtu" 1500 'persisted network MTU'
if ( perf::nic_set game 0 virtio-net fastnet 9000 ) >/dev/null 2>&1; then fail 'jumbo MTU accepted on unverified VALE fabric'; fi
config::load "${vm_dir}/game/game.conf"
config::get mtu network0_mtu
eq "$mtu" 1500 'invalid MTU did not alter guest configuration'
# Live jail caps replace only the selected resource and recover from a
# rejected rule update, using the same RCTL syntax as bhyve limits.
jail::running(){ [ "$1" = web ]; }
printf 'jail:web:pcpu:deny=100\n' > "${fixture}/jail-rule"
rctl::invoke(){
    case "$1" in
        -r) : > "${fixture}/jail-rule" ;;
        -a) case "$2" in *=50) return 1 ;; esac; printf '%s\n' "$2" > "${fixture}/jail-rule" ;;
        *) cat "${fixture}/jail-rule" ;;
    esac
}
rctl::jail_limit web cpu 200 >/dev/null
eq "$(cat "${fixture}/jail-rule")" 'jail:web:pcpu:deny=200' 'jail CPU limit'
if rctl::jail_limit web cpu 50 >/dev/null 2>&1; then fail 'rejected jail rule succeeded'; fi
eq "$(cat "${fixture}/jail-rule")" 'jail:web:pcpu:deny=200' 'previous jail rule restored'
rctl::jail_limit web cpu off >/dev/null
[ ! -s "${fixture}/jail-rule" ] || fail 'jail cap was not removed'
echo 'performance: ok'
