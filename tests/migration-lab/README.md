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
