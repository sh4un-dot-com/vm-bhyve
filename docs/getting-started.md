# Installation and day-to-day operation

[Documentation home](../README.md#documentation) · [Guests and catalog](guests.md) · [Networking](networking.md)

## Host requirements

Run vm-bhyve on a FreeBSD host with bhyve virtualization support enabled in firmware. Guest creation and inspection depend on the host's installed kernel, firmware, available memory and storage. For PCI passthrough, use hardware with IOMMU support and inspect the actual PCI topology.

| Host | Boot and networking considerations |
| --- | --- |
| FreeBSD 14.x amd64 | Native CI coverage. Use bhyveload, UEFI or legacy GRUB as appropriate. Standard virtual switches are available. |
| FreeBSD 15.x amd64 | Native CI coverage. Review bridge IP configuration during upgrades. For SLIRP use 15.1+ with the required helper and library. |
| FreeBSD 15.x arm64 | Native CI coverage. Install the arm64 U-Boot ROM and use the compatible cloud catalog. Use serial consoles and confirm device support. |
| MidnightBSD | The host version is translated to the corresponding FreeBSD feature level. Inspect `vm doctor` and the installed bhyve capabilities. |

The CI matrix describes automated coverage. Check FreeBSD's [supported releases](https://www.freebsd.org/releases/) and [virtualization requirements](https://docs.freebsd.org/en/books/handbook/virtualization/#virtualization-host-bhyve) for your hardware. Graphical consoles, PCI passthrough and sound have limited arm64 validation.

vm-bhyve requires administrative access for guest management. A dedicated desktop authorization helper is provided for Plasma. Ordinary guest access through SSH, RDP or Moonlight uses the desktop user's credentials.

## Install from source

Install from this repository to obtain its current catalog, profile, performance and Plasma features. FreeBSD's `sysutils/vm-bhyve` package and [upstream releases](https://github.com/freebsd/vm-bhyve/releases) follow their own release schedule.

For the first public beta, download and verify the versioned source archive using the [release quick start](../README.md#download-the-beta). If you use Git, clone the tagged source instead.

```sh
git clone --branch v1.8.0-beta.1 --single-branch https://github.com/sh4un-dot-com/vm-bhyve.git
cd vm-bhyve
```

From the source directory, choose an install target and run it as root.

| Target | Installed components |
| --- | --- |
| `make install-core` | `vm`, libraries, catalog, templates, native lock and state-wait helpers, Ansible inventory, rc.d scripts and manual |
| `make install-ui` | Plasma launcher, Python application, desktop and tray entries, icon and Polkit helper and policy |
| `make install` | Both core and UI components |

The C helpers are built using the host compiler. Use the same installation prefix for both targets. The default prefix is `/usr/local`.

```sh
make install-core
vm version
vm doctor
vm limits
```

### Optional dependencies

Select the components needed by your workloads. Package availability and Python flavors depend on the host's repository.

| Package or port | Purpose |
| --- | --- |
| `sysutils/bhyve-firmware` | amd64 UEFI firmware, including the variables template required for persistent UEFI state |
| `sysutils/u-boot-bhyve-arm64` | Boot ROM for arm64 guests |
| `sysutils/grub2-bhyve` | Legacy GRUB templates |
| `qemu-tools` (`emulators/qemu@tools`) | RAW/QCOW2 cloud image import via qemu-img |
| `sysutils/swtpm` | Windows 11 and other configured software-TPM guests |
| `net/libslirp` | User-mode NAT with the bhyve SLIRP helper on FreeBSD 15.1+ |
| `sysutils/tmux` | Optional tmux serial console backend |
| `net-mgmt/gnu-ipcalc` | Additional CIDR validation |
| `devel/pyside6` | Python Qt6 binding for the Plasma manager |
| `sysutils/polkit` and KDE's Polkit agent | Desktop authentication |
| `net/krdc`, TigerVNC viewer | Graphical guest consoles and remote desktop |
| Konsole or xterm | Interactive SSH, serial and jail shell windows |
| `games/moonlight-qt` | Sunshine streaming client on the FreeBSD desktop |
| PipeWire tools (`pw-top` when available) | Audio inspection and optional process latency request |
| `iperf3`, `fio`, `mbuffer` | Network throughput tests, datastore benchmarks and backup bandwidth limiting |
| `sysutils/bastille` | Lifecycle management of existing Bastille jails |
| `bsddialog` or `dialog` | Optional interactive terminal catalog menu |

For UEFI cloud guests on amd64, install the firmware and image tools.

```sh
pkg install bhyve-firmware qemu-tools
```

On arm64, install the corresponding U-Boot and image tools.

```sh
pkg install u-boot-bhyve-arm64 qemu-tools
```

Use `vm doctor` after installing optional packages to check whether the relevant tools are available. The core uses the system shell and standard FreeBSD tools.

### Custom prefixes and package staging

Installation supports `PREFIX` and `DESTDIR`. Both core and UI targets must use the same prefix, and the helper's Python interpreter must match the selected Python installation.

```sh
stage=$(mktemp -d)
make install-core PREFIX=/opt/vm-bhyve DESTDIR="$stage"
make install-ui PREFIX=/opt/vm-bhyve DESTDIR="$stage"
find "$stage/opt/vm-bhyve" -maxdepth 3 -type d
```

`DESTDIR` is the package staging root. Executable paths and installed desktop entries refer to the runtime `PREFIX`. A custom prefix also needs to be incorporated into the host's executable search paths, desktop discovery, Polkit configuration and service management. See [packaging validation](development.md#test-matrix).

## FreeBSD workstation installer

The [FreeBSD workstation installer](https://github.com/sh4un-dot-com/freebsd-src/tree/main/usr.sbin/bsdinstall/desktop)
can include this manager, the Plasma application and a ZFS or directory
datastore. On an installed workstation, start with these checks as root.

```sh
command -v vm
sysrc vm_enable vm_dir
vm doctor
vm desktop features -T
vm list
```

If the datastore is already configured and `vm list` succeeds, keep that
configuration and skip initialization below. If `vm` is missing, follow
[Install from source](#install-from-source). For a missing datastore,
check for existing guest data before creating a new one.

The feature report describes the running kernel, bhyve and installed tools.
Check [the integration settings](workspaces.md#freebsd-workstation-integration)
before enabling a new display, USB assignment or memory policy. Verify Plasma
login, authorization and logout before testing a guest with dedicated hardware.

## Initial configuration

Choose a default datastore. Use a ZFS dataset for recursive snapshots, linked clones and replication, or a directory for file-backed guests.

**ZFS**

The ZFS commands below assume an existing `zroot` pool and an unused dataset name.

```sh
zfs create zroot/vm
sysrc vm_enable=YES
sysrc vm_dir=zfs:zroot/vm
vm init
```

**Directory**

```sh
mkdir -p /vm
sysrc vm_enable=YES
sysrc vm_dir=/vm
vm init
```

Choose one datastore configuration. In the following guides, `$vm_dir` denotes the actual mounted filesystem path of this default datastore. For a ZFS dataset, query the path with `zfs get -H -o value mountpoint zroot/vm`.

The mounted default datastore contains the following directories.

| Location | Purpose |
| --- | --- |
| `$vm_dir/.config/system.conf` | Global configuration, switch definitions and datastore registrations |
| `$vm_dir/.config/profiles/` | Workspace profiles |
| `$vm_dir/.config/pci-quirks.conf` | Explicit PCI reset policy per device |
| `$vm_dir/.config/os/` | Local operating-system catalog overrides |
| `$vm_dir/.config/performance/` | Saved per-guest benchmark reports |
| `$vm_dir/.templates/` | Local guest template overrides |
| `$vm_dir/.iso/` and `$vm_dir/.img/` | Default ISO and disk-image stores |
| `$vm_dir/<guest>/` | Guest configuration, runtime artifacts and managed disks |

`vm init` creates the required directories, initializes networking and loads necessary host modules. It seeds the default template, profiles and PCI quirks file where required and preserves files that already exist. The installed templates serve as fallbacks for templates without a local override.

Use `vm datastore list` to find other registered guest stores. See [datastores and storage tiers](storage.md#datastores) for additional storage.

Configure networking before starting guests with switch-backed virtual NICs. The shipped templates generally use a switch named `public`. The [networking guide](networking.md) includes bridged, isolated and SLIRP alternatives.

### Host boot and shutdown

The installed rc.d scripts initialize vm-bhyve networking at boot. Add guests to the autostart list in the order you want them to start. A five-second delay is a starting point for light workloads.

```sh
sysrc vm_list="devbox webvm"
sysrc vm_delay=5
```

`vm startall` uses this list. `vm stopall` requests shutdown of running guests and the rc.d service handles host shutdown. Workspace profiles provide a separate mechanism for named guest and jail combinations. Coordinate their start lists with the host's autostart configuration, especially when multiple guests request the same PCI hardware.

## Diagnose readiness

Run the following even before initialization to identify missing or incompatible host components.

```sh
vm doctor
vm limits
vm doctor -J
vm limits -J
```

`vm doctor` checks the host architecture, VMM initialization, CPU virtualization support, IOMMU indications, firmware, TPM and cloud tools, networking, datastores and existing guest configurations. It warns about storage at 95% use, missing disks, invalid networking and other preflight issues.

Interpret its `STATUS` field together with `DETAILS`.

| Status | Interpretation |
| --- | --- |
| `OK` | The specific inspection succeeded |
| `INFO` | Informational result or a capability that depends on optional hardware/software |
| `WARN` | Review the condition against the intended workload |
| `ERROR` | A readiness check requires attention |

A warning about swtpm matters to a guest using TPM. An IOMMU warning matters to a passthrough workload. A switch warning can be expected on a host dedicated to SLIRP. Run diagnostics as root for full host visibility.

`vm limits` reports logical CPUs, physical RAM in bytes, architecture and the available per-guest bhyve vCPU limit. A missing limit is displayed as `-`. Check again after `vm init` has initialized the VMM. See [capacity planning](guests.md#larger-guests-and-host-capacity). Inspect report fields in automation, since a readiness report can be returned successfully while containing a warning or error.

### Troubleshooting checklist

| Symptom | Inspect and resolve |
| --- | --- |
| Virtualization unavailable | Check firmware virtualization settings, `kldstat`, `dmesg` and `vm doctor`. Verify the running kernel and host architecture. |
| Loader or firmware failure | Confirm the configured loader and firmware path. Install the correct firmware package and inspect the guest's log. |
| No graphical installer | On amd64 use a graphics-enabled UEFI template. Check the VNC endpoint in `vm list` and open Display. |
| Guest starts without a network | Check the template's switch name, `vm switch list`, interface membership or SLIRP readiness, and guest network configuration. |
| TPM fails to start | Verify swtpm, UEFI firmware, persistent UEFI variables and the guest's `tpm` setting. Review `vm-bhyve.log` and the swtpm log. |
| Startup or reboot fails | Run `vm info <guest>`, inspect `vm-bhyve.log`, and enable `debug="yes"` for bhyve output in `bhyve.log` if needed. |
| Locked or orphaned guest | Inspect ownership and runtime state with `vm list -v` and `vm info`. Follow the [recovery procedure](workspaces.md#recovering-a-workspace) for PCI-related failures. |

## KDE Plasma

Install the UI on a machine with a KDE session. Install a package flavor of PySide6 that matches `python3`, together with the Polkit service and KDE agent.

```sh
pkg search -g 'py*-pyside6'
pkg install polkit plasma6-polkit-kde-agent-1
```

Install the matching Python package from the search result. For example, with system Python 3.11 the package name is `py311-pyside6`. Confirm the import as your desktop user.

```sh
python3 -c 'import PySide6; print(PySide6.__version__)'
```

Install the desktop component from the source directory as root.

```sh
make install-ui
```

The UI installation uses the following locations at the default prefix.

| File | Purpose |
| --- | --- |
| `/usr/local/bin/vm-bhyve-plasma` | User-session launcher |
| `/usr/local/share/applications/vm-bhyve.desktop` | System menu entry |
| `/usr/local/etc/xdg/autostart/vm-bhyve-tray.desktop` | Tray startup on KDE login |
| `/usr/local/share/icons/hicolor/scalable/apps/vm-bhyve.svg` | Application icon |
| `/usr/local/libexec/vm-bhyve-plasma-helper` | Restricted privileged command helper |
| `/usr/local/share/polkit-1/actions/org.vm-bhyve.plasma.policy` | Desktop authentication actions |
| `/usr/local/share/polkit-1/rules.d/50-vm-bhyve-plasma.rules` | Local wheel read-access policy |

Launch the application as your desktop user.

```sh
vm-bhyve-plasma
```

Use `vm-bhyve-plasma --tray` to start in the tray. The separate menu and tray entries are restricted to KDE. If the menu and login entry have yet to appear, start a new KDE session. Launching again raises the existing window. Closing the window leaves the tray running, and **Quit** in the tray menu exits it.

### Authentication and connections

The application uses Polkit and the desktop session's authentication agent. Active local members of `wheel` can poll the read-only status interface without repeated password dialogs. Administrative operations require authorization through the restricted helper. Use **Authorize** to authenticate from the window.

A trusted, preconfigured doas environment can opt in with `VM_PLASMA_ELEVATE=doas` before launch. A terminal-less tray needs a suitable noninteractive policy for that mode. See [authorization and automation](automation.md#desktop-authorization) for the security boundary.

Install KRDC or a supported VNC viewer for graphical consoles. The **Display** action uses the bhyve graphical-console address. **Connect** uses guest-side endpoints for SSH, RDP, VNC and Moonlight. Refer to [remote access](networking.md#remote-access) and [streaming](performance.md#sunshine-and-moonlight).

### Page guide

| Page | Available operations |
| --- | --- |
| **Guests** | Refresh, runtime information, start/stop/restart/suspend, serial and graphical console, SSH/RDP/VNC/Moonlight, guest info, snapshot, additional lifecycle actions and Ansible export |
| **Profiles** | Display configuration, check, preview, apply and quick workspace switching |
| **Catalog** | Inspect releases, fetch, install, deploy cloud guests, choose resources, datastore, networking and cloud key |
| **Devices** | PCI inventory and inferred groups, ownership information and GPU/USB wizard |
| **Snapshots** | Create, restore, clone, delete, backup, automatic snapshot, retention and prune preview |
| **Jails** | Discover native/Bastille jails, control lifecycle, info, shell and resource limits |
| **Diagnostics** | Host readiness and configured-guest checks |
| **Performance** | Live sampling, tuning plans, benchmarks, network and storage tests, NICs, Moonlight, PipeWire and imported guest captures |
| **About** | Application information |

Use the search field to filter the current page, F5 to refresh and Ctrl+F to focus search. Guest action availability follows the current state and backend capabilities. The details and command output panes display operation progress and errors.

The application queues commands and streams their output while a separate watcher tracks guest, profile and jail state. It reconciles state periodically and uses a longer interval when inactive or tray-only. Changed rows are updated while preserving selection and scroll position. Guest and jail lifecycle changes, completed downloads and command failures can produce native tray notifications.

### Plasma panel and workspace shortcuts

The installed **Virtual Machines** panel widget uses the per-login
`org.vm_bhyve.Plasma` D-Bus service, which also owns the tray icon. Add it
through Plasma's Add Widgets menu. The companion FreeBSD desktop installer
places the widget once in the primary panel containing the system tray. The widget receives state-change signals
and activates the manager's existing graphical console, guest lifecycle and
profile-review operations. It uses the same PolicyKit control path as the
full application.

Use `vm-bhyve-plasma --open cachyos` to open or start a prepared guest,
`vm-bhyve-plasma --profile gaming` to review a named workspace, or
`vm-bhyve-plasma --page devices` to open the device-assignment page.
The manager holds a PowerDevil suspend inhibitor while a VM or workspace
operation is active. Screen locking remains available. Use the manager's
coordinated power action to shut down managed guests before host sleep.


## Upgrade an existing installation

1. Review [development changes](../CHANGELOG.md) and any FreeBSD release-specific requirements before changing the host.
2. Back up the default datastore configuration, local templates, catalog overrides, profiles and guest data. For important ZFS guests, create stopped-guest snapshots and replicate them to independent storage.
3. Finish pending guest, profile and backup operations. Shut down affected guests and exit the old desktop application before replacing installed components.
4. Install the updated core from the source tree. Install the matching UI component if used.
5. Run `vm init`, `vm version`, `vm doctor`, `vm limits` and `vm list -J -a`. Review validation results, existing templates and switch settings.
6. Launch Plasma again and preview the profiles you use. Test a representative guest with your original configuration.

Local templates remain authoritative for guests using those templates. The installed catalog and its current image resolvers are loaded alongside local overrides. Larger hardware presets affect new provisioning, and existing guests can be resized explicitly after considering their topology, memory, disk and guest OS requirements.
