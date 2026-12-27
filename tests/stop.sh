#!/bin/bash
# Native desktop stop validation, force fallback and confirm EOF handling.
set -eo pipefail
cd "$(dirname "$0")/.."
ROOT=$(mktemp -d)
trap 'rm -rf "${ROOT}"' EXIT

fail() { echo "FAIL: $*" >&2; exit 1; }

# shellcheck disable=SC1091
. ./lib/vm-util
# shellcheck disable=SC1091
. ./lib/vm-native

# Confirmation must terminate on EOF without input, accept a final partial
# answer, and keep prompting after invalid input.
if util::confirm "Test" </dev/null >/dev/null 2>&1; then fail "EOF confirmed"; fi
printf 'y' | util::confirm "Test" >/dev/null 2>&1 || fail "partial y rejected"
printf 'yes\n' | util::confirm "Test" >/dev/null 2>&1 || fail "yes rejected"
if printf 'n\n' | util::confirm "Test" >/dev/null 2>&1; then fail "n accepted"; fi
if printf 'maybe' | util::confirm "Test" >/dev/null 2>&1; then fail "invalid input accepted"; fi
printf 'maybe\ny\n' | util::confirm "Test" >/dev/null 2>&1 || fail "retry after invalid input failed"

log() { printf '%s\n' "$*" >> "${ROOT}/log"; }
: > "${ROOT}/log"
datastore::get_guest() { log "datastore $*"; case "$1" in good|live) return 0 ;; *) return 1 ;; esac; }
profile::guard() { log "guard $*"; "$@"; }
core::poweroff() { log "poweroff $*"; return "${POWEROFF_STATUS:-0}"; }
core::stop_one() { log "stop_one $*"; return "${STOP_STATUS:-0}"; }
vm::vmm_exists() { log "vmm $*"; [ "$1" = live ]; }
run_stop() {
    : > "${ROOT}/log"
    native::stop "$@"
}
expect_log() {
    local _expected="$1" _m="$2"
    local _actual
    _actual=$(cat "${ROOT}/log")
    [ "${_actual}" = "${_expected}" ] || fail "${_m}: got '${_actual}'"
}

run_stop good graceful || fail "graceful stop failed"
expect_log "datastore good
guard native::stop_guest good graceful
stop_one good profile" "graceful stop"

# Force only powers off when the VMM exists; otherwise use normal stop.
run_stop live force || fail "force stop failed"
expect_log "datastore live
guard native::stop_guest live force
vmm live
poweroff -f live" "force stop with VMM"

run_stop good force || fail "force stop without VMM failed"
expect_log "datastore good
guard native::stop_guest good force
vmm good
stop_one good profile" "force stop without VMM"

# Validation failures must not enter the profile lock or stop anything.
for args in "good" "good auto" "good graceful extra" "-bad graceful" "single graceful" "gone graceful"; do
    : > "${ROOT}/log"
    # shellcheck disable=SC2086
    if run_stop ${args} 2>/dev/null; then fail "invalid stop accepted: ${args}"; fi
    grep -q '^guard ' "${ROOT}/log" && fail "guard entered for invalid stop: ${args}"
done
: > "${ROOT}/log"
if run_stop good auto 2>/dev/null; then fail "invalid mode accepted"; fi
grep -q '^stop_one \|^poweroff ' "${ROOT}/log" && fail "invalid mode stopped a guest"

run_stop live force || fail "dispatch setup failed"
: > "${ROOT}/log"
native::dispatch stop live force || fail "dispatch stop failed"
expect_log "datastore live
guard native::stop_guest live force
vmm live
poweroff -f live" "dispatch stop"

echo "stop: ok"
