# vm-bhyve

<img align="right" src="ui/vm-bhyve.svg" width="72" alt="vm-bhyve icon">

**Virtual machine, GPU workspace and service management for FreeBSD.**

[![GitHub release](https://img.shields.io/github/v/release/sh4un-dot-com/vm-bhyve?include_prereleases&label=release)](https://github.com/sh4un-dot-com/vm-bhyve/releases)
[![FreeBSD CI](https://github.com/sh4un-dot-com/vm-bhyve/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/sh4un-dot-com/vm-bhyve/actions/workflows/ci.yml)
[![FreeBSD amd64 and arm64](https://img.shields.io/badge/FreeBSD-amd64%20%7C%20arm64-AB2B28)](docs/getting-started.md#host-requirements)
[![BSD 2-Clause](https://img.shields.io/badge/license-BSD%202--Clause-blue)](LICENSE)

vm-bhyve manages bhyve guests through a shell-based command line and an optional KDE Plasma application. Install operating systems, deploy cloud images, move dedicated PCI devices between the host and guests, manage ZFS recovery points, and measure the performance of a running workspace from one interface.

**1.8.0 Beta 1** is the first public beta of this fork, bringing desktop virtualization, GPU workspaces, cloud provisioning, ZFS management and performance tools together for FreeBSD workstations and headless hosts.

The workstation installer has a separate test cycle. If your image already
includes vm-bhyve, [check the installed manager and datastore](docs/getting-started.md#freebsd-workstation-installer)
before installing from source. See the [host validation record](https://github.com/AkitaLabsInc/Adamantium/blob/main/tools/regression/bsdinstall/VALIDATION.md)
for installer revisions, known issues and hardware coverage.

[Download Beta 1](https://github.com/sh4un-dot-com/vm-bhyve/releases/tag/v1.8.0-beta.1) · [Quick start](#quick-start) · [Documentation](#documentation) · [Beta feedback](https://github.com/sh4un-dot-com/vm-bhyve/issues/new/choose)

![Plasma guest manager displaying bridged and SLIRP guests, device state and graphical console endpoints](docs/images/plasma-guests.png)

[Cloud deployment](docs/images/plasma-cloud-deploy.png) · [GPU wizard](docs/images/plasma-gpu-wizard.png) · [Profile preview](docs/images/plasma-profile-plan.png) · [Snapshots](docs/images/plasma-snapshots.png) · [Performance](docs/images/plasma-performance.png)

## What's new on this fork

| Capability | What you can do |
| --- | --- |
| **Host readiness and capacity** | Diagnose firmware, VMM, IOMMU, TPM, guest configuration, networking and storage with `vm doctor`. Inspect the actual VMM CPU ceiling with `vm limits`. |
| **KDE Plasma** | Manage guests, profiles, media, PCI devices, snapshots and jails. Open serial consoles, graphical installers, SSH, RDP and Moonlight sessions. Receive tray notifications as state changes. |
| **Verified provisioning** | Discover current upstream installation media, verify downloads, and deploy Debian, Ubuntu or FreeBSD cloud guests with SSH keys and NoCloud configuration. |
| **Larger guests** | Choose editable CPU, memory and disk sizes, including workstation and high-capacity templates. Provision for amd64 or arm64 using host-compatible media. |
| **Flexible networking** | Use standard bridges, existing bridges, virtual switches, or SLIRP user-mode NAT with DHCP, DNS and explicit port forwards on FreeBSD 15.1+. |
| **FreeBSD workstation integration** | Detect the modern bhyve configuration schema, use native VirtIO acceleration, reclaim unused guest RAM, configure individual USB/HID devices, and open local VirtIO GPU or IVSHMEM displays in the companion viewer. Share device, storage and sleep reservations with the workstation. |
| **GPU workspaces** | Discover GPU and USB controller groups, generate a passthrough profile, preview device ownership and resource changes, and apply a serialized transition with recovery on failure. |
| **Performance management** | Plan CPU affinity, NUMA preferences and host resource reserves, inspect live metrics, compare workload samples, tune virtio networking and test storage or connections. |
| **ZFS recovery and replication** | Browse snapshots, configure retention, create linked clones, reuse verified cloud-image bases and send full or incremental backups to another ZFS host. |
| **[Live migration and snapshots](#live-migration-and-snapshots)** | Move a running guest between compatible Adamantium hosts or capture its memory and disks locally. Experimental in the development branch. |
| **Service jails** | Start, stop, restart, inspect and open consoles for configured native FreeBSD and Bastille jails. Include service jails and RCTL limits in workspace management. |
| **Automation** | Consume JSON or escaped TSV, subscribe to state changes, export Ansible inventory and manage tagged machines through the CLI. |

## Quick start

The following installation and setup commands are for a FreeBSD host. Use an administrative shell or the site's configured privilege mechanism, such as `doas`. The beta is distributed as a source release, including the command-line tools, templates, catalog, Qt source and documentation.

### Download the beta

Download the versioned source archive and checksum from [the Beta 1 release](https://github.com/sh4un-dot-com/vm-bhyve/releases/tag/v1.8.0-beta.1). Verify the archive before extracting it.

```sh
fetch https://github.com/sh4un-dot-com/vm-bhyve/releases/download/v1.8.0-beta.1/vm-bhyve-1.8.0-beta.1.tar.gz &&
    fetch https://github.com/sh4un-dot-com/vm-bhyve/releases/download/v1.8.0-beta.1/SHA256SUMS &&
    sha256sum -c SHA256SUMS &&
    tar -xzf vm-bhyve-1.8.0-beta.1.tar.gz
```

### Install

After checksum verification and extraction, run the following from the source directory as an administrator.

```sh
cd vm-bhyve-1.8.0-beta.1
make install-core
vm version
vm doctor
vm limits
```

The CLI reports `v1.8.0-beta.1`. Install the Plasma component with `make install-ui`, or use `make install` for both components. The [installation guide](docs/getting-started.md#install-from-source) covers dependencies, Git checkouts, custom prefixes, staging and upgrades.

### Initial configuration

The following setup uses an existing ZFS pool named `zroot`.

```sh
zfs create zroot/vm
sysrc vm_enable=YES
sysrc vm_dir=zfs:zroot/vm
vm init
vm doctor
```

The initializer prepares the configuration, templates, image stores and profiles. Installed templates are available automatically and local template overrides take precedence.

### Create your first guest

Choose a networking path that fits your host.

**Wired LAN or an existing bridge**

Configure a switch named `public` using the [virtual switch guide](docs/networking.md#virtual-switches). The following commands attach a dedicated, unaddressed Ethernet interface to that switch.

```sh
vm switch create public
vm switch add public em1
vm switch list
```

Replace `em1` with your actual dedicated interface. If the host shares its management interface with guests, configure the bridge from a local console and place host IP configuration on the bridge. FreeBSD 15 deprecates IP addresses on bridge members. [FreeBSD networking guidance](https://docs.freebsd.org/en/books/handbook/advanced-networking/#network-bridging)

On amd64, install the current FreeBSD release using the catalog.

```sh
vm os show freebsd
vm os install freebsd myguest
vm console myguest
```

**Bridge-free networking on FreeBSD 15.1+**

Install the SLIRP library. On amd64, install the UEFI firmware for Linux and Windows guests.

```sh
pkg install libslirp qemu-tools bhyve-firmware
vm limits
vm os deploy -b slirp -H 'tcp:127.0.0.1:2222-:22' \
    -c 4 -m 8G -s 48G -k /home/alex/.ssh/id_ed25519.pub debian devbox
vm list -a
```

Use your actual public key path and an unused host port. After cloud-init has configured SSH, connect from your desktop account.

```sh
ssh -p 2222 debian@127.0.0.1
```

On arm64, install `u-boot-bhyve-arm64` in place of the amd64 firmware and use the architecture-aware cloud deployment command. See [guest operating systems](docs/guests.md#guest-operating-systems) and [SLIRP networking](docs/networking.md#bridge-free-networking-with-slirp).

## KDE Plasma

The optional application provides nine pages for guests, profiles, catalog, devices, snapshots, jails, diagnostics, performance and application information. Install the Qt binding for the system Python, Polkit and the KDE authentication agent before running `make install-ui`.

Launch **vm-bhyve** from the System menu or run `vm-bhyve-plasma` as your desktop user. The **Authorize** button opens the desktop authentication dialog. The tray starts at login on KDE and continues monitoring when the window is closed. Its Guests and Workspaces menus open graphical consoles, start guests and review workspace transitions. Add the **Virtual Machines** widget (org.freebsd.vmbhyve) to any Plasma panel for live guest status and quick controls. The companion FreeBSD desktop installer places it once in the primary panel containing the system tray. A single session-bus service supplies both launchers and keeps idle suspend inhibited while guests or workspace operations are active. Workstation Settings opens the native hardware, power, reserved hibernation storage and recovery controls.

The [Plasma guide](docs/getting-started.md#kde-plasma) describes packages, authentication, page actions, progress, notifications and troubleshooting.

## Explore the features

### Guest operating systems

```sh
vm os list
vm os versions
vm os show debian-cloud
vm limits -J
vm os deploy -N -c 8 -m 16G -s 128G -k /home/alex/.ssh/id_ed25519.pub debian workstation
```

The catalog includes BSD and Linux installers, Windows 11 media guidance, and verified amd64 and arm64 cloud images. The Catalog page provides resource presets, datastore and NAT selection, SSH key selection and graphical installer launch. The `-N` flag lets you inspect a new cloud guest before its first start.

See [guest provisioning and templates](docs/guests.md) for the complete catalog, custom entries, cloud-init, Windows TPM, arm64 and larger template sizes.

<a id="virtual-machine-templates"></a>
<a id="creating-virtual-machines"></a>
<a id="using-cloud-images"></a>
<a id="using-cloud-init"></a>
<a id="editing-cloud-init-configuration"></a>
<a id="adding-custom-disks"></a>
<a id="windows-support"></a>
<a id="arm64-support"></a>
<a id="instant-cloud-vms"></a>
<a id="larger-guests-and-host-capacity"></a>

### Desktop profiles and GPU handoff

```sh
vm device wizard
vm profile list
vm profile plan gaming
vm perf plan gaming
```

Use the GPU wizard to build a profile for a stopped guest, and edit the shipped profiles with your real guest names and PCI group members. The preview identifies proposed shutdowns, starts, snapshots, device handoffs, resource estimates and validation failures before you apply it.

For example, a host can keep its own GPU and USB controller while a gaming guest receives a second GPU and dedicated USB controller. Return to the desktop profile after the workload. Use the guest's physical GPU outputs or Sunshine/Moonlight for the display path.

On [Adamantium](https://github.com/AkitaLabsInc/Adamantium), use `vm desktop features -T` to inspect the running kernel and bhyve capabilities. The Plasma manager exposes native display and memory settings, launches the native viewer for local sockets, and coordinates guest-agent shutdown before host sleep. Use the live memory balloon action to inspect reclamation counters and adjust an unwired running guest. The workstation installer can bundle this source checkout. See [workspace profiles, PCI passthrough and jails](docs/workspaces.md) for native settings, device assignments and recovery.

<a id="host-diagnostics-and-profile-previews"></a>
<a id="gpu-passthrough-wizard"></a>
<a id="vulkan-and-proton"></a>

### Performance manager

```sh
vm perf audit
vm perf sample devbox
vm perf storage
vm perf nics devbox
```

Plan CPU and memory allocation using the host CPU topology. Collect before-and-after workload measurements, inspect network and storage paths, configure Moonlight presets and import guest frame-time captures. The [performance guide](docs/performance.md) explains the measurement tools, topology, tuning options and their prerequisites.

<a id="measure-performance-before-and-after-tuning"></a>
<a id="streaming-audio-and-networking"></a>
<a id="fast-storage-and-cloud-deployment"></a>
<a id="sunshine-and-moonlight-streaming"></a>

### Snapshots and backups

```sh
vm snapshot list
vm perf bases
```

Create stopped-guest restore points, linked clones and automatic snapshot policies. Replicate full and incremental snapshots over SSH to a dedicated NAS dataset. See [storage and recovery](docs/storage.md) for prerequisites, stopped-state checks, retention, backup and restore procedures.

<a id="snapshot-history-retention-and-nas-backups"></a>

### Live migration and snapshots

In [five timed migrations](https://github.com/AkitaLabsInc/Adamantium/blob/main/docs/VIRTUALIZATION.md#timing-the-receiver) between nested FreeBSD hosts, a Linux service kept its TCP connection open in every trial. Independent disk checks verified **all 278 writes**. The longest gap between replies ranged from 1.023 to 1.720 seconds across the trials. Consistent subsecond recovery and physical host validation remain open.

- **[Live migration](docs/migration.md#experimental-ram-pre-copy)** copies RAM and disks while the guest runs. The guest pauses for the final changes, then resumes on the destination after both hosts verify the snapshot identity.
- **[Live snapshots](docs/storage.md#capture-a-running-guest-with-memory)** capture RAM, CPU and device state alongside the disks. The original guest resumes once. Later, you can [recover the disks](docs/storage.md#recover-disks-from-a-live-checkpoint) into a separate, stopped guest without replaying saved memory.

Both features are experimental in the development branch. Use matching snapshot-enabled amd64 Adamantium builds with `vm set suspend=yes` and a disposable UEFI guest with file-backed disks on one unencrypted ZFS filesystem. Leave out PCI passthrough. Protect the checkpoints because they contain guest memory.

These preflight checks leave the guest running and create no checkpoint.

```sh
vm migrate -lp -d fast devbox admin@node2
vm snapshot create -lp devbox@before-test
```

[Reproduce the TCP and disk checks](tests/migration-lab/README.md#keep-one-linux-tcp-session-open-through-migration) · [Test local snapshot recovery](tests/migration-lab/README.md#capture-and-resume-a-local-snapshot)

### Guest networking, remote access and Ansible

```sh
vm switch list -J
vm list -J -a
vm inventory --list
vm watch -v -j -n 1
```

The manager uses guest IP discovery and SLIRP forwarding endpoints for remote connections, and provides native and Bastille jail lifecycle controls. The [networking guide](docs/networking.md) covers KRDC, SSH, RDP and NAT. The [workspace guide](docs/workspaces.md#service-jails) covers jails, and the [automation reference](docs/automation.md) covers structured output and inventory.

<a id="virtual-switches"></a>
<a id="bridge-free-networking-with-slirp"></a>
<a id="day-to-day-workspace-management"></a>
<a id="jails-and-notifications"></a>
<a id="machine-readable-output-and-tests"></a>
<a id="autocomplete"></a>

## Documentation

| Guide | Scope |
| --- | --- |
| [Getting started](docs/getting-started.md) | Requirements, installation, upgrades, datastore initialization, diagnostics, Plasma setup and operation |
| [Guests and catalog](docs/guests.md) | ISO installation, cloud deployment, templates, larger guests, cloud-init, Windows 11 and arm64 |
| [Networking](docs/networking.md) | Bridges, VLANs, VALE, SLIRP, MTU, discovery and remote connections |
| [Workspaces and jails](docs/workspaces.md) | PCI groups, GPU wizard, profile previews, transitions, recovery, jails and GPU compatibility |
| [Storage and recovery](docs/storage.md) | Datastores, live snapshots, disk recovery, retention, linked clones and NAS replication |
| [Migration](docs/migration.md) | Preflight, staged restart, experimental live migration and interrupted transfers |
| [Performance and streaming](docs/performance.md) | CPU/NUMA tuning, resource limits, metrics, benchmarks, Sunshine, Moonlight and PipeWire |
| [Automation](docs/automation.md) | CLI contracts, JSON/TSV, watch streams, inventory, tags, authentication and completion |
| [Development and validation](docs/development.md) | Architecture, tests, CI, packaging and documentation standards |
| [Changelog](CHANGELOG.md) | Release changes, compatibility and upgrade considerations |

The installed command and configuration reference is `man vm` ([source](vm.8)). For command syntax use `vm help <command>` or `vm <command> --help`. The annotated [configuration reference](sample-templates/config.sample) and [sample templates](sample-templates/) are shipped with the application. The [upstream wiki](https://github.com/freebsd/vm-bhyve/wiki) remains useful for historical configurations.

## Compatibility and verification

<a id="support-lifecycle"></a>
<a id="optional-dependencies"></a>

The code supports amd64 and arm64 with architecture-specific loaders. The automated native FreeBSD CI matrix covers the 14 and 15 branches on amd64 and the 15 branch on arm64. SLIRP requires the NAT-capable bhyve helper and library available with FreeBSD 15.1 and later. GPU handoff, graphical consoles, TPM and guest suspend depend on the host implementation and hardware. Follow the [FreeBSD release lifecycle](https://www.freebsd.org/releases/) when choosing a host release.

```sh
make test-shell
make test-ui
make test-docs
make test-freebsd
mandoc -Tlint vm.8
```

Shell fixtures and offscreen Qt tests can run on Linux. The native integration test uses disposable ZFS and jail resources and requires root on FreeBSD. Real hardware validation is required for PCI reset, live guest boot, GPU rendering, VR and streaming latency. See [development and validation](docs/development.md#test-matrix) for the scope of each suite.

## Beta feedback and contributions

We welcome compatibility reports, bug reports and suggestions from FreeBSD users testing the beta. Include the output of `vm version`, your FreeBSD release and architecture, the guest OS and the relevant diagnostic or operation output. For passthrough or streaming reports, include the GPU model, driver and workload.

- [Report a problem or share a compatibility result](https://github.com/sh4un-dot-com/vm-bhyve/issues/new/choose)
- [Read the development and validation guide](docs/development.md)
- [Review changes in Beta 1](CHANGELOG.md)

## About

vm-bhyve originated with Matt Churchyard, with later work from Koichiro Iwao (metalefty) and the contributors to [freebsd/vm-bhyve](https://github.com/freebsd/vm-bhyve). Their history is the base of this repository. SLIRP support draws on [amutu/vm-bhyve](https://github.com/amutu/vm-bhyve/commit/d14d02fd0cd39bb5d3ea02b3de132c89337c2184). The development history also includes work from [runhyve](https://github.com/runhyve/vm-bhyve) and [leo-21](https://github.com/leo-21/vm-bhyve).

Licensed under the [BSD 2-Clause License](LICENSE).
