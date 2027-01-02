# Compare migration over a private virtual link

Run this optional lab on Linux with Intel KVM, nested VMX, QEMU,
Python 3, xorriso, ssh-keygen, a C compiler and GNU objcopy. Allow
about 6 GiB for two FreeBSD systems and temporary space for a staging
tree and ISO. Run as an ordinary user with KVM access.

Set the following absolute paths before launching from the repository root.

* `BASE` is a clean FreeBSD amd64 staging tree with `boot/cdboot`, a kernel,
  matching ZFS and VirtIO support, OpenSSH and base utilities. Use a
  disposable build tree without user data, SSH keys or local startup hooks.
* `BUILD` contains matching FreeBSD `bhyve`, `bhyvectl`, `libvmmapi.so.7`,
  `vmm.ko` and the manager's `vm-lockfd`. Enable `BHYVE_SNAPSHOT` in the
  kernel build and `WITH_BHYVE_SNAPSHOT=yes` for userland. The base
  libraries, including lib9p, must match this build.
* `SRC` is the Adamantium source tree containing the guest firmware at
  `tools/regression/vmm/snapshot-precopy/pit.S`.

```sh
BASE=/path/to/stage BUILD=/path/to/binaries SRC=/path/to/freebsd-src \
    RTT_MS=40 sh tests/migration-lab/run.sh
```

The launcher creates a private temporary directory and a read-only ISO.
Each boot uses its own memory-backed ZFS pool. Two Unix socket pairs
connect the virtual NICs. Python delays each direction by half of
`RTT_MS` (0 through 100). There is no connection to an external network.
The test generates temporary SSH keys and pins the receiver key. Never
attach an external network or host disk to these guests. The ISO and
keys are removed when the launcher exits.

The test runs `vm migrate` with `-l`, `-lM`, `-lC` and `-lMC`. Each mode
uses a fresh guest with one vCPU, 64 MiB RAM and a repetitive 16 MiB
disk on LZ4 storage. The sender and receiver run the manager's actual
migration protocol. The [fixture](vm) supplies the lab configuration,
worker status and counter firmware launch in place of installed guest
services. It checks the suspend exit code, source guard, disk checksum,
destination restore claim, timer progress and private socket cleanup.

Look for `PAIR PASS`. The `real` row measures elapsed command time.
`PAIR BYTES` measures outbound virtual NIC traffic, including SSH and
network headers. `PAIR AUTH` counts accepted logins for migration only.
`PAIR PIT` gives the stopped and restored timer counts. Vary test order
in [compare.sh](compare.sh) when collecting repeated measurements.
This workload favors compression. Test real guest workloads and measure
their service interruption independently.

## Compare tracked pre-copy

Set `TRACK=1` to add `-lDMC` to the timer runs. This requires the tracking
ioctl, hardware accessed and dirty bits and the matching bhyvectl
commands. `PAIR REFRESH` shows the counters in the received seed, the
received live increment and the suspended source image.

For a repeatable write burst, build the FreeBSD amd64 helper against the
matching development headers on your FreeBSD build host. Copy the
resulting `burst` executable into `BUILD` alongside bhyve.

```sh
cc -O2 -o burst /usr/src/tools/regression/vmm/snapshot-precopy/burst.c
```

Then run the following on the Linux lab host with the paths above set.

```sh
TRACK=burst RTT_MS=40 sh tests/migration-lab/run.sh
```

This selects `burst.S` and runs only `-lMC` and `-lDMC`. After seeding,
the fixture triggers 16 MiB of guest CPU writes and a separate write
through a host mapping. It checks all pattern words, the host marker and
counter progress after restore. The intermediate live image must contain
the pattern and still lack the host marker. The final scan picks it up.

`PAIR CUTOVER BYTES` counts source NIC traffic from just before
`--suspend-delta` until the migration command returns. It includes
protocol overhead and remote launch confirmation. Compare with
`PAIR BYTES` for the whole command. Neither counter measures application
downtime. The extra transfer can increase total traffic and elapsed time.

## Compare repeated and unique data

Set `DISK=repeat` for four copies of the same 4 MiB random block or
`DISK=unique` for 16 MiB of independent random bytes. The fixture
generates one disk per run and reuses its contents for each mode. This
lets you measure repetition across ZFS records even when each record
compresses poorly on its own. The default `DISK=text` keeps the original
compressible text pattern.

