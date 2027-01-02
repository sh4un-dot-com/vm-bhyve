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
. ./lib/vm-core
. ./lib/vm-config
. ./lib/vm-run
. ./lib/vm-native
. ./lib/vm-profile
. ./lib/vm-slirp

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
VM_HOST_ARCH=amd64
VM_OS_DIR="$(pwd)/os"
VM_EXAMPLES="$(pwd)/sample-templates"
VM_TEST_ROOT="${ROOT}"
sysctl(){ case "$*" in *hw.vmm.maxcpu*) echo 512 ;; *) return 1 ;; esac; }
slirp::supported(){ [ -z "$1" ] || setvar "$1" ""; return 0; }
mkdir -p "${ROOT}/http" "${vm_dir}/.config/os" "${vm_dir}/.iso"

# list is local. It must succeed before any fixture exists.
list_err=$(os::list 2>&1 >/dev/null || true)
[ -z "${list_err}" ] || fail "list touched the network: ${list_err}"

names=$(os::list | awk 'NR>1 {print $1}' | tr '\n' ' ')
eq "${names}" "freebsd openbsd netbsd dragonfly midnightbsd debian ubuntu alpine cachyos arch fedora fedora-silverblue nobara steamos bazzite bazzite-nvidia tails windows11 opensuse opensuse-leap debian-cloud freebsd-cloud ubuntu-cloud " "catalog order"

disk_of() {
    os::list | awk -v n="$1" '$1==n {print $3}'
}
eq "$(disk_of freebsd)" "32G" "freebsd disk"
eq "$(disk_of openbsd)" "20G" "openbsd disk"
eq "$(disk_of netbsd)" "20G" "netbsd disk"
eq "$(disk_of dragonfly)" "40G" "dragonfly disk"
eq "$(disk_of midnightbsd)" "32G" "midnightbsd disk"
eq "$(disk_of debian)" "32G" "debian disk"
eq "$(disk_of ubuntu)" "32G" "ubuntu disk"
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
1111111111111111111111111111111111111111111111111111111111111111  unrelated.iso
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

FBSD_SHA="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
os::load freebsd || fail "load freebsd"
fbsd_base="${OS_INDEX_URL%/}"
fix "${OS_INDEX_URL}" << 'EOF'
<a href="14.4/">14.4</a>
<a href="14.5/">14.5</a>
<a href="15.0/">15.0</a>
<a href="15.2/">15.2</a>
<a href="../">parent</a>
EOF
fix "${fbsd_base}/15.2/CHECKSUM.SHA256-FreeBSD-15.2-RELEASE-amd64" << EOF
SHA256 (FreeBSD-15.2-RELEASE-amd64-bootonly.iso) = ${FBSD_SHA}
SHA256 (FreeBSD-15.2-RELEASE-amd64-bootonly.iso.xz) = bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
SHA256 (FreeBSD-15.2-RELEASE-amd64-disc1.iso) = cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc
EOF
os::resolve_loaded || fail "resolve freebsd"
eq "${OS_VERSION}" "15.2" "freebsd version"
eq "${OS_FILE}" "FreeBSD-15.2-RELEASE-amd64-bootonly.iso" "freebsd file"
eq "${OS_URL}" "${fbsd_base}/15.2/FreeBSD-15.2-RELEASE-amd64-bootonly.iso" "freebsd url"
eq "${OS_SHA}" "${FBSD_SHA}" "freebsd sha"
eq "${OS_SUM_KIND}" "sha256" "freebsd sum kind"

os::load openbsd || fail "load openbsd"
obsd_base="${OS_INDEX_URL%/}"
fix "${OS_INDEX_URL}" << 'EOF'
<a href="7.9/">7.9</a>
<a href="8.0/">8.0</a>
<a href="Changelogs/">logs</a>
<a href="snapshots/">snap</a>
EOF
fix "${obsd_base}/8.0/amd64/SHA256" << 'EOF'
SHA256 (cd80.iso) = dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd
SHA256 (install80.iso) = eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee
SHA256 (install80.img) = ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff
EOF
os::resolve_loaded || fail "resolve openbsd"
eq "${OS_VERSION}" "8.0" "openbsd version"
eq "${OS_FILE}" "install80.iso" "openbsd file"
eq "${OS_URL}" "${obsd_base}/8.0/amd64/install80.iso" "openbsd url"
eq "${OS_SHA}" "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee" "openbsd sha"

