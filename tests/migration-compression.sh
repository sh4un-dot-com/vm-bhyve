#!/bin/bash
# SPDX-License-Identifier: BSD-2-Clause
# Exercise compressed full and incremental streams without host storage.
source "$(dirname "$0")/migration.sh"

zpool(){
    local large=enabled lz4=active zstd=enabled
    echo "$host zpool $*" >> "$log"
    [ "$*" = "get -H -o property,value feature@lz4_compress,feature@zstd_compress,feature@large_blocks $host" ] || return 1
    case "$fault:$host" in
        probe:dst) return 1 ;;
        unverified:src) lz4=disabled ;;
        unsupported:dst) zstd=disabled ;;
        duplicate:dst) printf 'feature@lz4_compress\tactive\n' ;;
        small:dst) large=disabled ;;
    esac
    printf 'feature@lz4_compress\t%s\nfeature@zstd_compress\t%s\nfeature@large_blocks\t%s\n' "$lz4" "$zstd" "$large"
}

setup; run -p
absent 'zpool get'
setup; run -Clp
seen 'src zpool get'; seen 'dst zpool get'
grep -qF '(-c -L)' "$fixture/output" || fail 'plan omitted compressed streams'
absent 'src snapshot'; absent 'src send'; absent 'src bhyvectl --vm=demo --precopy'

setup; run -Cl
seen 'src send -v -p -c -L src/vms/demo@'
seen 'src send -p -c -L -i src/vms/demo@'
seen 'dst receive -u -x mountpoint -o canmount=noauto'
[ "$(grep -cF 'dst zpool get' "$log")" = 1 ] || fail 'repeated pool probe at cutover'
seen 'start demo'

setup; run -C
seen 'src send -v -R -c -L src/vms/demo@'
seen 'src send -v -R -c -L -i src/vms/demo@'
setup clone; run -C
seen 'src send -v -p -c -L src/vms/demo@'
setup small; run -C
seen 'src send -v -R -c src/vms/demo@'; absent ' -L -i'
setup; run -C1
seen 'src send -v -R -c src/vms/demo@'
base=$(sed -n 's/^src snapshot -r .*@//p' "$log")
run -C2 -i "$base"
seen "src send -v -R -c -i src/vms/demo@$base"

for f in probe unverified unsupported duplicate; do
    setup "$f"; run -Cp
    grep -qF 'falling back to standard sends' "$fixture/output" || fail "silent fallback for $f"
    absent 'src snapshot'
done
setup probe; run -Cl
seen 'src send -v -p src/vms/demo@'
seen 'src send -p -i src/vms/demo@'
absent ' -c '

# A partially encrypted tree needs a raw stream even if features cannot
# be queried. A failed encryption probe must never select plaintext.
setup probe
fixture_encryption=$'off\naes-256-gcm' run -C
seen 'src send -v -R -w src/vms/demo@'
seen 'src send -v -R -w -i src/vms/demo@'
absent 'zpool get'; absent ' -c '
setup encryption; reject -C
absent 'src snapshot'
setup; fixture_encryption=unknown reject -C
absent 'src snapshot'
setup; fixture_encryption=aes-256-gcm reject -Cl
absent 'src snapshot'
echo 'migration-compression: ok'
