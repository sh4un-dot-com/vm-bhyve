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
