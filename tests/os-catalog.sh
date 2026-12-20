#!/bin/bash
# Exercises the guest operating-system catalog without a network and
# without a FreeBSD host. Run from the repository root:
#   bash tests/os-catalog.sh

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
. ./lib/vm-os

fail() {
    echo "FAIL: $*" >&2
    exit 1
}

eq() {
    local _got="$1" _want="$2" _msg="$3"
    [ "${_got}" = "${_want}" ] || fail "${_msg}: got '${_got}', want '${_want}'"
}

fix() {
    local _url="$1"
    local _key
    _key=$(os::http_key "${_url}")
    cat > "${ROOT}/http/${_key}"
}

vm_dir="${ROOT}/vm"
VM_OS_DIR="$(pwd)/os"
VM_TEST_ROOT="${ROOT}"
mkdir -p "${ROOT}/http" "${vm_dir}/.config/os" "${vm_dir}/.iso"

# list is local. It must succeed before any fixture exists.
list_err=$(os::list 2>&1 >/dev/null || true)
[ -z "${list_err}" ] || fail "list touched the network: ${list_err}"

names=$(os::list | awk 'NR>1 {print $1}' | tr '\n' ' ')
eq "${names}" "cachyos arch fedora bazzite bazzite-nvidia tails windows11 opensuse opensuse-leap " "catalog order"

disk_of() {
    os::list | awk -v n="$1" '$1==n {print $3}'
}
eq "$(disk_of cachyos)" "64G" "cachyos disk"
eq "$(disk_of arch)" "20G" "arch disk"
eq "$(disk_of fedora)" "40G" "fedora disk"
eq "$(disk_of bazzite)" "64G" "bazzite disk"
eq "$(disk_of bazzite-nvidia)" "64G" "bazzite-nvidia disk"
eq "$(disk_of tails)" "16G" "tails disk"
eq "$(disk_of windows11)" "64G" "windows disk"
eq "$(disk_of opensuse)" "40G" "tumbleweed disk"
eq "$(disk_of opensuse-leap)" "40G" "leap disk"
case "$(os::list)" in
    *"Privacy live system"*) ;;
    *) fail "tails summary missing" ;;
esac
case "$(os::list)" in
    *"saved by hand"*) ;;
    *) fail "windows summary missing" ;;
esac

listed=$(os::list)
dispatched=$(os::dispatch list)
eq "${dispatched}" "${listed}" "dispatch list"

# --- fixtures, derived from the catalog URLs ---

os::load arch || fail "load arch"
arch_iso="${OS_ISO_URL}"
fix "${OS_SUM_URL}" << 'EOF'
f8afaefe7db7f33017f6b510526f565867b4482977c68e8b2d3b6471f274f468  archlinux-2026.12.01-x86_64.iso
f8afaefe7db7f33017f6b510526f565867b4482977c68e8b2d3b6471f274f468  archlinux-x86_64.iso
9aae9261f3cbbbec396f73ca0173834f0f451e33679ad753f1a80a0dec7eeb0c  archlinux-bootstrap-2026.12.01-x86_64.tar.zst
EOF
os::resolve_loaded || fail "resolve arch"
eq "${OS_VERSION}" "2026.12.01" "arch version"
eq "${OS_FILE}" "archlinux-2026.12.01-x86_64.iso" "arch file"
eq "${OS_URL}" "${arch_iso}" "arch url"
eq "${OS_SHA}" "f8afaefe7db7f33017f6b510526f565867b4482977c68e8b2d3b6471f274f468" "arch sha"

os::load cachyos || fail "load cachyos"
cachy_iso="${OS_ISO_URL}"
cachy_sum="${OS_SUM_URL}"
fix "${OS_INDEX_URL}" << 'EOF'
<html>
<a href="../">parent</a>
<a href="26080/">short</a>
<a href="260809/">old</a>
<a href="261122/">mid</a>
<a href="261123/">new</a>
<a href="2611234/">too-long</a>
<a href="latest/">latest</a>
</html>
EOF
fix "$(os::expand "${cachy_sum}" 261123)" << 'EOF'
bb9d4c4091ef6445e78f1a67052d9d3f22bdff2608f3b2e226bac99bb0b708ec  cachyos-desktop-linux-261123.iso
EOF
os::resolve_loaded || fail "resolve cachyos"
eq "${OS_VERSION}" "261123" "cachyos version"
eq "${OS_URL}" "$(os::expand "${cachy_iso}" 261123)" "cachyos url"
eq "${OS_FILE}" "cachyos-desktop-linux-261123.iso" "cachyos file"
eq "${OS_SHA}" "bb9d4c4091ef6445e78f1a67052d9d3f22bdff2608f3b2e226bac99bb0b708ec" "cachyos sha"