NBSD_MD5="0123456789abcdef0123456789abcdef"
os::load netbsd || fail "load netbsd"
nbsd_base="${OS_INDEX_URL%/}"
fix "${OS_INDEX_URL}" << 'EOF'
<a href="NetBSD-9.5/">9.5</a>
<a href="NetBSD-10.2/">10.2</a>
<a href="NetBSD-11.1/">11.1</a>
<a href="NetBSD-archive/">archive</a>
EOF
fix "${nbsd_base}/images/11.1/MD5" << EOF
MD5 (NetBSD-11.1-amd64-dvd.iso) = aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
MD5 (NetBSD-11.1-amd64.iso) = ${NBSD_MD5}
MD5 (NetBSD-11.1-i386.iso) = bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
EOF
os::resolve_loaded || fail "resolve netbsd"
eq "${OS_VERSION}" "11.1" "netbsd version"
eq "${OS_FILE}" "NetBSD-11.1-amd64.iso" "netbsd file"
eq "${OS_URL}" "${nbsd_base}/images/11.1/NetBSD-11.1-amd64.iso" "netbsd url"
eq "${OS_SHA}" "${NBSD_MD5}" "netbsd sha"
eq "${OS_SUM_KIND}" "md5" "netbsd sum kind"
# NetBSD 11 installs from UEFI. The grub template cannot read that CD.
grep -q 'loader="uefi"' sample-templates/netbsd.conf || fail "netbsd template loader"
grep -q 'disk0_type="nvme"' sample-templates/netbsd.conf || fail "netbsd template disk"
if grep -q 'knetbsd' sample-templates/netbsd.conf; then
    fail "netbsd template still uses grub"
fi
printf '%s' "${OS_NOTES}" | grep -q 'UEFI' || fail "netbsd notes"

os::load dragonfly || fail "load dragonfly"
dfly_base="${OS_INDEX_URL%/}"
fix "${OS_INDEX_URL}" << 'EOF'
<a href="dfly-x86_64-6.4.1_REL.iso">old</a>
<a href="dfly-x86_64-6.4.2_REL.iso.bz2">packed</a>
<a href="dfly-x86_64-6.4.2_REL.img">img</a>
<a href="dfly-x86_64-6.4.2_REL.iso">iso</a>
<a href="dfly-x86_64-6.0.0_RC1.iso">rc</a>
EOF
fix "${OS_SUM_URL}" << 'EOF'
MD5 (dfly-x86_64-6.4.1_REL.iso) = 44444444444444444444444444444444
MD5 (dfly-x86_64-6.4.2_REL.iso) = 33333333333333333333333333333333
MD5 (dfly-x86_64-6.4.2_REL.img) = 55555555555555555555555555555555
EOF
os::resolve_loaded || fail "resolve dragonfly"
eq "${OS_VERSION}" "6.4.2" "dragonfly version"
eq "${OS_FILE}" "dfly-x86_64-6.4.2_REL.iso" "dragonfly file"
eq "${OS_URL}" "${dfly_base}/dfly-x86_64-6.4.2_REL.iso" "dragonfly url"
eq "${OS_SHA}" "33333333333333333333333333333333" "dragonfly sha"
eq "${OS_SUM_KIND}" "md5" "dragonfly sum kind"

MBSD_SHA="6666666666666666666666666666666666666666666666666666666666666666"
os::load midnightbsd || fail "load midnightbsd"
mbsd_base="${OS_INDEX_URL%/}"
fix "${OS_INDEX_URL}" << 'EOF'
<a href="4.0/">4.0</a>
<a href="4.0.9/">4.0.9</a>
<a href="4.1/">4.1</a>
<a href="4.1.0/">4.1.0</a>
<a href="../">parent</a>
EOF
fix "${mbsd_base}/4.1.0/CHECKSUM.SHA256" << EOF
SHA256 (MidnightBSD-4.1.0--amd64-disc1.iso) = 7777777777777777777777777777777777777777777777777777777777777777
SHA256 (MidnightBSD-4.1.0--amd64-dvd1.iso) = 8888888888888888888888888888888888888888888888888888888888888888
SHA256 (MidnightBSD-4.1.0--amd64-bootonly.iso) = ${MBSD_SHA}
SHA256 (MidnightBSD-4.1.0--amd64-memstick.img) = 9999999999999999999999999999999999999999999999999999999999999999
EOF
os::resolve_loaded || fail "resolve midnightbsd"
eq "${OS_VERSION}" "4.1.0" "midnightbsd version"
eq "${OS_FILE}" "MidnightBSD-4.1.0--amd64-bootonly.iso" "midnightbsd file"
eq "${OS_URL}" "${mbsd_base}/4.1.0/MidnightBSD-4.1.0--amd64-bootonly.iso" "midnightbsd url"
eq "${OS_SHA}" "${MBSD_SHA}" "midnightbsd sha"
eq "${OS_SUM_KIND}" "sha256" "midnightbsd sum kind"

