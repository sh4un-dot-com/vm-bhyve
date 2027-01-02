# Moving a guest between ZFS hosts

[Storage and recovery](storage.md) · [Guest configuration](guests.md) · [Command reference](../vm.8)

Use the same version of vm-bhyve on two prepared hosts. The examples move
`devbox` to the `fast` datastore on `node2`. Run the commands on the
source as an administrator. The SSH account needs the vm-bhyve and ZFS
commands in its noninteractive path and permission to use them. Test
noninteractive access before scheduling downtime.

| Goal | Command | What happens to a running guest |
| --- | --- | --- |
| Check a restart migration | `vm migrate -p -d fast devbox admin@node2` | Keeps running |
| Transfer for inspection | `vm migrate -n -d fast devbox admin@node2` | Shuts down before the last send. Both copies stay off |
| Reduce the last disk delta | `vm migrate -t -d fast devbox admin@node2` | Runs through two sends, then shuts down and boots on node2 |
| Check stateful transfer | `vm migrate -lp -d fast devbox admin@node2` | Checks the running device set and both builds |
| Test stateful transfer | `vm migrate -l -d fast devbox admin@node2` | Runs during RAM and disk pre-copy, pauses for the final comparison and resumes from the checkpoint |
| Refresh RAM before pausing | `vm migrate -lD -d fast devbox admin@node2` | Runs through an additional incremental transfer before the same final comparison |
| Reduce repeated data in a live transfer | `vm migrate -lZ -d fast devbox admin@node2` | Uses a 64 MiB Zstandard match window for each send |

## Before the first transfer

1. Keep an independent, tested backup. Reserve the guest name on the
   destination and disable competing orchestration, autostart and
   application failover. Avoid configuration changes until verification.
2. Match switches, VLANs, MAC policy, firmware, storage layout and
   resource limits. Check free space on both pools. A preflight checks
   the CLI protocol, architecture and destination name. It cannot
   guarantee capacity, network reachability from the guest or successful
   application startup.
3. Detach host PCI, USB and input assignments, external disks and 9P
   shares before starting a guest intended for migration. Review custom
   options and scripts. Keep host files backed up separately.
4. Run the corresponding `-p` check. A nonzero status stops the plan.
   No snapshot, shutdown or transfer is requested during the check.
   The actual transfer holds the source lifecycle lock. Other lifecycle
   operations can report a busy host until it finishes.

## Reduce transfer overhead

Use the same flags for the preview and the move. These examples use
restart migration. Add `-l` to both commands for a compatible live guest.

```sh
vm migrate -MCp -d fast devbox admin@node2
vm migrate -MC -d fast devbox admin@node2
```

