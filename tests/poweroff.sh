#!/bin/bash
# vm poweroff must destroy a guest that is still inside bhyveload.
# Run from the repository root:
#   bash tests/poweroff.sh

set -eo pipefail

cd "$(dirname "$0")/.."

ROOT=$(mktemp -d)
trap 'rm -rf "$ROOT"' EXIT

setvar() { eval "$1=\"\$2\""; }
help::show() { echo "help: $*" >&2; return 1; }

# shellcheck disable=SC1091
. ./lib/vm-util
# shellcheck disable=SC1091
. ./lib/vm-cmd
# shellcheck disable=SC1091
. ./lib/vm-core
. ./lib/vm-run
. ./lib/vm-native
. ./lib/vm-device

# Loaded after the libraries so the real confirm cannot block the test.
util::confirm() { echo "confirm $*" >> "${ROOT}/cmds"; return 1; }

fail() {
    echo "FAIL: $*" >&2
    exit 1
}

eq() {
    local _got="$1" _want="$2" _msg="$3"
    [ "${_got}" = "${_want}" ] || fail "${_msg}: got '${_got}', want '${_want}'"
}

# The real util::err exits. Keep that.
# Record the commands poweroff runs. Production has no set -e and no pipefail.
pgrep() {
    printf 'pgrep %s\n' "$*" >> "${ROOT}/cmds"
    case "$1" in
        -fx)
            [ -n "${BHYVE_PID}" ] && printf '%s\n' "${BHYVE_PID}"
            ;;
        -fl)
            [ -n "${LOAD_LINE}" ] && printf '%s\n' "${LOAD_LINE}"
            ;;
    esac
    return 0
}

bhyvectl() {
    printf 'bhyvectl %s\n' "$*" >> "${ROOT}/cmds"
    return "${BHYVECTL_STATUS:-0}"
}

kill() {
    printf 'kill %s\n' "$*" >> "${ROOT}/cmds"
    return "${KILL_STATUS:-0}"
}

VM_TEST_ROOT="${ROOT}"
VM_DS_PATH="${ROOT}"
mkdir -p "${ROOT}/vmm" "${ROOT}/win"
touch "${ROOT}/vmm/win"
datastore::get_guest() { [ "$1" = win ]; }

# A real discard must return to its caller and keep option state local.
touch "${ROOT}/win/win.save"
(
    core::discard -f win || fail "discard failed"
    [ -z "${VM_OPT_FOREGROUND}" ] || fail "discard leaked foreground option"
    [ ! -e "${ROOT}/win/win.save" ] || fail "saved state was not discarded"
    touch "${ROOT}/discard-returned"
)
[ -f "${ROOT}/discard-returned" ] || fail "discard exited its caller"

core::discard_state() {
    printf 'discard-state %s\n' "$*" >> "${ROOT}/cmds"
    return "${DISCARD_STATUS:-0}"
}

# Production vm does not use set -e. cmd::parse_args returns the shift
# count, and a non-zero count is success. Turn set -e off for the call.
run_poweroff() {
    local _st
    : > "${ROOT}/cmds"
    OPTIND=1
    VM_OPT_FORCE=
    set +e
    core::poweroff -f win
    _st=$?
    set -e
    [ "${_st}" -eq 0 ] || fail "poweroff exited ${_st}"
}

# Bootloader only. force-poweroff would fail here and skip destroy.
BHYVE_PID=
LOAD_LINE="4242 bhyveload -m 2G win"
run_poweroff
eq "$(cat "${ROOT}/cmds")" "pgrep -fx bhyve: win
pgrep -fl grub-bhyve|bhyveload
kill 4242
bhyvectl --destroy --vm=win
discard-state win force" "bootloader poweroff"

# A running bhyve process still takes force-poweroff.
# The loader line is present so the pipeline succeeds under pipefail.
# The bhyve pid means that loader is not killed.
BHYVE_PID=99
LOAD_LINE="4242 bhyveload -m 2G win"
run_poweroff
eq "$(cat "${ROOT}/cmds")" "pgrep -fx bhyve: win
pgrep -fl grub-bhyve|bhyveload
bhyvectl --force-poweroff --vm=win
bhyvectl --destroy --vm=win
discard-state win force" "bhyve poweroff"

# Force poweroff must propagate failed bootloader termination, failed
# VMM destruction and saved-state cleanup.
BHYVE_PID=
KILL_STATUS=1
if core::poweroff -f win; then
    fail "failed loader kill was reported as success"
fi
unset KILL_STATUS
BHYVECTL_STATUS=1
if core::poweroff -f win; then
    fail "failed destroy was reported as success"
fi
unset BHYVECTL_STATUS
DISCARD_STATUS=1
if core::poweroff -f win; then
    fail "failed discard was reported as success"
fi
unset DISCARD_STATUS

# No vmm device. set +e so the shift count from parse_args is not a failure.
rm -f "${ROOT}/vmm/win"
set +e
( OPTIND=1; VM_OPT_FORCE=; set +e; core::poweroff -f win ) >"${ROOT}/out" 2>"${ROOT}/err"
_st=$?
set -e
[ "${_st}" -ne 0 ] || fail "missing vmm should fail"
grep -q "doesn't appear to be a running" "${ROOT}/err" || fail "missing vmm message"

# The suspend bootloader branch used a misspelled variable and never ran.
if grep -n '_loadpind' lib/vm-core >/dev/null; then
    fail "suspend still reads _loadpind"
fi
grep -n 'elif \[ -n "${_loadpid}" \]' lib/vm-core >/dev/null || fail "suspend bootloader branch missing"

echo "poweroff: ok"