DEB_SHA="cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"
os::load debian || fail "load debian"
deb_dir="${OS_ISO_URL%/}"
fix "${OS_SUM_URL}" << EOF
bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb  debian-edu-13.8.0-amd64-netinst.iso
${DEB_SHA}  debian-13.8.0-amd64-netinst.iso
dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd  debian-mac-13.8.0-amd64-netinst.iso
EOF
os::resolve_loaded || fail "resolve debian"
eq "${OS_VERSION}" "13.8.0" "debian version"
eq "${OS_FILE}" "debian-13.8.0-amd64-netinst.iso" "debian file"
eq "${OS_URL}" "${deb_dir}/debian-13.8.0-amd64-netinst.iso" "debian url"
eq "${OS_SHA}" "${DEB_SHA}" "debian sha"

UBU_SHA="2222222222222222222222222222222222222222222222222222222222222222"
os::load ubuntu || fail "load ubuntu"
ubu_dir="${OS_ISO_URL%/}"
fix "${OS_INDEX_URL}" << 'EOF'
Dist: jammy
Version: 22.04.5 LTS
Supported: 0

Dist: noble
Version: 24.04.5 LTS
Supported: 1

Dist: resolute
Version: 26.04.1 LTS
Supported: 1
EOF
fix "${ubu_dir}/26.04/SHA256SUMS" << EOF
1111111111111111111111111111111111111111111111111111111111111111 *ubuntu-26.04-live-server-amd64.iso
${UBU_SHA} *ubuntu-26.04.1-live-server-amd64.iso
3333333333333333333333333333333333333333333333333333333333333333 *ubuntu-26.04.1-desktop-amd64.iso
EOF
os::resolve_loaded || fail "resolve ubuntu"
eq "${OS_VERSION}" "26.04.1" "ubuntu version"
eq "${OS_FILE}" "ubuntu-26.04.1-live-server-amd64.iso" "ubuntu file"
eq "${OS_URL}" "${ubu_dir}/26.04/ubuntu-26.04.1-live-server-amd64.iso" "ubuntu url"
eq "${OS_SHA}" "${UBU_SHA}" "ubuntu sha"

os::load windows11 || fail "load windows"
os::resolve_loaded || fail "resolve windows"
eq "${OS_VERSION}" "26H2" "windows version"
eq "${OS_URL}" "https://www.microsoft.com/software-download/windows11" "windows page"
[ -z "${OS_SHA}" ] || fail "windows should not invent a checksum"
case "${OS_URL}" in
    *.iso) fail "windows url should be the download page" ;;
esac

all_versions=$(os::versions 2>"${ROOT}/versions.err")
ver_of() {
    printf '%s\n' "${all_versions}" | awk -v n="$1" '$1==n {print $2}'
}
eq "$(ver_of freebsd)" "15.2" "versions freebsd"
eq "$(ver_of openbsd)" "8.0" "versions openbsd"
eq "$(ver_of netbsd)" "11.1" "versions netbsd"
eq "$(ver_of dragonfly)" "6.4.2" "versions dragonfly"
eq "$(ver_of midnightbsd)" "4.1.0" "versions midnightbsd"
eq "$(ver_of debian)" "13.8.0" "versions debian"
eq "$(ver_of ubuntu)" "26.04.1" "versions ubuntu"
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
printf 'manual fixture\n' > "${vm_dir}/.iso/windows11.iso"
os::fetch windows11 >"${ROOT}/win2.out"
grep -q "already stored" "${ROOT}/win2.out" || fail "windows did not see the saved ISO"
os::install windows11 winbox >"${ROOT}/wininst.out"
grep -q "create -t windows11 -s 64G -c 4 -m 8G winbox" "${ROOT}/actions.log" || fail "windows create"
grep -q "install winbox windows11.iso" "${ROOT}/actions.log" || fail "windows install"

