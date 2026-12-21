#!/bin/bash
# swtpm is started only when a guest asks for it. No FreeBSD host and
# no swtpm binary are required. Run from the repository root:
#   bash tests/tpm.sh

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
# shellcheck disable=SC1091
. ./lib/vm-run
. ./lib/vm-native

fail() {
    echo "FAIL: $*" >&2
    exit 1
}

eq() {
    local _got="$1" _want="$2" _msg="$3"
    [ "${_got}" = "${_want}" ] || fail "${_msg}: got '${_got}', want '${_want}'"
}

VM_TEST_ROOT="${ROOT}"
VM_DS_PATH="${ROOT}/ds"
_name="win"
_loader="uefi"
mkdir -p "${VM_DS_PATH}/${_name}"

load_guest() {
    cat > "${VM_DS_PATH}/${_name}/${_name}.conf"
    config::load "${VM_DS_PATH}/${_name}/${_name}.conf"
}

# Default guests do not grow a TPM argument.
load_guest << 'EOF'
loader=uefi
EOF
_opts="-AHPw"
_tpm_ready=
_tpm_started=
vm::tpm_prepare || fail "tpm default should succeed"
eq "${_opts}" "-AHPw" "default opts"
[ ! -f "${ROOT}/swtpm.log" ] || fail "default should not record swtpm"

# A bad value fails closed.
load_guest << 'EOF'
loader=uefi
tpm=yes
uefi_vars=yes
EOF
_opts="-AHPw"
_tpm_ready=
if vm::tpm_prepare; then
    fail "tpm=yes should fail"
fi

# swtpm needs UEFI variables.
load_guest << 'EOF'
loader=uefi
tpm=swtpm
EOF
_opts="-AHPw"
_tpm_ready=
if vm::tpm_prepare; then
    fail "missing uefi_vars should fail"
fi

# bhyveload cannot take the TPM device.
load_guest << 'EOF'
loader=bhyveload
tpm=swtpm
uefi_vars=yes
EOF
_loader="bhyveload"
_opts="-AHPw"
_tpm_ready=
if vm::tpm_prepare; then
    fail "bhyveload tpm should fail"
fi

# The ready path records one socket argument, and a second call does not repeat it.
load_guest << 'EOF'
loader=uefi
tpm=swtpm
uefi_vars=yes
EOF
_loader="uefi"
_opts="-AHPw"
_tpm_ready=
_tpm_started=
: > "${ROOT}/swtpm.log"
vm::tpm_prepare || fail "swtpm prepare"
vm::tpm_prepare || fail "swtpm prepare again"
eq "${_opts}" "-AHPw -l tpm,swtpm,${VM_DS_PATH}/${_name}/swtpm/tpm.sock" "tpm opts"
eq "$(wc -l < "${ROOT}/swtpm.log" | tr -d ' ')" "1" "swtpm started once"
case "$(cat "${ROOT}/swtpm.log")" in
    *"startup-clear"*) ;;
    *) fail "first start should clear TPM state" ;;
esac

# An existing state file asks swtpm to keep it.
mkdir -p "${VM_DS_PATH}/${_name}/swtpm"
: > "${VM_DS_PATH}/${_name}/swtpm/tpm2-00.permall"
_opts="-AHPw"
_tpm_ready=
_tpm_started=
: > "${ROOT}/swtpm.log"
vm::tpm_prepare || fail "swtpm prepare with state"
case "$(cat "${ROOT}/swtpm.log")" in
    *"startup-state"*) ;;
    *) fail "existing state should use startup-state: $(cat "${ROOT}/swtpm.log")" ;;
esac

vm::tpm_stop || fail "tpm stop"
[ -z "${_tpm_started}" ] || fail "stop should clear the started flag"

echo "tpm: ok"