With either random pattern, the timer test compares `-lMC` with `-lMCZ`.
Adding `TRACK=1` or `TRACK=burst` selects `-lMC`, `-lDMC` and `-lDMCZ`.
Use `RATE_MBIT` to cap the private relay in each direction in decimal
megabits per second. Zero leaves the rate uncapped. The relay paces
socket bytes, including framing, and adds half the requested RTT in
each direction. Very slow settings can exceed the 210-second lab timeout.

## Observe the guest execution gap

On FreeBSD amd64, compile the observer from this repository and copy the
executable into `BUILD` next to the other FreeBSD binaries.

```sh
cc -O2 -o progress tests/migration-lab/progress.c
```

On Linux, set the paths above and run both workloads.

```sh
PROGRESS=1 DISK=repeat TRACK=burst RATE_MBIT=20 RTT_MS=40 sh tests/migration-lab/run.sh
PROGRESS=1 DISK=unique TRACK=burst RATE_MBIT=20 RTT_MS=40 sh tests/migration-lab/run.sh
```

Each host samples the guest counter at GPA `0x8000` about every 25 ms
and sends changes over a dedicated virtual serial port. The outer host
timestamps both channels with one monotonic clock. `PAIR GAP` reports
the mode, milliseconds between the last observed source change and the
first destination value above the saved counter, then the number of
samples on each side. Loading the checkpoint alone cannot count as
progress. The test rejects overlapping, stalled or incomplete readings.
Sampling, scheduling and serial delivery add uncertainty. Measure
application availability separately with an external workload.

## Keep one Linux TCP session open through migration

The application test boots one disposable Linux guest per invocation.
Use a FreeBSD staging root with TAP support, `if_bridge`, `bridgestp`
and `nmdm`. Copy the matching `BHYVE_UEFI.fd` into `BUILD`. Compile
the observer and disk verifier on FreeBSD amd64 and put the resulting
`migration` binary in the same directory.

```sh
cc -O2 -Wall -Wextra -o migration /usr/src/tools/regression/vmm/linux-smoke/migration.c
```