os::load alpine
fix "${OS_INDEX_URL}" <<EOF
-
  file: alpine-standard-3.25.1-x86_64.iso
  sha256: bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
-
  file: alpine-virt-3.25.1-x86_64.iso
  sha256: ${FED_SHA}
EOF
os::resolve_loaded || fail "resolve Alpine"
eq "${OS_VERSION}:${OS_SHA}" "3.25.1:${FED_SHA}" "Alpine release"
os::load fedora-silverblue
fix "${OS_INDEX_URL}" <<EOF
[{"version": "45", "arch": "x86_64", "variant": "Silverblue", "link": "https://example.org/Fedora-Silverblue.iso", "sha256": "${FED_SHA}"},
{"version": "46 Beta", "arch": "x86_64", "variant": "Silverblue", "link": "https://example.org/Beta.iso", "sha256": "${FED_SHA}"}]
EOF
os::resolve_loaded || fail "resolve Silverblue"
eq "${OS_VERSION}:${OS_SHA}" "45:${FED_SHA}" "stable Silverblue"
os::load nobara
fix "${OS_INDEX_URL}" <<EOF
<button data-url="https://nobara-images.nobaraproject.org/Nobara-44-Steam-HTPC-2026-12-11.iso" data-sha="${FED_SHA}">
<button data-sha="${FED_SHA}"
 data-url="https://nobara-images.nobaraproject.org/Nobara-44-Desktop-2026-12-11.iso">
EOF
os::resolve_loaded || fail "resolve Nobara"
eq "${OS_FILE}:${OS_SHA}" "Nobara-44-Desktop-2026-12-11.iso:${FED_SHA}" "Nobara Desktop"
fix "${OS_INDEX_URL}" <<EOF
<button data-sha="${FED_SHA}" data-url="https://example.org/Nobara-44-Desktop-2026-12-11.iso">
EOF
if os::resolve_loaded 2>/dev/null; then fail "untrusted Nobara URL"; fi
for name in alpine fedora-silverblue nobara steamos; do
    os::load "${name}"
    grep -qx 'loader="uefi"' "${VM_EXAMPLES}/${OS_TEMPLATE}.conf" || fail "missing UEFI template"
done
if os::fetch steamos >"${ROOT}/steam"; then fail "missing SteamOS image"; fi
grep -q 'steamos.img' "${ROOT}/steam" || fail "no recovery instructions"
echo compressed >"${vm_dir}/.iso/steamos.img"
if os::fetch steamos >/dev/null; then fail "accepted malformed SteamOS image"; fi
dd if=/dev/zero bs=512 count=1 of="${vm_dir}/.iso/steamos.img" 2>/dev/null
printf 'EFI PART' >>"${vm_dir}/.iso/steamos.img"
mkdir -p "${ROOT}/guests/existing"
if (os::install steamos existing) >/dev/null 2>&1; then fail "exposed existing guest to recovery"; fi
mkdir -p "${vm_dir}/.templates"
echo 'disk1_name="extra.img"' >"${vm_dir}/.templates/steamos.conf"
if (os::install steamos extra) >/dev/null 2>&1; then fail "exposed extra disk to recovery"; fi
cp "${VM_EXAMPLES}/steamos.conf" "${vm_dir}/.templates/steamos.conf"
if (os::install -E ahci-hd steamos alt) >/dev/null 2>&1; then fail "changed SteamOS recovery disk"; fi
if (os::install -R "data=${vm_dir}" steamos extra) >/dev/null 2>&1; then fail "shared a directory with SteamOS recovery"; fi
os::install steamos play >"${ROOT}/steam-install"
grep -q 'install play steamos.img' "${ROOT}/actions.log" || fail "no recovery boot"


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
demo_sha=$(os::hash_file sha256 "${ROOT}/demo-body")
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
os::install -c 384 -m 32G -s 128G -b slirp -H 'tcp:127.0.0.1:2222-:22' demo largeguest > "${ROOT}/large.out"
grep -q 'create -t demo -s 128G -c 384 -m 32G largeguest' "${ROOT}/actions.log" || fail "custom ISO resources lost"
grep -q '^hostfwd tcp:127.0.0.1:2222-:22$' "${ROOT}/actions.log" || fail "SLIRP rules lost"
os::install -E nvme -R "demo=${vm_dir}" demo fastguest >"${ROOT}/fast.out"
grep -Fxq 'emulation nvme' "${ROOT}/actions.log" || fail "ISO emulation lost"
grep -Fxq "share-ro demo=${vm_dir}" "${ROOT}/actions.log" || fail "ISO share lost"
if ( os::install -R "demo=${vm_dir}" demo largeguest ) >/dev/null 2>&1; then fail "share accepted for existing guest"; fi
if ( os::install -E nvme demo largeguest ) >/dev/null 2>&1; then fail "changed existing boot disk"; fi
if ( os::install -c 513 demo too-large ) >/dev/null 2>&1; then fail "catalog accepted CPUs beyond the host limit"; fi
if ( os::install -c 4 demo largeguest ) >/dev/null 2>&1; then fail "catalog silently ignored resource changes for existing guest"; fi
if ( os::install -b slirp -H 'tcp:127.0.0.1:65536-:22' demo invalid-forward ) >/dev/null 2>&1; then fail "catalog accepted invalid forwarding rule"; fi
case "$(os::list | awk 'NR>1 {print $1}')" in
    *demo*) ;;
    *) fail "demo missing from list" ;;