* `-M` opens one [OpenSSH master](https://man.openbsd.org/ssh_config#ControlMaster)
  for the command. The preflight, ZFS streams, verification and remote
  start can share the authenticated connection. A private socket directory
  separates each run from other sessions. The master has a ten-minute
  idle timeout. The sender requests shutdown and removes the socket on
  exit. A lost master stops the operation. Verify host keys as usual.
  A later command, including the move after a preview, opens its own
  connection.
* `-C` requests [compressed ZFS sends](https://openzfs.github.io/openzfs-docs/man/master/8/zfs-send.8.html).
  This preserves blocks already compressed on disk. The sender checks
  both pools for LZ4 and Zstandard support and reports a fallback if
  either is unavailable. Allow `zpool get` on both hosts for this check.
  A single migration can also use large blocks if both pools support
  them. Separate stages and manual incremental bases omit that flag.
  Encrypted restart transfers keep using raw streams.

Connection reuse helps most when SSH setup takes a large fraction of
the transfer time. Compression saves little on incompressible data.
Both options preserve the normal snapshot GUID checks. If the link drops
during a handoff, follow the interrupted transfer procedure below.
The [two-host lab](../tests/migration-lab/README.md) compares the four
flag combinations using real SSH, ZFS and a timer-driven bhyve guest.

## Restart migration

For a maintenance window, stage a full send in advance. Keep the target
offline and unmodified. Substitute the exact snapshot suffix printed by
the first command for `stage1`.

```sh
vm migrate -1 -d fast devbox admin@node2
vm migrate -2 -i stage1 -d fast devbox admin@node2
```

The sender checks snapshot GUIDs for the guest and descendants. It
requests a normal shutdown and waits up to 120 seconds for the worker
and VMM to exit. A failed request, timeout, mismatch, rename failure
or unconfirmed remote start stops automatic cleanup. If the source
started out stopped, the destination remains stopped. Use `-n` to
inspect the target before a manual start.

After a start, verify the expected IP, service health and recent writes.
Keep the source off. Avoid `-x` during trials. It destroys the original
guest and its snapshot history immediately after a successful transfer,
before an operator can check services. Even a confirmed process start
does not establish application health.

## Experimental RAM pre-copy

Use disposable guests on an isolated network. The first implementation
requires matched amd64 Adamantium builds with `BHYVE_SNAPSHOT` in the
kernel, `WITH_BHYVE_SNAPSHOT` for userland and `vm set suspend=yes` on
both hosts. The preflight compares the kernel version, CPU model and
bhyve executable digest. Match CPU features and microcode independently.
Use the same firmware and guest device layout on both hosts.
Install matching snapshot-enabled `vmm.ko` builds as well. Older
checkpoints omit the guest floating-point and vector registers, which
cannot be reconstructed during restore.

Start with a running vm-bhyve guest using UEFI, a serial console,
VirtIO block and a bridged VirtIO NIC. Use regular disk files directly
in one unencrypted ZFS guest filesystem. Protect the underlying storage
and SSH connection. Checkpoints include all of RAM and may contain
private data. Allow space for a full RAM image, changed blocks, disk
growth and snapshot retention. Leave out passthrough, TPM, graphical
devices, ballooning, NVMe, host sharing and unsupported device backends.
Check the running instance directly with `bhyvectl --vm=devbox --check-snapshot`.

1. The sender creates a private `.vm-migration` directory. Its presence
   blocks another managed start. `--precopy` writes an inconsistent RAM
   image while the guest runs. The image has the full logical size of
   guest RAM. Long zero runs can remain sparse. The first ZFS stream
   arrives unmounted with
   `canmount=noauto`. Never boot this image.
2. After verifying the last running transfer, `--suspend-delta` stops vCPUs and
   devices, compares every byte and writes only changed 4 KiB pages.
   It saves the kernel, CPU and device state alongside RAM. The pause
   includes the full comparison, final ZFS send and restore. The final
   send skips the verbose size estimate while the guest is paused. ZFS can
   transfer larger records than the number of bytes rewritten.
3. The receiver checks the final snapshot GUID. A second ZFS query
   checks for zero subsequent writes, an unmounted dataset,
   `canmount=noauto` and the expected mountpoint. A missing or duplicate
   result stops the handoff. Once the checks pass, the receiver mounts
   the dataset and authorizes one restore with `bhyve -r`. The worker
   consumes the authorization before launch.
   The receiver waits for the worker, bhyve process and a successful
   `bhyvectl --get-vm-pid` reply. Updated Adamantium builds withhold
   that reply until guest time is restored and all vCPUs are released.
   The receiver then removes the staged files from the active target filesystem.
   No cold boot is attempted on failure.

For a live migration without `-Z`, the sender runs `zfs receive` and,
on success, `zfs get` over one SSH channel for each stream. This saves
one SSH round trip during the pause. A restricted SSH account must allow
both commands joined by `&&`. The initial copy exercises the same command
while the guest is running. The sender independently rechecks the base
before refreshing RAM or pausing the guest.

The sender checks both transfer exit statuses, the source dataset tree
and the exact snapshot name and GUID before authorizing resume over a
separate command. If the initial receipt is missing or inconsistent, the
guest keeps running. A failed final check leaves the suspended source
fenced. The receiver independently rechecks the GUID
under the lifecycle lock before mounting.

Confirm service health independently. A PID reply or a new bridge entry
cannot tell you that the guest completed any work. If a service stalls
after the manager confirms the move, keep the source blocked, preserve
the checkpoint and investigate the destination before taking recovery
action.

The [Linux application lab](../tests/migration-lab/README.md#keep-one-linux-tcp-session-open-through-migration)
checks a continuous TCP session, MAC learning and synced disk writes.
Use `send_ms` for the final transfer and `handoff_ms` for checks before
the resume request. Measure client interruption with `max_gap_ms`.

Early announcement is experimental and **off by default**. One
uncapped Linux trial timed out after both bridges moved the MAC and
the manager confirmed restore. The cause is unresolved. To test it
on a disposable guest, set `migration_early_announce="yes"` in its
configuration before starting migration. Only that explicit value
enables it. After claiming an incoming restore, the worker then
passes `-o migration.early_announce=true` to bhyve. A ready VirtIO NIC can
record its MAC location in the final checkpoint. If that address
matches the destination's TAP-backed NIC, bhyve broadcasts a RARP
before loading RAM. The open TAP can then queue packets while the
guest is paused. Its queue is finite and packets can still be lost.
An absent hint or a mismatched MAC skips this early announcement.
The normal resume announcement remains in place. Ordinary saved-state
restores do not request early announcement.

The bridge can move the MAC before a later restore failure. Keep the
source blocked if the destination fails or its status is uncertain.
Check `ifconfig bridge0 addr` on both hosts, substituting
the actual bridge name. The guest MAC should move to the uplink on the
source and the new TAP on the receiver. If traffic stalls, check the VLAN,
forwarding tables and any switch restrictions on moving a MAC address.

The source stays blocked after success. This is a local guard against a
second managed start. It cannot fence another host, prevent a direct
bhyve invocation, or provide quorum. Keep the destination under
exclusive control throughout the transfer. Use only `-d`, `-p`, `-M`, `-C`,
`-D`, `-W` and `-Z` with `-l`. An ordinary restart migration remains available separately.

### Rehearse a RAM restore before pausing

Use `-W` on a matched pair to exercise the receiver's RAM readers before the
source suspends. The preview checks the receiver protocol. It allocates
no guest RAM and leaves both datasets alone.

```sh
vm migrate -lDMCWp devbox admin@node2
vm migrate -lDMCW devbox admin@node2
```

The receiver checks the first snapshot GUID, the destination path and
mount properties, and the attempt recorded in the seed. It mounts that
snapshot read-only below a private directory in `/var/run/vm-bhyve`.
It reads the image through bhyve's restore workers into temporary anonymous
memory. It creates no VM, device or vCPU. The receiver releases that memory,
unmounts the snapshot and rechecks the dataset before returning the
snapshot name, GUID and byte count. The sender verifies this receipt and
checks the source and destination again. With `-D`, the running refresh
follows the rehearsal so changes made during the extra work can travel
before suspension.

Budget for guest RAM, 8 MiB of buffers and at least 128 MiB of host
reserve on the receiver. The rehearsal can warm the ZFS cache, evict
other data and extend the total transfer. It makes no reservation for
cutover. The final comparison covers all guest memory and the receiver
still loads the complete final image. Measure the longest service gap
with and without this option on the intended hosts.

If the rehearsal fails, the source stays in the seed phase. Inspect
`vm migrate recover status devbox` and the receiver's mount list before
cancelling the seed. After a crash, check for a leftover
`prepare.*/seed` snapshot mount under the runtime directory. Confirm
the dataset, snapshot name and absence of an active rehearsal before
unmounting that exact path. Never recursively delete a mountpoint.

### Packets waiting on the source TAP

Set `migration_preserve_rx="yes"` on a disposable guest **before its
original boot** to test carrying queued packets across the pause. Use
matching bhyve builds and the same configured MAC on both hosts. The
manager passes `-o migration.preserve_rx=true` on launch and restore.
This is independent of early announcement. Both default to off.

Capture is limited to the leading eight unicast frames addressed to a
ready VirtIO NIC on one raw TAP backend, up to 64 KiB total. It stops
at a frame for another address. Packets arriving after capture can
still be lost. The receiver checks each record before releasing the
guest. The guest can see retransmissions as well as carried packets.
If restore fails, keep the source blocked and inspect the receiver.

### Repeated data in a live transfer

Try `-Z` when a disk or RAM image contains repeated blocks several MiB
apart and network bandwidth limits the transfer. Both hosts need a
matching manager and a compatible `zstd` command. Preview the operation
with `-p`. The preview runs a small codec test on each host. It does
not read the guest's disk to estimate savings.

```sh
vm migrate -lMZp -d fast devbox admin@node2
vm migrate -lMZ -d fast devbox admin@node2
```

Zstandard replaces repeated byte sequences with references to earlier
bytes in the same stream. The sender uses level one, a single compression
thread and a 64 MiB history window. Budget extra memory for the codec
on both hosts in addition to the window. The decoder runs before
`zfs receive`. Each incremental send starts fresh. No history is shared
across guests, no dictionary is saved and pool deduplication stays
unchanged. ZFS incrementals already omit unchanged records.

Use `-C` with `-Z` to match bytes in the native compressed ZFS stream.
Compare both settings on representative data. Already compressed or
unique records can cost CPU and extra time for little benefit. On a
fast link, try `-lMC` first. For a write burst during the initial send,
`-lDMCZ` also adds the running refresh described below.

The sender checks the ZFS send, encoder and SSH exit statuses. The
receiver checks the decoder and ZFS receive statuses. When both peers
support `final-guid-v1`, the receiver returns the final snapshot name
and GUID with the successful receive. The sender checks them against
its own snapshot before requesting resume. This saves an SSH round
trip. Older Zstandard peers use a separate GUID query. The receiver
independently rechecks the GUID during resume in either case.

A truncated frame can fail its final check after a snapshot reaches
the destination.
Keep the receiver unmounted and follow the interrupted transfer procedure
if any stage fails.

### Refresh RAM while the guest runs

Try `-lD` when the guest writes a lot of RAM during a long initial send.
The extra transfer can reduce the amount left to send during the pause.
It also costs time, bandwidth and space for a third snapshot. Measure
both total time and service interruption with a representative workload.

```sh
vm migrate -lDp -d fast devbox admin@node2
vm migrate -lD -d fast devbox admin@node2
```

The source runs `bhyvectl --vm=devbox --check-precopy-track` during
preflight. This checks the running guest's devices and tracking support.
An unsupported source fails before creating a seed. The destination uses
the same restore protocol as `-l`.

1. The source uses `--precopy-track` for the first RAM image and sends
   the initial snapshot (`-s1`).
2. After checking the source, matching snapshot GUIDs and zero writes on
   the receiver, `--precopy-refresh` updates the seed using tracked pages.
   The source sends the resulting RAM and disk changes (`-s1b`). Both
   running images remain inconsistent and must stay unmounted on the peer.
3. The sender repeats the checks against `-s1b` before `--suspend-delta`.
   Tracking can miss writes from emulated devices. The paused comparison
   still checks all RAM before sending the final increment (`-s2`).

If the refresh or either running transfer fails, the manager stops
before suspension. Follow the incomplete pre-copy procedure below.

## Interrupted transfers and retirement

Run these read-only checks on the source. Repeat them on the destination
if its guest filesystem is already mounted. Leave an unmounted seed
unmounted. The status command reads local markers and never contacts the peer.

```sh
vm migrate recover status devbox
vm list
pgrep -lf bhyve
zfs list -t all
```

| Observation | Operator action |
| --- | --- |
| Preflight fails | Correct the listed incompatibility. An old peer returning just a datastore path needs an update |
| Incomplete pre-copy | Keep the receiver isolated and unmounted. If the original process is still serving traffic and the transfer has ended, use the cancellation procedure below |
| Suspend requested, no confirmed checkpoint | A lost reply can leave the source paused or stopped. Inspect both hosts, preserve both trees and keep the guard in place |
| Checkpoint files present | Record the attempt ID, source, destination and final snapshot GUIDs. A complete RAM image alone cannot establish which disks match it. Follow the checkpoint procedure below |
| Remote resume requested, outcome uncertain | Assume the destination may already be running. Keep the source blocked even if SSH failed |
| The destination is armed or has claimed the checkpoint | Inspect the destination log, disk writes and service state. Never rearm a consumed checkpoint or replay it over newer disk contents |
| Destination services and writes are verified | Retire the fenced source under the site's retention policy. Inventory all received migration snapshots with `zfs list -t snapshot`. Two snapshots (`-l`) or three (`-lD`) retain RAM after active files have been removed |

### Cancel a failed pre-copy

Only run the exact command suggested by `status` for the current attempt.
For example, if the reported attempt ID is `20270101123456-1234`, run

```sh
vm migrate recover cancel-seed devbox 20270101123456-1234
vm migrate recover status devbox
```

Cancellation checks the guest and lifecycle locks, source host, dataset
GUID, original bhyve PID and process start time. It refuses a suspend
attempt, a changed writer, unexpected files or symbolic links. It removes
only the incomplete local RAM file and its seed marker. The existing
guest continues running. Review retained snapshots and the isolated
destination separately before retrying against an empty target.

### Preserve a completed checkpoint

Keep both trees and identify the last writer before any recovery. For a
failed final send, compare the named final snapshot on each host using
the actual dataset and attempt ID. The final snapshot may be absent
if that send failed early.

```sh
zfs get -Hp -o name,value guid pool/vms/devbox@20270101123456-1234-s2
zfs get -Hp -o name,value written@20270101123456-1234-s2 pool/vms/devbox
```

Matching GUIDs establish a shared snapshot. Later metadata changes,
including the local handoff record, can increase the written count.
Neither check proves that the peer stayed offline. If the destination
has resumed, keep it as the sole writer and verify guest services.
If the outcome is uncertain, isolate both hosts from shared storage and
guest networks before investigating. When neither copy can be trusted,
restore an independent verified backup on an isolated host. The recovery
commands deliberately offer no local checkpoint replay or automatic failover.

Do not remove a migration guard just to boot a stopped copy. Never run
both copies with the same guest identity. The [Adamantium lab guide](https://github.com/AkitaLabsInc/Adamantium/blob/main/docs/VIRTUALIZATION.md)
covers continuity measurements and hardware qualification.

## Test checkpoint continuity on a disposable host

The optional [counter test](../tests/freebsd-migration-counter.inc) boots
a real 64 MiB bhyve guest with an 8 MiB VirtIO disk. Run it as root only
in an isolated amd64 FreeBSD lab with working hardware virtualization or
nested virtualization, a loaded snapshot-capable `vmm.ko`, and matching
`bhyve`, `bhyvectl` and `libvmmapi`. Follow the
[native test prerequisites](development.md) first.

Start in the vm-bhyve checkout. The example assumes the matching
Adamantium FreeBSD source tree is at `/usr/src`. Build the 65,536-byte
counter firmware in a temporary directory and opt in for one test run.

```sh
lab=$(mktemp -d)
cp /usr/src/tools/regression/vmm/snapshot-precopy/counter.S "$lab/"
(
    cd "$lab" || exit 1
    cc -c counter.S -o counter.o
    objcopy -O binary -j .text counter.o counter.bin
)
VM_MIGRATION_TEST_ROM="$lab/counter.bin" make test-freebsd
```

The fixture runs `vm migrate -lp` and `vm migrate -l` against two datasets
in the test pool. Local function calls stand in for SSH and the service
workers. The test uses real ZFS send/receive and bhyve suspend/restore.
The firmware publishes an incrementing register at guest physical address
`0x8000`. Check that the reported values increase from the received seed
to the suspended source and again in a fresh RAM copy after resume.
Success prints `migration-counter: ok`. The test checks the disk contents
and guest execution continuity on one host. Evaluate network transport,
cross-host CPU compatibility and application recovery separately.
