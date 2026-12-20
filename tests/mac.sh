#!/bin/bash
# A guest with no networkN_mac keeps that choice across start.
# vm create still writes the address. Provision must not put it back.
# Run from the repository root:
#   bash tests/mac.sh

set -eo pipefail

cd "$(dirname "$0")/.."

ROOT=$(mktemp -d)
trap 'rm -rf "$ROOT"' EXIT

LIB="$(pwd)/lib"
VM_DS_PATH="${ROOT}/ds"
_name="box"

setvar() { eval "$1=\"\$2\""; }
util::warn() { printf 'warn %s\n' "$*" >> "${ROOT}/log"; }
util::log() { printf 'log %s\n' "$*" >> "${ROOT}/log"; }
util::err() { printf 'err %s\n' "$*" >> "${ROOT}/log"; exit 1; }
vm::generate_static_mac() { echo "generate" >> "${ROOT}/log"; return 1; }
config::set() { printf 'set %s\n' "$*" >> "${ROOT}/log"; return 1; }

# shellcheck disable=SC1091
. ./lib/vm-util
# shellcheck disable=SC1091
. ./lib/vm-config

fail() {
    echo "FAIL: $*" >&2
    exit 1
}

eq() {
    local _got="$1" _want="$2" _msg="$3"
    [ "${_got}" = "${_want}" ] || fail "${_msg}: got '${_got}', want '${_want}'"
}

# The switch backends use a FreeBSD empty function body that bash rejects.
# This test only needs switch::provision from that file.
sed -n '/^switch::provision()/,/^}/p' lib/vm-switch > "${ROOT}/provision.sh"
# shellcheck disable=SC1091
. "${ROOT}/provision.sh"

if awk '/^switch::provision\(\)/,/^}/' lib/vm-switch | grep -v '^[[:space:]]*#' | grep -q 'generate_static_mac'; then
    fail "provision still writes a mac"
fi

# Do not create a real tap. Report the mac provision was given.
switch::type() { [ -n "$2" ] || return 1; setvar "$1" "standard"; return 0; }
switch::standard::provision() {
    if [ -n "${_mac}" ]; then
        printf 'mac %s\n' "${_mac}" >> "${ROOT}/log"
    else
        printf 'nomac\n' >> "${ROOT}/log"
    fi
    [ -z "${FAIL_PROVISION}" ]
}

mkdir -p "${VM_DS_PATH}/${_name}"
VM_CORE_CONFIG="type_public=standard"

load_guest() {
    cat > "${VM_DS_PATH}/${_name}/${_name}.conf"
    config::load "${VM_DS_PATH}/${_name}/${_name}.conf"
}

provision() {
    : > "${ROOT}/log"
    _num=0
    _name="box"
    _mac=""
    _switch=""
    _devices=""
    switch::provision
}

# The mac key was removed. Start must not write it back.
load_guest << 'EOF'
network0_type=virtio-net
network0_switch=public
EOF
cp "${VM_DS_PATH}/${_name}/${_name}.conf" "${ROOT}/before"
provision
eq "$(cat "${ROOT}/log")" "nomac" "missing mac"
cmp -s "${ROOT}/before" "${VM_DS_PATH}/${_name}/${_name}.conf" || fail "guest conf was rewritten"

# A mac that create already stored is still passed to bhyve.
load_guest << 'EOF'
network0_type=virtio-net
network0_switch=public
network0_mac=58:9c:fc:aa:bb:cc
EOF
provision
eq "$(cat "${ROOT}/log")" "mac 58:9c:fc:aa:bb:cc" "stored mac"

load_guest << 'EOF'
network0_type=virtio-net
network0_device=tap9
EOF
provision
eq "$(cat "${ROOT}/log")" "nomac" "custom TAP without a switch"
if FAIL_PROVISION=1 provision; then fail "failed TAP setup reported success"; fi

echo "mac: ok"