esac

# Missing or mismatched checksums fail closed, and a failed download
# preserves the previously published image.
os::load demo
fix "${OS_SUM_URL}" << EOF
${demo_sha}  other.iso
EOF
if os::fetch demo >"${ROOT}/bad.out" 2>&1; then
    fail "checksum for another filename was accepted"
fi
rm -f "${ROOT}/http/$(os::http_key "${OS_SUM_URL}")"
if os::fetch demo >"${ROOT}/bad.out" 2>&1; then
    fail "missing declared checksum was accepted"
fi
fix "${OS_SUM_URL}" << EOF
$(printf '%064d' 1)  demo.iso
EOF
if os::fetch demo >"${ROOT}/bad.out" 2>&1; then
    fail "incorrect image checksum was accepted"
fi
cmp -s "${ROOT}/demo-body" "${vm_dir}/.iso/demo.iso" || fail "failed download replaced the previous image"
if find "${vm_dir}/.iso" -name '*.part.*' | grep -q .; then
    fail "partial download was left in the ISO store"
fi
fix "${OS_SUM_URL}" << EOF
${demo_sha}  demo.iso
EOF

# Explicit opt-in permits checksum-less custom media, but never trusts
# an existing potentially incomplete file.
cat > "${vm_dir}/.config/os/unchecked.conf" << 'EOF'
name=Unchecked
resolver=static
iso_url=https://example.test/unchecked.iso
EOF
if os::fetch unchecked >"${ROOT}/unchecked.out" 2>&1; then
    fail "unverified download without opt-in"
fi
printf 'allow_unverified=yes\n' >> "${vm_dir}/.config/os/unchecked.conf"
printf partial > "${vm_dir}/.iso/unchecked.iso"
fix https://example.test/unchecked.iso < "${ROOT}/demo-body"
os::fetch unchecked >"${ROOT}/unchecked.out" 2>&1
cmp -s "${ROOT}/demo-body" "${vm_dir}/.iso/unchecked.iso" || fail "cached partial image reused"

# A compatible arm64 image uses a disk template and the verified image
# store, while x86-only installers are rejected.
VM_HOST_ARCH=arm64
eq "$(os::list | awk 'NR>1 {print $1}' | tr '\n' ' ')" "debian-arm64 freebsd-cloud-arm64 ubuntu-arm64 " "arm64 catalog"
if os::fetch arch >"${ROOT}/arm.out" 2>&1; then
    fail "x86 installer accepted on arm64"