On Linux, follow the [image prerequisites](https://github.com/AkitaLabsInc/Adamantium/tree/main/tools/regression/vmm/linux-smoke)
and use a new output directory. Export `BASE`, `BUILD` and `SRC` as above.

```sh
BHYVE_MIGRATION=1 sh "$SRC/tools/regression/vmm/linux-smoke/make-image.sh" /tmp/lab-linux
cp /tmp/lab-linux/linux-boot.raw "$BUILD/"
for mode in lMC lDMC lDMCZ; do
    APP="$mode" RATE_MBIT=20 RTT_MS=40 sh tests/migration-lab/run.sh || break
done
```

`APP` selects one of `l`, `lM`, `lMC`, `lDMC`, `lMCZ` and `lDMCZ`.
Leave `TRACK`, `PROGRESS` and `DISK` unset. Use only the lab's private
network and disks. By default the guest has one vCPU, 384 MiB of RAM, a boot image,
a 4 MiB scratch disk and a VirtIO NIC. Both FreeBSD hosts bridge their
private link and TAP with MAC learning enabled. The sender stays at
`192.0.2.2` as the observer and the guest keeps `192.0.2.3`. Requests
are local to the sender before migration and cross the relay afterward.

For a two-vCPU check, rebuild the migration EFI image and FreeBSD observer
from the matching source. Run one of the following with the paths above.

```sh
APP=lDMC APP_CPUS=2 RTT_MS=0 sh tests/migration-lab/run.sh
APP=lDMCZ APP_CPUS=2 RATE_MBIT=20 RTT_MS=40 sh tests/migration-lab/run.sh
```

The Linux worker alternates between CPUs 0 and 1 on consecutive writes.
The lab requires a `PAIR SMP` console marker with the expected run ID
and record count, in addition to the usual readbacks. An old guest image
or a guest that booted only one CPU fails this check. The two virtual
hosts still have two CPUs each.

To compare the effect of ZFS record size on small writes, set
`APP_RECORDSIZE` to a power of two from `4K` through `128K`. This setting
applies only to the newly created disposable guest dataset. Leave it
unset to inherit the pool setting. `PAIR RECORDSIZE` reports bytes.

```sh
for size in 128K 16K; do
    APP=lDMCZ APP_RECORDSIZE="$size" RATE_MBIT=20 RTT_MS=40 sh tests/migration-lab/run.sh || break
done
```

Compare total traffic, cutover traffic and the longest acknowledgement
gap across repeated trials. Smaller records can reduce the amount
rewritten for each dirty page while increasing work in the initial send.

The observer issues about ten requests per second, one at a time. Each
reply follows a synced 4 KiB write. Migration starts after at least five
replies. A timeout, disconnect, wrong reply or failed readback fails the
run. The guest reads back every record after eight more requests issued
after the source stops and the manager confirms restore.

* `APP PASS` reports the count, longest gap between acknowledgements,
  requests taking over one second, post-restore count and a fresh run ID.
  TCP retransmission, scheduling and the request interval affect this gap.
* `APP TCP` reports packets retransmitted by the sender over the whole
  connection up to the final write, when FreeBSD exposes this counter.
* `PAIR CUTOVER BYTES` counts source NIC bytes from just before the
  suspend request until the migration command returns. This includes
  SSH traffic and any application traffic after the guest resumes.
* `PAIR MAC` confirms the guest MAC moved from the sender's TAP to its
  uplink and that the receiver learned it on its own TAP.
* `APP VERIFY` confirms an independent check of every acknowledged
  record in the stopped receiver's disk file using the same count and ID.
  `PAIR PASS` also requires the boot image checksums to match.

### Diagnose a lost reply

`APP LINK` summarizes the outer relay's observations without sending any
probes. It counts guest RARP announcements and TCP frames in each
direction, including ACK-only frames. The two times are milliseconds
relative to the first RARP at the relay, or `na` when unavailable. The
relay uses the outer host's monotonic clock. Compare intervals separately
from the sender timeline below. A relayed frame may still be waiting
in a virtual NIC, bridge or TAP.

On failure, `APP FRAME` shows up to 32 recent matching frames with
direction, TCP flags, application byte count and sequence and ACK
offsets relative to the first observed frame in each direction. No
payloads are logged. Repeated bytes at the same sequence offset without
return traffic indicate a different failure from a transport ACK
followed by a missing application reply.

The observer prints `APP FAILURE` on a failed exchange before closing
the socket. Check the record, operation, elapsed time, outstanding TCP
bytes and retransmission count. Then compare TAP counters, active and
stopped CPUs, instruction pointers and guest console output. Preserve
the failed trial even if the manager reported a successful resume.

### Interpret the sender timeline

The lab uses one monotonic clock on the sender for all application
timings. `APP PHASES` reports consecutive intervals in milliseconds.

| Field | Interval |
| --- | --- |
| `suspend_ms` | Suspend request through final RAM comparison and save |
| `prepare_ms` | End of suspend to launch of the final receive command |
| `send_ms` | Final receive over SSH, including the stream and receiver work |
| `handoff_ms` | End of receive through source checks to the resume request |
| `restore_to_mac_ms` | Resume request to the first observation of the guest MAC on the uplink |

`APP FROM_PAUSE` uses the suspend request as time zero. It reports the
MAC move and the return of the remote resume command separately. The
last three fields locate the previous acknowledgement, request and
reply for the longest gap. A negative value precedes the suspend request.
The watcher polls the bridge about every 50 ms. It can see the MAC move
before the guest runs or after a reply arrives. Use `max_gap_ms` to
measure the interruption observed by the client.

Early TAP announcement defaults to off. Set `APP_EARLY=1` to add
`migration_early_announce=yes` to the disposable guest. The destination
checks this setting after claiming the restore. `PAIR EARLY` records
the selected policy. With matching devices, `restore_to_mac_ms` can
then end before the RAM read even starts. Use this interval only to
measure forwarding changes. Retain failed trials alongside successful
timings. A timeout after the manager confirms restore is a failure.

```sh
for early in 0 1; do
    APP=lDMCZ APP_EARLY="$early" RATE_MBIT=20 RTT_MS=40 sh tests/migration-lab/run.sh || break
done
```

The scratch image holds 1,024 records. Allow for that limit and the
60-second per-I/O timeout when choosing the link rate. The memory-backed
pools test transfer consistency. They cannot establish durability after
power loss.
