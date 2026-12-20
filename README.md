# vm-bhyve

**Virtual machine, GPU workspace and service management for FreeBSD.**

vm-bhyve manages bhyve guests through a shell-based command line and an optional KDE Plasma application. Install operating systems, deploy cloud images, move dedicated PCI devices between the host and guests, manage ZFS recovery points, and measure the performance of a running workspace from one interface.

This fork extends the original vm-bhyve project for FreeBSD desktops, gaming and development workstations, and headless virtualization hosts. It retains the lightweight configuration files, virtual switches, serial consoles, datastores and rc.d integration of upstream vm-bhyve.

## What's new on this fork

| Capability | What you can do |
| --- | --- |
| **Host readiness and capacity** | Diagnose firmware, VMM, IOMMU, TPM, guest configuration, networking and storage with `vm doctor`. Inspect the actual VMM CPU ceiling with `vm limits`. |
| **KDE Plasma** | Manage guests, profiles, media, PCI devices, snapshots and jails. Open serial consoles, graphical installers, SSH, RDP and Moonlight sessions. Receive tray notifications as state changes. |
| **Verified provisioning** | Discover current upstream installation media, verify downloads, and deploy Debian, Ubuntu or FreeBSD cloud guests with SSH keys and NoCloud configuration. |
| **Larger guests** | Choose editable CPU, memory and disk sizes, including workstation and high-capacity templates. Provision for amd64 or arm64 using host-compatible media. |
| **Flexible networking** | Use standard bridges, existing bridges, virtual switches, or SLIRP user-mode NAT with DHCP, DNS and explicit port forwards on FreeBSD 15.1+. |
| **GPU workspaces** | Discover GPU and USB controller groups, generate a passthrough profile, preview device ownership and resource changes, and apply a serialized transition with recovery on failure. |
| **Performance management** | Plan CPU affinity, NUMA preferences and host resource reserves, inspect live metrics, compare workload samples, tune virtio networking and test storage or connections. |
| **ZFS recovery and replication** | Browse snapshots, configure retention, create linked clones, reuse verified cloud-image bases and send full or incremental backups to another ZFS host. |
| **Service jails** | Start, stop, restart, inspect and open consoles for configured native FreeBSD and Bastille jails. Include service jails and RCTL limits in workspace management. |
| **Automation** | Consume JSON or escaped TSV, subscribe to state changes, export Ansible inventory and manage tagged machines through the CLI. |

## Quick start

These commands use the current source checkout and assume a root shell on a FreeBSD host. Choose an existing pool and an unused dataset name, or use an ordinary directory as described in the [installation guide](docs/getting-started.md). For commands executed from an administrator's desktop, use the site's configured privilege mechanism, such as `doas`.

### Install

```sh
make install-core
vm version
vm doctor
vm limits
```

Install the Plasma component with `make install-ui`, or use `make install` for both components. The [installation guide](docs/getting-started.md#install-from-source) covers dependencies, custom prefixes, staging and upgrades.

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

![Plasma guest manager displaying bridged and SLIRP guests, device state and graphical console endpoints](docs/images/plasma-guests.png)

*Illustrative capture from the current Qt application with synthetic host and guest data.*

Launch **vm-bhyve** from the System menu or run `vm-bhyve-plasma` as your desktop user. The **Authorize** button opens the desktop authentication dialog. The tray starts at login on KDE and continues monitoring when the window is closed.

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

See [workspace profiles, PCI passthrough and jails](docs/workspaces.md), including hardware limitations and recovery procedures.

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
| [Storage and recovery](docs/storage.md) | Datastores, tiers, snapshots, retention, linked clones, NAS replication and migration |
| [Performance and streaming](docs/performance.md) | CPU/NUMA tuning, resource limits, metrics, benchmarks, Sunshine, Moonlight and PipeWire |
| [Automation](docs/automation.md) | CLI contracts, JSON/TSV, watch streams, inventory, tags, authentication and completion |
| [Development and validation](docs/development.md) | Architecture, tests, CI, packaging and documentation standards |
| [Changes in development](CHANGELOG.md) | New capabilities, compatibility changes and upgrade considerations |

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

## About

vm-bhyve originated with Matt Churchyard, with later work from Koichiro Iwao (metalefty) and the contributors to [freebsd/vm-bhyve](https://github.com/freebsd/vm-bhyve). Their history is the base of this repository. SLIRP support draws on [amutu/vm-bhyve](https://github.com/amutu/vm-bhyve/commit/d14d02fd0cd39bb5d3ea02b3de132c89337c2184). The development history also includes work from [runhyve](https://github.com/runhyve/vm-bhyve) and [leo-21](https://github.com/leo-21/vm-bhyve).

Licensed under the [BSD 2-Clause License](LICENSE).