fi
os::load debian-arm64
arm_sha=$(os::hash_file sha512 "${ROOT}/demo-body")
fix "${OS_ISO_URL}" < "${ROOT}/demo-body"
fix "${OS_SUM_URL}" << EOF
${arm_sha}  debian-13-generic-arm64.qcow2
EOF
printf 'ssh-ed25519 AAAAB3NzaC1lZDI1NTE5AAAAIFixtureKey test\n' > "${ROOT}/key.pub"
os::install -k "${ROOT}/key.pub" debian-arm64 armguest >"${ROOT}/arm.out"
grep -q 'create -t linux-arm64.*-i .*debian-13-generic-arm64.qcow2 armguest' "${ROOT}/actions.log" || fail "arm64 disk template"
grep -q '^start armguest$' "${ROOT}/actions.log" || fail "arm64 guest was not started"
VM_HOST_ARCH=amd64

# The Debian checksum manifest can identify a versioned file. Use that
# exact file and accept deployment overrides, including a deferred start.
os::load debian-cloud
debian_file=debian-13-generic-amd64-20261209-2687.qcow2
fix "${OS_SUM_URL}" << EOF
${arm_sha}  ${debian_file}
EOF
fix "${OS_ISO_URL%/*}/${debian_file}" < "${ROOT}/demo-body"
os::deploy -c 4 -m 8G -s 48G -d fast -n 'ip=192.0.2.10/24;gateway4=192.0.2.1' -E ahci-hd -R "data=${vm_dir}" -N -k "${ROOT}/key.pub" debian devbox >"${ROOT}/deploy.out"
grep -Fxq 'emulation ahci-hd' "${ROOT}/actions.log" || fail "cloud emulation lost"
grep -Fxq "share-ro data=${vm_dir}" "${ROOT}/actions.log" || fail "cloud share lost"
grep -q "create -t linux -s 48G -c 4 -m 8G -i .*${debian_file} devbox" "${ROOT}/actions.log" || fail "deployment overrides lost"
grep -q 'network ip=192.0.2.10/24;gateway4=192.0.2.1' "${ROOT}/actions.log" || fail "network config lost"
grep -q '^datastore fast$' "${ROOT}/actions.log" || fail "datastore override lost"
if grep -q '^start devbox$' "${ROOT}/actions.log"; then fail "deferred deployment was started"; fi
if ( os::deploy -k "${ROOT}/key.pub" -n 'ip=192.0.2.10/99' debian badnet ) >/dev/null 2>&1; then fail "invalid deployment network accepted"; fi
os::deploy -b slirp -H 'tcp:127.0.0.1:2244-:22' -N -k "${ROOT}/key.pub" debian natbox > "${ROOT}/nat.out"
grep -q '^hostfwd tcp:127.0.0.1:2244-:22$' "${ROOT}/actions.log" || fail "cloud SLIRP forwarding was not passed to guest creation"
if ( os::deploy -b slirp -H 'tcp:127.0.0.1:2245-:22' -n 'ip=192.0.2.10/24' -k "${ROOT}/key.pub" debian badnat ) >/dev/null 2>&1; then fail "SLIRP accepted a static address outside its subnet"; fi

# FreeBSD release discovery selects BASIC-CLOUDINIT and verifies the xz
# archive before passing a decompressed private image to creation.
os::load freebsd-cloud
fix "${OS_INDEX_URL}" << EOF
<a href="15.1-RELEASE/">15.1-RELEASE/</a>
<a href="15.2-BETA1/">15.2-BETA1/</a>
EOF
freebsd_file=FreeBSD-15.1-RELEASE-amd64-BASIC-CLOUDINIT-ufs.qcow2.xz
freebsd_base="${OS_INDEX_URL%/}/15.1-RELEASE/amd64/Latest"
xz -c "${ROOT}/demo-body" > "${ROOT}/cloud.xz"
freebsd_sha=$(os::hash_file sha256 "${ROOT}/cloud.xz")
fix "${freebsd_base}/CHECKSUM.SHA256" << EOF
SHA256 (${freebsd_file}) = ${freebsd_sha}
EOF
fix "${freebsd_base}/${freebsd_file}" < "${ROOT}/cloud.xz"
os::deploy -k "${ROOT}/key.pub" freebsd bsdcloud >"${ROOT}/bsd.out"
grep -q 'create -t freebsd-cloud.*-i .*\.cloud-image\..* bsdcloud' "${ROOT}/actions.log" || fail "compressed image not decompressed for deployment"
grep -q '^start bsdcloud$' "${ROOT}/actions.log" || fail "FreeBSD deployment did not start"
if find "${vm_dir}/.img" -name '.cloud-image.*' | grep -q .; then fail "temporary decompressed image leaked"; fi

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