FED_SHA="cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"
os::load fedora || fail "load fedora"
fix "${OS_INDEX_URL}" << EOF
[
{"version": "44", "arch": "x86_64", "variant": "Workstation", "link": "https://example.test/fedora/44/Fedora-Workstation-Live-44.iso", "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"},
{"version": "45 Beta", "arch": "x86_64", "variant": "Workstation", "link": "https://example.test/fedora/45-beta/Fedora-Workstation-Live-45-Beta.iso", "sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"},
{"version": "45", "arch": "x86_64", "variant": "Workstation", "link": "https://example.test/fedora/test/Fedora-Workstation-Live-45.iso", "sha256": "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"},
{"version": "45", "arch": "aarch64", "variant": "Workstation", "link": "https://example.test/fedora/45/Fedora-Workstation-Live-45.aarch64.iso", "sha256": "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"},
{"version": "46", "arch": "x86_64", "variant": "Workstation", "link": "https://example.test/fedora/46/Fedora.ociarchive", "sha256": "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"},
{"version": "45", "arch": "x86_64", "variant": "Workstation", "link": "https://example.test/fedora/45/Fedora-Workstation-Live-45.x86_64.iso", "sha256": "${FED_SHA}"}
]
EOF
os::resolve_loaded || fail "resolve fedora"
eq "${OS_VERSION}" "45" "fedora version"
eq "${OS_URL}" "https://example.test/fedora/45/Fedora-Workstation-Live-45.x86_64.iso" "fedora url"
eq "${OS_FILE}" "Fedora-Workstation-Live-45.x86_64.iso" "fedora file"
eq "${OS_SHA}" "${FED_SHA}" "fedora sha"

os::load bazzite || fail "load bazzite"
fix "${OS_SUM_URL}" << 'EOF'
526AB76A6FEBB9F49610DE09FBFDFDDB80F19814566803F92CCA6D3A98096001  bazzite-stable-live-amd64.iso
EOF
os::resolve_loaded || fail "resolve bazzite"
eq "${OS_VERSION}" "stable" "bazzite version"
eq "${OS_FILE}" "bazzite-stable-live-amd64.iso" "bazzite file"
eq "${OS_SHA}" "526ab76a6febb9f49610de09fbfdfddb80f19814566803f92cca6d3a98096001" "bazzite sha"

os::load bazzite-nvidia || fail "load bazzite-nvidia"
fix "${OS_SUM_URL}" << 'EOF'
562ffbf9f444bf3df40fbae3f19efdca5b59a7881bb60019c94e8983b13d9af6  bazzite-nvidia-open-stable-live-amd64.iso
EOF
os::resolve_loaded || fail "resolve bazzite-nvidia"
eq "${OS_VERSION}" "stable" "bazzite-nvidia version"
eq "${OS_FILE}" "bazzite-nvidia-open-stable-live-amd64.iso" "bazzite-nvidia file"
eq "${OS_URL}" "${OS_ISO_URL}" "bazzite-nvidia url"

TAILS_SHA="cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"
os::load tails || fail "load tails"
fix "${OS_INDEX_URL}" << EOF
{
    "installations": [
        {
            "installation-paths": [
                {
                    "target-files": [
                        {
                            "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                            "url": "https://download.example/tails-amd64-7.19.1.img"
                        }
                    ],
                    "type": "img"
                },
                {
                    "target-files": [
                        {
                            "sha256": "${TAILS_SHA}",
                            "url": "https://download.example/tails-amd64-7.19.1.iso"
                        }
                    ],
                    "type": "iso"
                }
            ],
            "version": "7.19.1"
        }
    ]
}
EOF
os::resolve_loaded || fail "resolve tails"
eq "${OS_VERSION}" "7.19.1" "tails version"
eq "${OS_URL}" "https://download.example/tails-amd64-7.19.1.iso" "tails url"
eq "${OS_SHA}" "${TAILS_SHA}" "tails sha"
eq "${OS_FILE}" "tails-amd64-7.19.1.iso" "tails file"

