#!/bin/bash
# SPDX-License-Identifier: BSD-2-Clause
# Keep the two-host protocol fixture. Only the SSH control operations are
# simulated here. The Unix socket has no listener and never carries data.
source "$(dirname "$0")/migration.sh"
eval "$(declare -f ssh | sed '1s/^ssh /peer_ssh /')"

ssh(){
    local socket control opts
    if [ "$1" = -MNf ]; then
        [ "$2" = -S ] && [[ "$*" = *' -o ControlPersist='* &&
            "$*" = *' -o ClearAllForwardings=yes '* && "$*" = *' -- target' ]] || return 1
        socket=$3
        echo "master open $socket" >> "$log"
        [ "$fault" != auth ] || return 255
        python3 - "$socket" <<'PY' || return 1
import os, socket, stat, sys
path = sys.argv[1]
parent = os.lstat(os.path.dirname(path))
assert stat.S_ISDIR(parent.st_mode) and parent.st_uid == os.getuid()
assert stat.S_IMODE(parent.st_mode) == 0o700
with socket.socket(socket.AF_UNIX) as sock:
    sock.bind(path)
PY
        return 0
    fi
    if [ "$1" != -S ]; then
        echo "direct $*" >> "$log"
        if [ "$1" = -o ]; then
            # Ordinary backup uses a read-only receive outside migration.
            [[ "$*" = *' -- target zfs receive -u -x mountpoint -o readonly=on dst/backup' ]] || return 1
            cat > "$fixture/received"
        else
            peer_ssh "$@"
        fi
        return
    fi

    socket=$2
    [ -S "$socket" ] && grep -qxF "master open $socket" "$log" || return 1
    shift 2
    if [ "$1" = -O ]; then
        control=$2
        [ "$*" = "-O $control -- target" ] || return 1
        echo "master $control" >> "$log"
        case "$control:$fault" in
            check:check|exit:close) return 255 ;;
            check:lost) rm "$socket" ;;
            check:signal)
                # Signal only the subshell owning the EXIT trap.
                [ "$BASHPID" != "$$" ] || return 1
                echo 'signal TERM' >> "$log"
                kill -TERM "$BASHPID" ;;
            check:*|exit:*) : ;;
            *) return 1 ;;
        esac
        return
    fi
    while [ "$1" = -o ]; do opts+=" $2 "; shift 2; done
    [[ "$opts" = *' ControlMaster=no '* && "$opts" = *' BatchMode=yes '* &&
        "$opts" = *' ClearAllForwardings=yes '* && "$opts" = *' ProxyCommand=/usr/bin/false '* ]] || return 1
    echo "mux $*" >> "$log"
    if [ "$fault" = probe_lost ] && [[ "$*" = *" zpool get "* ]]; then return 255; fi
    peer_ssh "$@"
}

cleaned(){
    local path
    path=$(sed -n 's/^master open //p' "$log")
    [ "$(grep -c '^master open ' "$log")" = 1 ] || fail 'expected one master'
    [ -n "$path" ] && [ ! -e "${path%/*}" ] || fail 'left control directory'
    [ "$(grep -c '^master exit$' "$log")" = "${1:-1}" ] || fail 'master exit count'
    absent 'direct '
}

zpool(){ printf 'feature@lz4_compress\tactive\nfeature@zstd_compress\tenabled\nfeature@large_blocks\tenabled\n'; }
if [[ "${BASH_SOURCE[0]}" != "$0" ]]; then return 0; fi

# A backup must keep its own SSH options even with a stale caller variable.
setup
_migration_socket="$fixture/absent" backup::transfer src/vms/demo@seed "" target dst/backup "" "" > "$fixture/output" ||
    fail 'migration socket leaked into backup'
seen 'direct -o BatchMode=yes -o ConnectTimeout=15 -- target zfs receive'
grep -qx 'zfs stream' "$fixture/received" || fail 'backup lost stdin'

setup probe_lost; reject -lMC; cleaned
seen 'zpool get'; absent 'src snapshot'; absent 'src bhyvectl --vm=demo --precopy='
grep -qF 'SSH connection lost' "$fixture/output" || fail 'lost transport allowed a compression fallback'

setup; run -l
seen 'direct -- target vm migrate -cd default inspect demo live new'
seen 'direct -- target zfs receive'
absent 'master '; absent 'mux '

setup; run -CMlp; cleaned
seen 'master check'
seen 'mux -n -- target zpool get -H -o property,value'
seen 'mux -- target vm migrate -cd default inspect demo live new'
absent 'src snapshot'; absent 'src send'
first=$(sed -n 's/^master open //p' "$log")
setup; run -Ml; cleaned
absent "master open $first"
seen 'mux -- target vm migrate -cd default inspect demo live new'
seen 'mux -n -- target zfs get -H -p -o value guid '
seen 'mux -n -- target zfs get -H -p -o value written@'
seen 'mux -- target vm migrate -cd default resume demo '
[ "$(grep -c '^mux -- target zfs receive -u' "$log")" = 2 ] || fail 'missing live stream'
grep -qx 'zfs stream' "$fixture/received" || fail 'receive lost stdin'
seen 'start demo'

setup; run -lDMC -d default; cleaned
seen 'mux -- target vm migrate -cd default inspect demo live new'
seen 'mux -- target vm migrate -cd default resume demo '
[ "$(grep -c '^mux -- target zfs receive -u' "$log")" = 3 ] || fail 'missing tracked stream'
[ "$(grep -c '^src send -p -c -L -i ' "$log")" = 2 ] || fail 'missing compressed incremental'
setup refresh; reject -lDMC; cleaned
absent 'src bhyvectl --vm=demo --suspend-delta='; absent 'start demo'

setup; run -Mt; cleaned
[ "$(grep -c '^mux -- target zfs receive -x' "$log")" = 3 ] || fail 'missing restart stream'
seen 'mux -- target vm migrate -cd default start demo'
setup; rm "$fixture/running"; run -Mx; cleaned
seen 'mux -- target vm migrate -cd default verify demo'
seen 'src destroy -r src/vms/demo'

for f in auth check lost signal; do
    setup "$f"; reject -Ml
    case "$f" in auth|lost) cleaned 0 ;; *) cleaned ;; esac
    absent 'mux '; absent 'src snapshot'; absent 'src send'
    [ "$f" = auth ] || seen 'master check'
    [ "$f" != signal ] || seen 'signal TERM'
done
for f in ssh receive guid final ipc; do
    setup "$f"; reject -Ml; cleaned
    [ "$f" = ipc ] || absent 'start demo'
done
[ -e "$src/.vm-migration/handoff" ] || fail 'ambiguous resume lost source fence'
setup close; run -Mp; cleaned
grep -qF 'could not close migration SSH master' "$fixture/output" || fail 'silent close failure'
echo 'migration-mux: ok'
