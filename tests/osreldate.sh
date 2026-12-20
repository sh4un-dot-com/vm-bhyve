#!/bin/bash
# MidnightBSD uname -K is __MidnightBSD_version, not a FreeBSD osreldate.
# Run from the repository root:
#   bash tests/osreldate.sh

set -eo pipefail

cd "$(dirname "$0")/.."

# shellcheck disable=SC1091
. ./lib/vm-util

fail() {
    echo "FAIL: $*" >&2
    exit 1
}

eq() {
    local _got="$1" _want="$2" _msg="$3"
    [ "${_got}" = "${_want}" ] || fail "${_msg}: got '${_got}', want '${_want}'"
}

# 4.0 and 4.1 follow 13-stable, after the tap merge and before FreeBSD 14.
mbsd=$(util::freebsd_osreldate 401004 MidnightBSD)
eq "${mbsd}" "1302000" "midnightbsd 4.1"
eq "$(util::freebsd_osreldate 400000 MidnightBSD)" "1302000" "midnightbsd 4.0 boundary"
eq "$(util::freebsd_osreldate 300000 MidnightBSD)" "1204000" "midnightbsd 3.x"

# The mapped value keeps tuntap and stays off the FreeBSD 14 and 15 gates.
[ "${mbsd}" -ge 1300029 ] || fail "midnightbsd should load if_tuntap"
[ "${mbsd}" -lt 1400000 ] || fail "midnightbsd must stay below freebsd 14"
[ "${mbsd}" -lt 1500000 ] || fail "midnightbsd must stay off vlanfilter"
[ "${mbsd}" -lt 1501000 ] || fail "midnightbsd must stay off unix rfb"

# FreeBSD values pass through. A missing OS name reads uname -s.
eq "$(util::freebsd_osreldate 1502000 FreeBSD)" "1502000" "freebsd 15.2"
eq "$(util::freebsd_osreldate 1401000 FreeBSD)" "1401000" "freebsd 14.1"
eq "$(util::freebsd_osreldate 1502000)" "1502000" "os from uname"

# Translated VERSION_BSD selects the merged tap module.
# An untranslated MidnightBSD number would also pass this one comparison.
# The gates above are the ones that number gets wrong.
VERSION_BSD=1302000
eq "$(util::tap_module)" "if_tuntap" "translated tap module"
VERSION_BSD=1204000
eq "$(util::tap_module)" "if_tap" "older midnightbsd tap module"
unset VERSION_BSD

echo "osreldate: ok"