os::load opensuse || fail "load opensuse"
suse_iso="${OS_ISO_URL}"
fix "${OS_SUM_URL}" << 'EOF'
dd18001021e966edc133d1a05c3a6a260ee939237f9064375ee0829d873722ff  openSUSE-Tumbleweed-DVD-x86_64-Snapshot20261218-Media.iso
EOF
os::resolve_loaded || fail "resolve opensuse"
eq "${OS_VERSION}" "20261218" "tumbleweed version"
eq "${OS_URL}" "${suse_iso}" "tumbleweed url"
eq "${OS_FILE}" "openSUSE-Tumbleweed-DVD-x86_64-Snapshot20261218-Media.iso" "tumbleweed file"

os::load opensuse-leap || fail "load leap"
leap_index="${OS_INDEX_URL}"
leap_origin=$(printf '%s\n' "${leap_index}" | sed -n 's|^\(https\{0,1\}://[^/]*\).*|\1|p')
leap_page="${leap_origin}/leap/16.1/"
leap_iso="https://download.example/Leap-16.1-offline-installer-x86_64.install.iso"
leap_sha=$(printf 'ab%.0s' {1..64})
eq "${#leap_sha}" "128" "leap fixture hash length"
fix "${leap_index}" << EOF
<a href="/de/leap/">de</a>
<a href="/leapmicro/">micro</a>
<a href="/leap/15.6/">old</a>
<a href="/leap/16.0/">mid</a>
<a href="${leap_iso}.sha512">not-a-page</a>
<a href="/leap/16.1/">current</a>
EOF
fix "${leap_page}" << EOF
<a href="${leap_iso}.sha512">sum</a>
<a href="${leap_iso}.meta4">meta</a>
<a href="${leap_iso}?mirrorlist">mirror</a>
<a href="https://download.example/Leap-16.1-offline-installer-aarch64.install.iso">arm</a>
<a href="${leap_iso}">iso</a>
EOF
fix "${leap_iso}.sha512" << EOF
${leap_sha}  Leap-16.1-offline-installer-x86_64.install.iso
EOF
os::resolve_loaded || fail "resolve leap"
eq "${OS_VERSION}" "16.1" "leap version"
eq "${OS_URL}" "${leap_iso}" "leap url"
eq "${OS_FILE}" "Leap-16.1-offline-installer-x86_64.install.iso" "leap file"
eq "${OS_SHA}" "${leap_sha}" "leap sha"
eq "${OS_SUM_KIND}" "sha512" "leap sum kind"

os::load windows11 || fail "load windows"
os::resolve_loaded || fail "resolve windows"
eq "${OS_VERSION}" "26H2" "windows version"
eq "${OS_URL}" "https://www.microsoft.com/software-download/windows11" "windows page"
[ -z "${OS_SHA}" ] || fail "windows should not invent a checksum"
case "${OS_URL}" in
    *.iso) fail "windows url should be the download page" ;;
esac

ver_of() {
    os::versions | awk -v n="$1" '$1==n {print $2}'
}
eq "$(ver_of arch)" "2026.12.01" "versions arch"
eq "$(ver_of cachyos)" "261123" "versions cachyos"
eq "$(ver_of fedora)" "45" "versions fedora"
eq "$(ver_of bazzite)" "stable" "versions bazzite"
eq "$(ver_of bazzite-nvidia)" "stable" "versions bazzite-nvidia"
eq "$(ver_of tails)" "7.19.1" "versions tails"
eq "$(ver_of windows11)" "26H2" "versions windows"
eq "$(ver_of opensuse)" "20261218" "versions tumbleweed"
eq "$(ver_of opensuse-leap)" "16.1" "versions leap"

if os::fetch windows11 >"${ROOT}/win.out" 2>"${ROOT}/win.err"; then
    fail "windows fetch should wait for a saved ISO"
