# Guest provisioning and configuration

[Documentation home](../README.md#documentation) · [Installation](getting-started.md) · [Networking](networking.md) · [Storage](storage.md)

## Guest operating systems

The catalog selects media appropriate to the host architecture and contains the template, hardware defaults, release resolver, download and checksum information for each entry. Use it to install a guest from an ISO or import a cloud disk.

```sh
vm os list
vm os list -J
vm os versions
vm os versions -R
vm os show freebsd
vm os fetch freebsd
```

- `list` reads local catalog metadata without accessing upstream sites.
- `versions` (also `latest`) resolves releases using bounded parallel requests and a five-minute display cache. Add `-R` for a fresh lookup.
- `show` resolves one entry and displays its image, checksum information and installation notes.
- `fetch` downloads to the default ISO or disk-image store, verifies the declared published checksum and publishes the completed file atomically. It reuses a suitable existing image after verification.

Installer versions can change as upstreams publish releases. Use the live commands for the current resolved versions.

### amd64 installers

The table follows the installed [catalog definitions](../os/). CPU, memory and disk values are provisioning defaults and can be overridden.

| Catalog ID | Image selection | vCPUs | RAM | Disk |
| --- | --- | ---: | ---: | ---: |
| `freebsd` | Newest RELEASE bootonly ISO, bhyveload | 2 | 2G | 32G |
| `openbsd` | Current release installation ISO, graphical console | 2 | 2G | 20G |
| `netbsd` | Newest numbered amd64 ISO, UEFI and NVMe disk | 2 | 2G | 20G |
| `dragonfly` | Newest release ISO, AHCI disk | 2 | 4G | 40G |
| `midnightbsd` | Newest numbered bootonly ISO, UEFI | 2 | 2G | 32G |
| `debian` | Current stable amd64 netinst | 2 | 2G | 32G |
| `ubuntu` | Current LTS live-server ISO, newest available point release | 2 | 2G | 32G |
| `alpine` | Alpine Linux virtual edition from the stable x86_64 feed | 2 | 2G | 12G |
| `arch` | Current Arch installation ISO | 2 | 2G | 20G |
| `cachyos` | Current desktop ISO | 4 | 8G | 64G |
| `fedora` | Current Fedora Workstation live ISO | 2 | 4G | 40G |
| `fedora-silverblue` | Fedora Silverblue stable installer | 4 | 8G | 64G |
| `nobara` | Nobara Desktop ISO | 4 | 8G | 80G |
| `steamos` | Local SteamOS recovery disk, experimental | 4 | 8G | 128G |
| `bazzite` | Stable desktop ISO for AMD and Intel | 4 | 8G | 64G |
| `bazzite-nvidia` | Stable nvidia-open desktop ISO | 4 | 8G | 64G |
| `tails` | Stable image from the official Tails feed | 2 | 4G | 16G |
| `windows11` | Microsoft x64 ISO supplied manually | 4 | 8G | 64G |
| `opensuse` | Current Tumbleweed DVD snapshot | 2 | 4G | 40G |
| `opensuse-leap` | Current Leap offline x86_64 installer | 2 | 4G | 40G |

Use **Catalog → Install** with a new guest name or run one of these commands.

```sh
vm os install alpine alpine-lab
vm os install fedora-silverblue silverblue-dev
vm os install nobara nobara-desktop
```

The catalog checks the published SHA-256 for these three installers. Read the
[Nobara license and hardware notes](https://nobaraproject.org/download.html)
before fetching its installer. For Alpine, run `setup-alpine` inside the guest.

For SteamOS, run `vm os fetch steamos` to see the local image path. Follow
[Valve’s recovery instructions](https://store.steampowered.com/steamos/download/)
to obtain the image, verify it and decompress it to `steamos.img` in the ISO store.
The catalog checks for a GPT header and attaches the image read-only. Use
`vm os install steamos play` with an unused name and the stock SteamOS
template. Recovery erases its target.
Confirm the target is the new virtual NVMe disk and keep physical storage
disconnected. Boot, graphics support and recovery are experimental in bhyve.

The shipped NetBSD and DragonFly resolvers use their published MD5 checksums, which provide limited integrity checking. Review each distribution's own verification guidance for stronger authenticity checks. Prefer upstream SHA-256 or SHA-512 checksums when available. FreeBSD CURRENT snapshots are separate from the numbered RELEASE media selected by the catalog.

Tails running inside a virtual machine remains observable by the host. Consult the [Tails virtualization guidance](https://tails.net/doc/advanced_topics/virtualization/) when deciding how to use it.

### Cloud disk images

`vm os deploy debian`, `vm os deploy ubuntu` and `vm os deploy freebsd` select a matching cloud disk for the current host. The explicit IDs in the following tables can also be used.

| amd64 ID | Template | vCPUs | RAM | Disk | SSH user |
| --- | --- | ---: | ---: | ---: | --- |
| `debian-cloud` | `linux` | 2 | 2G | 32G | `debian` |
| `ubuntu-cloud` | `linux` | 2 | 4G | 32G | `ubuntu` |
| `freebsd-cloud` | `freebsd-cloud` | 2 | 2G | 32G | `freebsd` |

| arm64 ID | Template | vCPUs | RAM | Disk | SSH user |
| --- | --- | ---: | ---: | ---: | --- |
| `debian-arm64` | `linux-arm64` | 2 | 2G | 32G | `debian` |
| `ubuntu-arm64` | `linux-arm64` | 2 | 4G | 32G | `ubuntu` |
| `freebsd-cloud-arm64` | `freebsd-arm64` | 2 | 2G | 32G | `freebsd` |

The shipped Debian cloud entries track Debian 13 generic images and the Ubuntu entries track Ubuntu 24.04 LTS server images. FreeBSD selects the current numbered RELEASE UFS BASIC-CLOUDINIT image. The Linux entries use cloud-init and the FreeBSD images use nuageinit with the NoCloud seed. See [NoCloud](https://docs.cloud-init.io/en/latest/reference/datasources/nocloud.html) and [FreeBSD VM images](https://download.freebsd.org/releases/VM-IMAGES/).

### Terminal catalog

Run `vm os menu` to browse installers and cloud images using `bsddialog` or `dialog` when installed and used from a terminal, or the text interface otherwise.

The [catalog listing](images/os-list.png), [version listing](images/os-versions.png) and detail captures for [FreeBSD](images/os-show-freebsd.png), [MidnightBSD](images/os-show-midnightbsd.png) and [CachyOS](images/os-show-cachyos.png) show the terminal interface as captured on December 20, 2026. Media versions in the captures are historical examples.

## Install a guest from an ISO

Initialize the default datastore and configure networking first, or choose SLIRP on a compatible host.

```sh
vm os install freebsd myguest
vm console myguest
```

`vm os install` creates the guest if the name is unused, obtains the image and boots the installer in the background. With an existing stopped guest, use `vm os install <id> <guest>` to boot that installer using the guest's existing hardware. Resource or backend overrides require an unused guest name.

On amd64, many UEFI installer templates enable a graphical framebuffer. Use **Display** from the Guests page or launch a VNC viewer using the endpoint in `vm list`. A console can also be opened automatically after provisioning when the corresponding Catalog checkbox is enabled.

For manually supplied media, verify the download using the operating system publisher's instructions. Place it in the ISO store or use a full path.

```sh
vm create -t debian -s 48G installbox
vm iso
vm install installbox /path/to/debian.iso
vm list
```

You can use `vm iso <url>` to fetch an explicitly chosen ISO, and `vm iso -d <store> <url>` to choose a registered media store. A manually fetched ISO requires your own verification. The catalog performs its configured verification automatically.

Proceed through the guest installer. On a normal reboot the guest boots its installed disk while the installation media can remain attached until the next full shutdown. Follow the installer's disk selection and reboot instructions.

## Instant cloud VMs

Install `qemu-tools` and the firmware for the host architecture. Use an initialized datastore, the template's network switch (usually `public`) or SLIRP, and a readable OpenSSH **public** key file.

```sh
vm os deploy -c 4 -m 8G -s 48G -k /home/alex/.ssh/id_ed25519.pub debian devbox
vm list -a
```

When the guest acquires a reachable address and cloud-init completes, connect using the distribution's SSH user and matching private key from your desktop account.

The provisioning process validates the requested resources and key, verifies the downloaded image, imports and grows the guest disk, creates the guest identity and NoCloud configuration, and starts the VM. Linux and FreeBSD guest initialization tools apply the seed after boot. Disk partition and filesystem growth depends on the image's initialization support.

### Resource and placement options

| Option | Effect | Commands |
| --- | --- | --- |
| `-c <vCPUs>` | Override the catalog CPU count | install, deploy |
| `-m <memory>` | Override guest memory | install, deploy |
| `-s <disk-size>` | Override the first virtual disk size | install, deploy |
| `-E <model>` | Select `nvme`, `virtio-blk` or `ahci-hd` for the first managed disk | install, deploy |
| `-R <tag=/directory>` | Attach one read-only VirtIO 9P host share | install, deploy |
| `-d <datastore>` | Choose a registered guest datastore | install, deploy |
| `-F` | Select a datastore by configured/detected tier and available capacity | install, deploy |
| `-P latency\|throughput` | Apply creation-time ZFS preset | install, deploy |
| `-b slirp` | Override the primary NIC with SLIRP NAT | install, deploy |
| `-H <rules>` | Configure SLIRP forwarding rules, with `-b slirp` | install, deploy |
| `-k <public-key>` | Inject SSH public keys, required for cloud disks | deploy / install with a disk entry |
| `-n <netconfig>` | Generate NoCloud network metadata | cloud deployment |
| `-N` | Leave new cloud guest stopped | cloud deployment |
| `-L` | Reuse a verified ZFS cloud-image base where compatible | cloud deployment |

With `vm os install` and an explicit disk entry, the cloud deployment options are available as well. Use `vm os deploy` for the architecture-aware short names. Resource and storage overrides specify a newly created guest. Use a positive size with an M, G or T suffix for the catalog. `-d` and `-F` are mutually exclusive.

These examples use a configured guest datastore named `fast` and an initialized default datastore.

```sh
vm os deploy -d fast -k /home/alex/.ssh/id_ed25519.pub ubuntu ubuntubox
vm os deploy -F -L -P latency -N -k /home/alex/.ssh/id_ed25519.pub debian buildbox
vm os deploy -N -k /home/alex/.ssh/id_ed25519.pub freebsd bsdbox
vm perf bases
```

Use the stopped mode to review hardware or seed files before the first boot. See [linked cloud bases](storage.md#verified-cloud-image-bases) for ZFS requirements.

### Network configuration

With the default bridge path, cloud images normally obtain an address using their own DHCP configuration. To specify hostnames, addresses, routes or DNS, use a quoted semicolon-separated `-n` argument.

```sh
vm os deploy -N \
    -n 'interface=eth0;hostname=staticbox;ip=192.0.2.10/24,2001:db8::10/64;gateway4=192.0.2.1;gateway6=2001:db8::1;nameservers=192.0.2.1,2001:db8::53;searchdomains=example.org' \
    -k /home/alex/.ssh/id_ed25519.pub debian staticbox
```

The addresses above are documentation ranges. Substitute your actual network configuration. Supported keys are `interface`, `hostname`, `ip`, `gateway4`, `gateway6`, `nameservers` and `searchdomains`. Commas separate addresses, nameservers and search domains. IP addresses include their CIDR prefix. Interface matching uses the generated guest MAC and the default interface name is `eth0` (or `vtnet0` for catalog FreeBSD cloud images). An unspecified address family normally uses DHCP or IPv6 router advertisements, subject to the backend.

For SLIRP, use DHCP or a static address on the SLIRP IPv4 subnet and match the forwarding destination to that address. See [SLIRP network configuration](networking.md#bridge-free-networking-with-slirp).

### Using cloud-init with a manual image

`vm img` lists downloaded cloud disks or downloads a URL into the image store. It handles RAW and QCOW2 images and supported compressed inputs (`.xz`, `.gz`, `.tar.gz`). Verify the upstream image manually when using this command.

After placing a compatible amd64 cloud disk named `server.qcow2` in the disk-image store, use an appropriate template.

```sh
vm img
vm create -t linux -s 48G -i server.qcow2 -C -k /home/alex/.ssh/id_ed25519.pub manualcloud
vm start manualcloud
```

`-C` enables seed generation. `-k` accepts an authorized_keys-style file with one public key per line. Use `-C -n '<netconfig>'` for networking. For advanced Linux cloud-init configuration, `-C -u /path/to/user-data.yaml` uses your supplied user-data instead of the generated configuration. Choose either `-u` or `-k`. Include any required public keys and security settings in custom user-data.

The generated metadata is stored in the guest's `.cloud-init/` directory, and the NoCloud `seed.iso` is created at first start. The generated public-key configuration requests disabled password authentication and root SSH access. Guest-side behavior follows the installed initialization tool and image.

### Editing cloud-init configuration

For a guest created with `-N` or `vm create -C`, review the seed files before the first start.

```sh
vm configure bsdbox meta-data
vm configure bsdbox network-config
vm configure bsdbox user-data
```

Edit the applicable files before the first boot and keep the guest's MAC and instance ID consistent with its seed. Once `seed.iso` exists, guest-side initialization normally has already taken place. Use the guest OS's supported reconfiguration process for later changes.

## Virtual machine templates

Templates describe virtual hardware and provisioning defaults. A guest receives its own configuration when created. Local files in `$vm_dir/.templates/` take precedence over the installed examples.

The repository ships an annotated [configuration reference](../sample-templates/config.sample) and [template directory](../sample-templates/). You can copy a template into the actual mounted default datastore to customize it, using a new name to retain the original.

```sh
cp -n /usr/local/share/examples/vm-bhyve/linux.conf /vm/.templates/my-linux.conf
vm create -t my-linux -s 64G myserver
```

Substitute your mounted path for `/vm`. Template names omit the `.conf` suffix. A typical amd64 configuration has the following settings.

```ini
loader="uefi"
cpu="4"
cpu_sockets="1"
cpu_cores="auto"
cpu_threads="1"
memory="8G"
disk0_type="virtio-blk"
disk0_name="disk0.img"
disk0_size="64G"
network0_type="virtio-net"
network0_switch="public"
graphics="yes"
graphics_listen="127.0.0.1"
```

Numbered disks and NICs start at zero and use contiguous indices. The first disk size applies during provisioning. To edit an existing guest, use `vm configure <guest>` with the guest fully stopped. Changes to hardware become active after a fresh start. The configuration parser uses simple lowercase `key="value"` lines with no leading indentation. The `#` character begins a comment, including within quoted values.

### Larger guests and host capacity

Use `vm limits` to determine the active per-guest CPU ceiling, logical CPU count and host memory. The bundled capacity-oriented templates have the following defaults.

| Template | Loader / platform | vCPUs | RAM | Disk |
| --- | --- | ---: | ---: | ---: |
| `freebsd-large` | bhyveload / amd64 | 8 | 16G | 128G |
| `linux-workstation` | UEFI / amd64 | 8 | 16G | 128G |
| `linux-gpu` | UEFI / amd64, wired memory | 8 | 16G | 128G |
| `linux-gpu-large` | UEFI / amd64, wired memory | 16 | 32G | 256G |
| `windows11-large` | UEFI / amd64, software TPM | 16 | 32G | 256G |
| `linux-arm64-large` | U-Boot / arm64 | 16 | 32G | 256G |

The GPU templates prepare virtual hardware for a later passthrough assignment. Use the [GPU wizard](workspaces.md#gpu-passthrough-wizard) to select actual devices.

```sh
vm limits
vm create -t linux-workstation workstation
vm create -t linux-gpu-large gamebox
vm os install -c 16 -m 32G -s 256G windows11 winbox
```

The Plasma Catalog dialog offers catalog defaults, Workstation (8 vCPUs / 16G / 128G), High capacity (16 / 32G / 256G), and Large compute (32 / 64G / 512G). The selector disables presets exceeding a known VMM CPU ceiling and lets you edit individual values. Host memory and storage measurements help determine the usable size.

![Cloud deployment dialog selecting high-capacity virtual hardware, SLIRP forwarding, an SSH public key and a linked ZFS image](images/plasma-cloud-deploy.png)

*Illustrative Catalog dialog capture using a synthetic 128 GiB host and a 32-vCPU VMM ceiling.*

The accepted vCPU count follows bhyve's topology range and the active host maximum. Modern VMM implementations expose `hw.vmm.maxcpu`, a host-specific loader tunable. Older amd64 versions with a fixed limit are recognized. If the VMM limit is unavailable, check it after initialization before assigning a large guest. Choose CPU and memory sizes that fit your workload, leaving sufficient resources for FreeBSD, KDE and other guests. Wired memory and passthrough cannot exceed physical RAM. [FreeBSD bhyve(8)](https://man.freebsd.org/cgi/man.cgi?manpath=FreeBSD+15.2-RELEASE&query=bhyve&sektion=8)

With `cpu_sockets`, `cpu_cores` and `cpu_threads` specified, their product must equal `cpu`. Set `cpu_cores="auto"` to derive the core count from the requested CPUs divided by sockets and threads. The Windows 11 and GPU templates use automatic topology with one socket so a CPU-count override keeps a sensible guest topology. See [CPU and memory tuning](performance.md#cpu-and-memory-tuning).

### arm64 support

Install `u-boot-bhyve-arm64` and `qemu-tools`. Available loaders differ by host. On arm64, guests boot using `loader="uboot"` with the U-Boot ROM from the package. The shipped arm64 templates use a virtio disk containing an EFI boot path that U-Boot can load.

```sh
vm os list
vm os fetch debian-arm64
vm os deploy -k /home/alex/.ssh/id_ed25519.pub debian armdev
vm create -t linux-arm64-large armwork
```

The catalog exposes compatible arm64 disk images. Use `freebsd-arm64` or `linux-arm64` for manually supplied bootable images. amd64 loaders such as bhyveload, GRUB and UEFI are rejected on arm64. There is a single serial console, with the first configured com port used. The `utctime` option has no effect. Graphical consoles, audio and PCI passthrough on arm64 remain hardware- and implementation-dependent and have limited validation.

## Windows support

The Windows 11 templates provide UEFI, persistent firmware variables, a graphical console, and a TPM 2.0 device through swtpm. Install the firmware and TPM packages.

```sh
pkg install bhyve-firmware swtpm
vm os show windows11
vm os fetch windows11
```

Microsoft generates the x64 ISO download link in a browser. Download from the [Windows 11 download page](https://www.microsoft.com/software-download/windows11), verify the published hash, and save it in the default ISO store as `windows11.iso`. Existing files matching `Win11*.iso` or `Windows11*.iso` are also discovered. The CLI prints the expected directory. The catalog's Windows version label comes from its configured version hint. Check the actual edition and release on Microsoft's download page.

Start the installer with the catalog or create a larger guest first.

```sh
vm os install windows11 winbox
vm list
```

Open Display in Plasma to reach the installer. The guest's TPM state is stored under `swtpm/` and its firmware variables are stored in `uefi-vars.fd` in the guest directory. The same swtpm process is retained during guest reboot and the saved TPM state is loaded on later starts. Keep this state with the guest's backups. The Secure Boot key set comes from the installed bhyve firmware. Verify Windows requirements and driver availability in your actual guest. Keep BitLocker recovery keys accessible before changing virtual firmware, TPM or disks.

The templates use AHCI disks and provide compatible network configuration for installation. Install and test Windows virtio drivers before converting disk or NIC emulation. See [network hardware settings](networking.md#network-hardware-and-mtu).

## Guest lifecycle

| Operation | Command |
| --- | --- |
| List / examine | `vm list -v -a`, `vm info myguest` |
| Start / resume | `vm start myguest` |
| Request graceful shutdown | `vm stop myguest` |
| Restart using current worker configuration | `vm restart myguest` |
| Edit virtual hardware | `vm configure myguest` after full shutdown |
| Connect serial console | `vm console myguest` or `vm console -w myguest` |
| Suspend to disk | `vm suspend myguest` when supported by host and guest |
| Discard saved execution state | `vm discard myguest` |
| Forced reset or poweroff | `vm reset myguest`, `vm poweroff myguest` |
| Remove guest data | `vm destroy myguest` |

Stopping requests an ACPI power event and may take time. Confirm `Stopped` in `vm list` before editing virtual hardware or taking a clean snapshot. A guest restart reuses its existing worker's configuration and devices. To apply a modified configuration, stop fully and start again. Forced reset, poweroff, discarding suspended state and destroying a guest can lose data. Prefer a guest-side graceful shutdown.

The serial console uses cu/nmdm by default. Leave cu with ~ followed by Ctrl+D. Tmux access is optional via `vm set console=tmux` with tmux installed. `vm install -f` or `vm start -f` runs a single guest in the foreground, and `-i` provides interactive console access.

Suspend requires compatible bhyve kernel and userland snapshot support. Enable it globally with `vm set suspend=yes` on a compatible host and check the `SUSPEND` capability field in structured guest output. PCI passthrough and other device types can impose additional restrictions.

### NVMe boot disks and read-only host shares

Use `vm desktop features` to check for `nvme` and `virtio-9p` on the host. The following commands use the existing amd64 guest templates. Choose an unused guest name and make sure the guest image includes the driver for its boot controller. For Windows 11, [prepare the ISO and TPM first](#windows-support).

```sh
vm os install -E nvme windows11 winbox
vm os deploy -E nvme -k /home/alex/.ssh/id_ed25519.pub freebsd bsddev
vm os deploy -E nvme -R work=/srv/guest-files -k /home/alex/.ssh/id_ed25519.pub debian buildbox
```

`-E` changes the virtual controller for the new guest while retaining the template's file or zvol backing. It clears automatic VirtIO queue settings. If the template sets explicit disk options, queues or I/O workers, review them in a separate template before changing controllers. Keep `virtio-blk` for arm64 U-Boot guests. SteamOS recovery uses its fixed single-disk layout and rejects both options.

For `-R`, create a dedicated host directory first. Every file in that tree should be suitable for the guest to read. The directory must exist at launch and cannot resolve to `/`. Use an absolute path containing only ASCII letters, digits and `_./+@:-`. The guest identifies the export by a unique tag of up to 256 ASCII letters, digits, dots, underscores or hyphens.

Inside a Linux guest with [VirtIO 9P support](https://docs.kernel.org/filesystems/9p.html), mount the `work` tag and check the mount flags.

```sh
sudo mkdir -p /mnt/work
sudo mount -t 9p -o trans=virtio,version=9p2000.L,ro work /mnt/work
findmnt /mnt/work
```

Both options also work with `vm create`. For additional shares in a template or a stopped guest, use the next free disk index, including any cloud-init seed disk in the count.

```ini
disk1_type="virtio-9p"
disk1_dev="9p"
disk1_name="work=/srv/guest-files"
disk1_opts="ro"
```

**Keep `disk1_opts="ro"` for read-only access.** An empty or missing options field allows writes subject to host permissions. Back up the shared directory separately. A guest backup cannot recover external files. Check the host path and contents before starting a restored guest on another host.

### Adding custom disks

For managed disks, power off the guest and discard suspended state if applicable. The following command creates a managed 50G disk image.

```sh
vm add -d disk -t file -s 50G myguest
```

To attach an externally managed volume on another pool, create the volume and edit the stopped guest's configuration using the next disk index.

```sh
zfs create -sV 50G -o volmode=dev datapool/volumes/myguest-data
vm configure myguest
```

```ini
disk1_name="/dev/zvol/datapool/volumes/myguest-data"
disk1_type="virtio-blk"
disk1_dev="custom"
```

The example assumes the parent dataset exists. Choose the emulation that your guest OS supports, such as AHCI for Windows before virtio storage drivers are installed. A custom device can also name an existing image by absolute path. A guest dataset snapshot or backup captures managed data inside the dataset tree. Arrange separate protection for external disks and ensure each backing device has a single writer.

## Custom catalog entries

An override in `$vm_dir/.config/os/<id>.conf` replaces individual built-in settings. A new ID adds a local entry. The installed catalog is read on each invocation, so upstream address updates remain available unless you override those specific keys.

For example, create `site-linux.conf` with the following settings and replace the example URLs with your trusted image and checksum sources.

```ini
name=Site Linux
summary=Site installation media
template=linux
arch=amd64
kind=iso
resolver=static
iso_url=https://mirror.example.org/site-linux.iso
sum_url=https://mirror.example.org/site-linux.iso.sha256
sum_kind=sha256
version=1
disk=40G
cpu=2
memory=4G
```

Run `vm os show site-linux`, then `vm os fetch site-linux`. For a cloud disk specify `kind=disk`, a matching architecture and loader template, appropriate image and checksum URLs, and `ssh_user` if known. The catalog accepts fields documented in the [built-in entry files](../os/). For images referenced by an upstream checksum list, `sum_pattern` can select the intended filename pattern.

A missing or mismatched declared checksum prevents installation. For an explicitly trusted custom entry without a checksum source, `allow_unverified=yes` opts into an unverified download. Linked cloud bases still require SHA-256 or SHA-512 verification. Maintain trusted upstream URLs and only provision media you intend to execute.