fi
grep -q "microsoft.com/software-download/windows11" "${ROOT}/win.out" || fail "windows page missing"
grep -q "windows11.iso" "${ROOT}/win.out" || fail "windows save path missing"
grep -q "TPM 2.0" "${ROOT}/win.out" || fail "windows TPM note missing"
grep -q "software-download-connector" "${ROOT}/win.out" && fail "windows invented an API url"
touch "${vm_dir}/.iso/windows11.iso"
os::fetch windows11 >"${ROOT}/win2.out"
grep -q "already stored" "${ROOT}/win2.out" || fail "windows did not see the saved ISO"
os::install windows11 winbox >"${ROOT}/wininst.out"
grep -q "create -t windows11 -s 64G -c 4 -m 8G winbox" "${ROOT}/actions.log" || fail "windows create"
grep -q "install winbox windows11.iso" "${ROOT}/actions.log" || fail "windows install"

# A user file replaces one key and leaves the checksum source in place.
printf 'iso_url=https://mirror.example/archlinux.iso\n' > "${vm_dir}/.config/os/arch.conf"
os::load arch || fail "load arch override"
os::resolve_loaded || fail "resolve arch override"
eq "${OS_URL}" "https://mirror.example/archlinux.iso" "arch override url"
eq "${OS_VERSION}" "2026.12.01" "arch override version"
eq "${OS_FILE}" "archlinux-2026.12.01-x86_64.iso" "arch override file"
eq "${OS_SHA}" "f8afaefe7db7f33017f6b510526f565867b4482977c68e8b2d3b6471f274f468" "arch override sha"

cat > "${vm_dir}/.config/os/demo.conf" << 'EOF'
id=demo
name=Demo
summary=A direct image
template=demo
disk=8G
cpu=2
memory=1G
resolver=static
version=1
iso_url=https://example.test/demo.iso
sum_url=https://example.test/demo.iso.sha256
sum_kind=sha256
EOF
printf 'demo-iso\n' > "${ROOT}/demo-body"
demo_sha=$(sha256sum "${ROOT}/demo-body" | awk '{print $1}')
os::load demo || fail "load demo"
fix "${OS_ISO_URL}" < "${ROOT}/demo-body"
fix "${OS_SUM_URL}" << EOF
${demo_sha}  demo.iso
EOF
os::fetch demo >"${ROOT}/demo.out"
grep -q "Verified" "${ROOT}/demo.out" || fail "demo was not verified"
cmp -s "${ROOT}/demo-body" "${vm_dir}/.iso/demo.iso" || fail "demo body"
os::fetch demo >"${ROOT}/demo2.out"
grep -q "already stored" "${ROOT}/demo2.out" || fail "demo was fetched twice"
printf 'bad\n' > "${vm_dir}/.iso/demo.iso"
os::fetch demo >"${ROOT}/demo3.out"
grep -q "Replacing" "${ROOT}/demo3.out" || fail "bad demo iso was kept"
grep -q "Verified" "${ROOT}/demo3.out" || fail "replaced demo was not verified"
cmp -s "${ROOT}/demo-body" "${vm_dir}/.iso/demo.iso" || fail "demo body after replace"
os::install demo demoguest >"${ROOT}/demoinst.out"
grep -q "create -t demo -s 8G -c 2 -m 1G demoguest" "${ROOT}/actions.log" || fail "demo create"
grep -q "install demoguest demo.iso" "${ROOT}/actions.log" || fail "demo install"
case "$(os::list | awk 'NR>1 {print $1}')" in
    *demo*) ;;
    *) fail "demo missing from list" ;;
esac

os::menu >"${ROOT}/menu.out" 2>"${ROOT}/menu.err" </dev/null
case "$(cat "${ROOT}/menu.out")" in
    *cachyos*vm\ os\ fetch*) ;;
    *) fail "menu fallback should print the text list" ;;
esac

if os::load nosuch; then
    fail "unknown name loaded"
fi
if ( os::show nosuch ) >"${ROOT}/show.out" 2>"${ROOT}/show.err"; then
    fail "show of an unknown name should fail"
fi
grep -q "no operating system named nosuch" "${ROOT}/show.err" || fail "unknown show error"

echo "os-catalog: ok"
