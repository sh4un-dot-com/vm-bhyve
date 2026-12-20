## vm-bhyve

Management system for FreeBSD bhyve virtual machines.

### What's new on this fork

* **KDE Plasma menu and system tray.** `make install` adds the application menu entry and starts the tray icon at login. The window starts and stops guests, applies a profile, searches each list, and shows details for the selected guest. See [KDE Plasma](#kde-plasma).
* **Guest install catalog.** FreeBSD, OpenBSD, NetBSD, DragonFly, MidnightBSD, Debian, Ubuntu, CachyOS, Arch, Fedora, Bazzite, Bazzite NVIDIA, Tails, Windows 11, and openSUSE. `vm os versions` reads the current image from each upstream.
* **Workspace profiles.** `vm profile apply gaming` hands an NVIDIA GPU and a whole USB controller to a Linux guest and gives them back on the way out. The picture comes from the GPU's own outputs.
* **Windows 11 TPM.** The windows11 template starts swtpm. The ISO is still saved by hand. Secure Boot keys are the ones in the bhyve UEFI firmware.
* **NetBSD 11 and MidnightBSD.** NetBSD installs with UEFI and an nvme disk. MidnightBSD is a catalog entry, and its `uname -K` is mapped onto a FreeBSD 13 osreldate so later FreeBSD gates do not treat it as newer than FreeBSD 14.
* **Poweroff and MAC.** `vm poweroff` destroys a guest stuck in the bootloader. A MAC you remove stays removed. `vm create` still writes a stable address.

Stock FreeBSD 15.x passthrough gaps are still there: No Snoop, the hypervisor CPUID check, the Blackwell GSP reboot hang, and PCI config snapshotted before FLR finishes. This fork does not patch the kernel.

## About

This fork is a FreeBSD KDE desktop that uses bhyve for the other operating systems. The host keeps daily work. A profile moves the NVIDIA card and one USB controller to a Linux guest for games, VR, or a heavy GPU job, then moves them back.

The upstream project is by Matt Churchyard, with later FreeBSD work from Koichiro Iwao (metalefty) and the other people in the [freebsd/vm-bhyve](https://github.com/freebsd/vm-bhyve) history. Those commits are the base of this repository.

### Also in vm-bhyve

Some of the main features include:

* Windows/UEFI support
* Simple commands to create/start/stop bhyve instances
* Simple configuration file format
* Virtual switches supporting vlans & automatic device creation
* ZFS support
* FreeBSD/MidnightBSD/NetBSD/OpenBSD/Linux guest support
* Automatic assignment of console devices to access guest console
* Integration with rc.d startup/shutdown
* Guest reboot handling
* Designed with multiple compute nodes + shared storage in mind (NFS/iSCSI/etc)
* Multiple datastores
* VNC graphics & tmux support (1.1+ only. See wiki for instructions)
* PCI group checks, exclusive device ownership, and workspace profiles
* Guest install catalog for FreeBSD, OpenBSD, NetBSD, DragonFly, MidnightBSD, Debian, Ubuntu, CachyOS, Arch, Fedora, Bazzite, Tails, Windows 11, and openSUSE. `vm os versions` reads the current release from each upstream
* Dependency free[[*](#optional-dependencies)]

### Optional dependencies

Some additional packages may be required in certain circumstances:

* `sysutils/grub2-bhyve` is required to run guests that need a Grub bootloader
* `sysutils/bhyve-firmware` is required to run UEFI guests
* `sysutils/tmux` is needed to use tmux console access instead of cu/nmdm
* `net-mgmt/gnu-ipcalc` performs stricter CIDR notation validation when available
* `devel/pyside6` (for example `py311-pyside6`) is required for the KDE Plasma window. A Plasma desktop already provides `plasma6-plasma-integration`, which places the icon in the system tray.
* `sysutils/polkit` and the Plasma Polkit authentication agent are used by the graphical manager. `net/krdc` or TigerVNC provides graphical guest consoles.

## KDE Plasma

`make install` registers the window with KDE. Nothing has to be added by hand in the menu editor.

* `/usr/local/share/applications/vm-bhyve.desktop` is the system menu entry, under System.
* `/usr/local/etc/xdg/autostart/vm-bhyve-tray.desktop` starts the tray icon when Plasma logs in.
* `/usr/local/share/icons/hicolor/scalable/apps/vm-bhyve.svg` is the menu and tray icon.
* `/usr/local/bin/vm-bhyve-plasma` is the program. `--tray` starts it in the tray. A second launch raises the window that is already running.

Both desktop files set `OnlyShowIn=KDE`. Log out and back in once after install so Plasma reads the new files.

The window is the daily manager. Guests can be started, stopped, restarted, suspended, snapshotted, and opened in a console or remote desktop. Profiles preview and apply workspace transitions. The catalog fetches installers and deploys cloud VMs, and Devices includes the GPU passthrough wizard. Snapshots manages ZFS restore points, clones, retention and backups. Jails manages native and Bastille services, and Diagnostics reports host readiness. Search filters the current page. Closing the window leaves the tray icon running, with Quit available from the tray menu.

The application runs as the desktop user. A restricted Polkit helper authorizes
guest management and accepts only the commands exposed by the window. Local
active members of the `wheel` group can refresh guest information without
repeated password prompts. The Authorize button uses the KDE authentication
dialog for administrative operations. A root session can run `vm` directly.

For installations using an existing trusted administrator doas policy, set
`VM_PLASMA_ELEVATE=doas` before launching the application. The default is
Polkit. The standard FreeBSD doas port does not provide the persistence needed
by a terminal-less tray process.

The Guests page provides separate Serial and Display actions. Display connects
to a guest's VNC endpoint using KRDC or TigerVNC. The bundled graphical
installer templates turn graphics on and bind to localhost. Existing guest
configurations use the new localhost default when `graphics_listen` is unset.
Set an explicit address for intentionally remote consoles.

The tray and window refresh guest state automatically. Pending operations,
command output and failures remain visible in the manager.

Install the Qt binding that matches the system Python:

    pkg install py311-pyside6 polkit plasma6-polkit-kde-agent-1

For a headless installation use `make install-core`. Install the desktop component later with `make install-ui`.

### See the GitHub wiki for more information and examples

For most users, I recommend using the version in ports (1.7+).
Main development happens in the master branch on GitHub and it may contain broken or incomplete features.

### Support Lifecycle

vm-bhyve support aligns with FreeBSD's official support lifecycle.

In other words, the latest vm-bhyve release supports the FreeBSD versions
that are supported at the time of its release.  See also
[FreeBSD Release Information](https://www.freebsd.org/releases/).

## Quick-Start

A simple overview of the commands needed to install vm-bhyve and start a FreeBSD guest.
See the sections below for more in-depth details.

    1. pkg install vm-bhyve
    2. zfs create pool/vm
    3. sysrc vm_enable="YES"
    4. sysrc vm_dir="zfs:pool/vm"
    5. vm init
    6. cp /usr/local/share/examples/vm-bhyve/* /mountpoint/for/pool/vm/.templates/
    7. vm switch create public
    8. vm switch add public em0
    9. vm os fetch freebsd
    10. vm os install freebsd myguest
    11. vm console myguest

- [ ] Line 1
Install vm-bhyve

- [ ] Line 2
Create a dataset for your virtual machines.
If you're not using ZFS, just create a normal directory.

- [ ] Lines 3-4
Enable vm-bhyve in /etc/rc.conf and set the dataset to use.
If not using ZFS, just set `vm_dir="/my/vm/folder"`.

- [ ] Line 5
Run the `vm init` command to create the required directories under $vm_dir and load kernel modules.

- [ ] Line 6
Install the sample templates that come with vm-bhyve.

- [ ] Lines 7-8
Create a virtual switch called 'public' and attach your network interface to it.
Replace `em0` with whatever interface connects your machine to the network.

- [ ] Line 9
Fetch the current FreeBSD RELEASE installer. `vm os fetch freebsd` asks the FreeBSD download site for the newest numbered RELEASE, stores the bootonly ISO, and checks the published SHA256. A CURRENT snapshot lives in a different directory and is not the file this command selects.

- [ ] Lines 10-11
Create `myguest` from the `freebsd` template and boot the installer, then connect to its console. `vm os install` creates the guest when it does not already exist. The template uses bhyveload. Proceed through the installation as usual. Leave the console with ~ and Ctrl-D.

## Install

Download the latest release from GitHub, or install `sysutils/vm-bhyve`

To install, just run the following command inside the vm-bhyve source directory

    # make install

If you want to run guests other than FreeBSD, you will need the UEFI firmware;

    # pkg install bhyve-firmware

## Initial configuration

First of all, you will need a directory to store all your virtual machines and vm-bhyve configuration.
If you are not using ZFS, just create a normal directory:

    # mkdir /somefolder/vm

If you are using ZFS, create a dataset to hold vm-bhyve data

    # zfs create pool/vm

Now update /etc/rc.conf to enable vm-bhyve, and tell it where your directory is

    vm_enable="YES"
    vm_dir="/somefolder/vm"

Or with ZFS:

    vm_enable="YES"
    vm_dir="zfs:pool/vm"

This directory will be referred to as $vm_dir in the rest of this readme.

Now run the following command to create the directories used to store vm-bhyve configuration and
load any necessary kernel modules. This needs to be run once after each host reboot, which is
normally handled by the rc.d script

    # vm init

## Virtual machine templates

When creating a virtual machine, you use a template which defines how much memory to give the guest,
how many cpu cores, and networking/disk configuration. The templates are all stored inside $vm_dir/.templates.
To install the sample templates, run the following command:

    # cp /usr/local/share/examples/vm-bhyve/* /my/vm/path/.templates/

If you look inside the template files with a text editor, you will see they are very simple. You
can create as many templates as you like. For example you could have web-server.conf, containing the setting
for your web servers, or freebsd-large.conf for large FreeBSD guests, and so on. This is the contents of
the default template:

    guest="freebsd"
    loader="bhyveload"
    cpu=1
    memory=256M
    disk0_type="virtio-blk"
    disk0_name="disk0.img"
    network0_type="virtio-net"
    network0_switch="public"

You will notice that each template is set to create one network interface. You can easily add more network
interfaces by duplicating the two network configuration options and incrementing the number. In general you
will not want to change the type from 'virtio-net', but you will notice the first interface is set to connect
to a switch called 'public'. See the next section for details on how to configure virtual switches.

I recommend reading the man page or `sample-templates/config.sample` for a full list of supported template
options and a description of their purpose. Almost all bhyve functionality is supported and a large variety
of network/storage configurations can be achieved.

## Virtual Switches

When a guest is started, each network interface is automatically connected to the virtual switch specified
in the configuration file. By default all the sample templates connect to a switch called 'public', although
you can use any name. The following section shows how to create a switch called 'public', and configure various
settings:

    # vm switch create public

If you just want to bridge guests to your physical network, add the appropriate real interface to the switch.
Obviously you will need to replace em0 here with the correct interface name on your system:

    # vm switch add public em0

FreeBSD 15 loads a bridge only when the bridge modules are loaded. `ifconfig -C` lists the cloners that are available. Add these lines to `/boot/loader.conf` and reboot so `vm switch add` can create the bridge:

    if_bridge_load="YES"
    bridgestp_load="YES"

FreeBSD 15 warns when a member interface such as em0 still has an IP address. Put the host address on the bridge with `vm switch address public 192.0.2.10/24` once another login path reaches the machine.

If you want guest traffic to be on a specific VLAN when leaving the host, specify a vlan number. To turn
off vlans, just set the vlan number to 0:

    # vm switch vlan public 10
    # vm switch vlan public 0

You can view current switch configuration using the list command:

    # vm switch list

## Creating virtual machines

Use one of the following command to create a new virtual machine:

    # vm create testvm
    # vm create -t templatename -s 50G testvm

The first example uses the default.conf template, and will create a 20GB disk image. The second
example specifies the templatename.conf template, and tells vm-bhyve to create a 50GB disk.

The guest catalog installs the current FreeBSD RELEASE. `vm os show freebsd` prints the address and checksum before anything is downloaded.

    # vm os fetch freebsd
    # vm os install freebsd testvm
    # vm console testvm

`vm os install` creates the guest from the `freebsd` template when that guest does not exist. It downloads the bootonly ISO when the ISO store does not already have a matching file, then starts the installer in the background. The other catalog names take the same two commands. See [Guest operating systems](#guest-operating-systems).

To install from an ISO you downloaded yourself, store it with `vm iso` and pass the filename:

    # vm iso <url>
    # vm install testvm <filename.iso>
    # vm console testvm

`vm install -f` runs that guest on your terminal. You get the shell back when the guest shuts down.

Once installation has finished, you can reboot the guest from inside the console and it will boot up into
the new OS (assuming installation was successful). Further reboots will work as expected and
the guest can be shutdown in the normal way. As the console uses the cu command, type ~+Ctrl-D to exit
back to your host.

The following commands start and stop virtual machines:

    # vm start testvm
    # vm stop testvm

The basic configuration of each machine and state can be viewed using the list command:

    # vm list
    NAME            GUEST      LOADER      CPU    MEMORY    AUTOSTART    STATE
    alpine          linux      default     1      512M      No           Stopped
    c7              linux      default     1      512M      Yes [2]      Stopped
    centos          linux      default     1      512M      No           Stopped
    debian          linux      default     1      512M      No           Stopped
    fbsd            freebsd    default     1      256M      No           Stopped
    netbsd          generic    grub        1      256M      No           Stopped
    openbsd         generic    grub        1      256M      No           Stopped
    pf              freebsd    default     1      256M      Yes [1]      Stopped
    ubuntu          linux      default     1      512M      No           Stopped
    wintest         windows    default     2      2G        No           Running (2796)

All running machines can be stopped using the stopall command

    # vm stopall

On host boot, vm-bhyve will use the 'vm startall' command to start all machines. You can
control which guests start automatically using the following variables in /etc/rc.conf:

    vm_list="vm1 vm2"
    vm_delay="5"

The first defines the list of machines to start on boot, and the order to start them. The second
is the number of seconds to wait between starting each one. 5 seconds is the recommended setting,
although a longer delay is useful if you have disk intensive guests and don't want them all booting
at the same time.

There's also a command which opens a guest's configuration file in your default text editor, allowing
you to easily make changes to the configuration. Please note that changes only take effect after
a full shutdown and restart of the guest

    # vm configure testvm

See the man page for a full description of all available commands.

    # man vm

## Using cloud images

You can use cloud images to create virtual machines. The `vm img` command will download the image to datastore and
uncompress it if needed (.xz, .tar.gz, and .gz files are supported). The image should be in RAW or QCOW2 format.
To use this feature you'll need install qemu-tools package:

    # pkg install qemu-tools

To launch FreeBSD using an official cloud image, name the image yourself. Installer ISOs are in [Guest operating systems](#guest-operating-systems).

    # vm img https://download.freebsd.org/ftp/releases/VM-IMAGES/14.3-RELEASE/amd64/Latest/FreeBSD-14.3-RELEASE-amd64.raw.xz
    # vm create -t freebsd-zvol -i FreeBSD-14.3-RELEASE-amd64.raw freebsd-cloud
    # vm start freebsd-cloud

To list downloaded images:

    # vm img
    DATASTORE           FILENAME
    default             CentOS-7-x86_64-GenericCloud-20180930_02.raw
    default             debian-9-openstack-amd64.qcow2
    default             Fedora-AtomicHost-28-1.1.x86_64.raw
    default             FreeBSD-14.3-RELEASE-amd64.raw
    default             xenial-server-cloudimg-amd64-uefi1.img

## Using cloud-init

vm-bhyve has basic support for providing cloud-init configuration to the guest. You can enable it with `-C` option
to `vm create` command. You can also pass public SSH key to be injected into the guest with option `-k <file>`.
The public key file can contain multiple public SSH keys, one per line, in the `authorized_keys` format.

Also `vm create` has option `-n "interface=;ip=;gateway4=;gateway6=;nameservers=;searchdomains=;hostname="` that allows to set network parameters.
Example of netconfig parameters: `interface=vtnet0;ip=10.0.0.2/24,2001:db8::1234/64;gateway4=10.0.0.1;gateway6=2001:db8::1;nameservers=1.1.1.1,8.8.8.8,2001:db8::5353;searchdomains=example.com,example.org` .
`ip` may contain one IPv4 address and one IPv6 with `,` as the delimiter.

Example:

    # vm create -t linux -i xenial-server-cloudimg-amd64-uefi1.img -C -k ~/.ssh/id_rsa.pub cloud-init-ubuntu
    # vm start cloud-init-ubuntu
    Starting cloud-init-ubuntu
    * found guest in /zroot/vm/cloud-init-ubuntu
    * booting...
    # ssh ubuntu@192.168.0.91
    The authenticity of host '192.168.0.91 (192.168.0.91)' can't be established.
    ECDSA key fingerprint is SHA256:6s9uReyhsIXRv0dVRcBCKMHtY0kDYRV7zbM7ot6u604.
    No matching host key fingerprint found in DNS.
    Are you sure you want to continue connecting (yes/no)? yes
    Warning: Permanently added '192.168.0.91' (ECDSA) to the list of known hosts.
    Welcome to Ubuntu 16.04.5 LTS (GNU/Linux 4.4.0-141-generic x86_64)

### Editing cloud-init configuration

To edit generated cloud-init configuration files, such as meta-data, network-config and user-data, specify the configuration file for the `vm configure` command.
Please note that cloud-init typically runs only on the first boot. Any changes made after the first boot does not take effect.

```
# vm configure <name> user-data
```

## Adding custom disks

Scenario: If you have a vm on one zpool and would like to add a new virtual disk to it that resides on a different zpool.

Manually create a sparse-zvol (in this case 50G in size).

    # zfs create -sV 50G -o volmode=dev "zpool2/vm/yourvm/disk1"

Add it to your vm config file.
Please note, for Windows guests the type will need to be `ahci-hd`, as it does not have virtio-blk drivers.

    # vm configure yourvm

    disk1_name="/dev/zvol/zpool2/vm/yourvm/disk1"
    disk1_type="virtio-blk"
    disk1_dev="custom"

Restart your vm.

## Windows Support

Please see the Windows section in the [Wiki](https://github.com/freebsd/vm-bhyve/wiki/Running-Windows)

## arm64 Support

Guests can be run on arm64 hosts. An arm64 guest always boots from a boot ROM,
which on this platform is the U-Boot image from the `u-boot-bhyve-arm64`
package, so guests need `loader="uboot"`. The `freebsd-arm64.conf` sample
template is a suitable starting point.

    pkg install u-boot-bhyve-arm64
    vm create -t freebsd-arm64 myguest

Linux guests work as well, using the `linux-arm64.conf` template. U-Boot looks
for `/efi/boot/bootaa64.efi` on the first virtio-blk device, which is the
removable media path distribution cloud images already carry, so writing such an
image into `disk0` is enough to boot it. A Debian 13 arm64 cloud image boots
this way without any guest-side changes. The installer catalog filters entries
by the host architecture. On arm64 it offers Debian, Ubuntu and FreeBSD cloud
disks with the appropriate U-Boot template:

    pkg install u-boot-bhyve-arm64 qemu-tools
    vm os fetch debian-arm64
    vm os deploy -k /path/to/id_ed25519.pub debian myguest

The public key is injected through cloud-init so the guest can be accessed over
SSH.

The `bhyveload`, `grub` and `uefi` loaders have no arm64 equivalent and are
rejected on these hosts. `bhyve` also provides a single console device rather
than a pair of com ports, so only the first entry in `comports` is used, and
`utctime` has no effect. A graphical console, sound and PCI passthrough are
untested on arm64.

## Desktop profiles and GPU handoff

`vm device` shows PCI devices, a conservative PCI topology group derived from bridge windows and enabled ACS redirects, and which guest currently owns a device. `vm device check <guest>` runs the same checks a start will run: one owner, the device is bound to `ppt`, the group does not contain a disk, and (when `passthru_strict="yes"`) every other member of the group is in the guest's `passthru` list.

`vm profile apply <name>` is the switch between a FreeBSD desktop and a Linux guest that owns a real GPU. A profile stops one set of guests, snapshots their ZFS datasets, moves the named PCI devices onto `ppt`, and starts the next guest. Stopping that guest gives dynamically attached devices back to the host driver that had them. Devices reserved with `pptdevs` in `loader.conf` stay on `ppt`.

```
vm create -t linux-gpu cachyos
vm profile check gaming
vm profile apply gaming
vm profile apply desktop
```

Sample profiles are `desktop`, `work`, `dev`, `gaming`, and `clean`. They are copied into `$vm_dir/.config/profiles/` by `vm init`. Edit the guest names and the `handoff` BSF list before applying them. Reset of a passed-through card runs only when the guest sets `passthru_reset="yes"` and `$vm_dir/.config/pci-quirks.conf` marks that BSF `yes`.

Profile transitions are serialized. Startup is verified against a live bhyve
process, and PCI reservations remain in effect while the guest starts, reboots
and releases its devices. If a transition fails, the manager attempts to
restore the previous running guests and driver assignments. `vm profile status`
reports a degraded profile if its live state has drifted.

Optional profile settings are `start_timeout` (30 seconds by default),
`stop_timeout` (45 seconds), and `force_poweroff` (default `no`). A slow
shutdown aborts the switch unless forced shutdown was explicitly enabled.

The gaming guest's picture comes from the GPU's own outputs. `display_hook` in the profile is a shell command for a monitor input switch. A whole USB controller in `handoff` is the low-latency path for a Quest headset, a gamepad, or a joystick. bhyve does not pass through a single USB device, and it does not provide the shared-memory device Looking Glass needs.

## Guest operating systems

The amd64 install list is FreeBSD, OpenBSD, NetBSD, DragonFly, MidnightBSD, Debian, Ubuntu, CachyOS, Arch, Fedora, Bazzite, Bazzite with NVIDIA drivers, Tails, Windows 11, openSUSE Tumbleweed, and openSUSE Leap. `vm os list` prints it with no network. `vm os versions` asks each upstream for the current image. `vm os fetch <name>` downloads that image into the ISO store and checks the published checksum. `vm os install <name> [guest]` creates the guest when it is missing and boots the installer.

```
vm os list
vm os versions
vm os show freebsd
vm os fetch freebsd
vm os install freebsd myguest
vm os fetch cachyos
vm os install cachyos cachyos
```

`vm os menu` is the same set of choices in `bsddialog` or `dialog` when one of those is installed and standard output is a terminal. The pictures below are the text interface, captured from `vm os list`, `vm os versions`, and `vm os show` on 2026-12-20. Long notes are wrapped to the window. This host had neither dialog program, so the menu itself is not pictured. The versions move when the upstreams publish a new image. Run `vm os versions` again for the current set.

![vm os list](docs/images/os-list.png)

![vm os versions](docs/images/os-versions.png)

![vm os show freebsd](docs/images/os-show-freebsd.png)

![vm os show midnightbsd](docs/images/os-show-midnightbsd.png)

![vm os show cachyos](docs/images/os-show-cachyos.png)

The `override` line follows `$vm_dir`. The captures above used `/vm`.

| id | What `vm os fetch` stores | Disk | CPU | Memory |
| --- | --- | --- | --- | --- |
| `freebsd` | Newest RELEASE bootonly ISO. A CURRENT snapshot is a different directory. The guest boots with bhyveload. | 32G | 2 | 2G |
| `openbsd` | Newest release `installXX.iso`. The template turns the graphical console on for the installer. | 20G | 2 | 2G |
| `netbsd` | Newest numbered amd64 ISO. The guest boots with UEFI and an nvme disk. Checksums are MD5. | 20G | 2 | 2G |
| `dragonfly` | Newest release ISO. The installer needs an ahci disk and a graphical console. HAMMER wants 4G. | 40G | 2 | 4G |
| `midnightbsd` | Newest numbered bootonly ISO. The guest boots with UEFI. | 32G | 2 | 2G |
| `debian` | Current stable amd64 netinst. UEFI. | 32G | 2 | 2G |
| `ubuntu` | Newest supported LTS live-server image. A published point release wins over the base image. UEFI. | 32G | 2 | 2G |
| `cachyos` | Newest desktop ISO. After install, `linux-gpu` or `vm profile apply gaming` is the NVIDIA handoff. | 64G | 4 | 8G |
| `arch` | Current Arch install ISO. UEFI. | 20G | 2 | 2G |
| `fedora` | Current Fedora Workstation live ISO. | 40G | 2 | 4G |
| `bazzite` | Stable desktop live ISO for AMD and Intel. | 64G | 4 | 8G |
| `bazzite-nvidia` | Stable nvidia-open live ISO, for a guest that will receive an NVIDIA card. | 64G | 4 | 8G |
| `tails` | Stable image from the official Tails feed. | 16G | 2 | 4G |
| `windows11` | No download. Save the x64 ISO yourself. The catalog name for that page is 26H2. | 64G | 4 | 8G |
| `opensuse` | Current Tumbleweed DVD snapshot. | 40G | 2 | 4G |
| `opensuse-leap` | Current Leap offline x86_64 installer. The version is read from the mirror. | 40G | 2 | 4G |

Windows 11 is the version named on Microsoft's download page. Microsoft creates the download link in the browser, so `vm os fetch windows11` prints that page and looks for an x64 ISO already saved as `$vm_dir/.iso/windows11.iso` (also `Win11*.iso` or `Windows11*.iso`). The windows11 template starts swtpm for TPM 2.0. Install that package first (`pkg install swtpm`). The template sets `uefi_vars="yes"`, which the firmware needs in order to keep its variables. Secure Boot keys are the ones shipped in the bhyve UEFI firmware. This tool does not enroll Microsoft keys. A guest reboot keeps the same swtpm process, so the TPM state survives that reboot. A later start loads the saved TPM state. BitLocker can still ask for a recovery key.

Tails is fetched from the official feed. A Tails guest is visible to the host. The amnesic path is a USB stick.

MidnightBSD is the newest numbered bootonly ISO from the discovery mirror. The guest boots with UEFI. The sample templates `legacy-alpine`, `legacy-debian`, `legacy-ubuntu`, `legacy-gentoo`, and `legacy-arch` boot with Grub and are the old examples. Catalog Debian, Ubuntu, Arch, NetBSD, and MidnightBSD boot with UEFI.

A file at `$vm_dir/.config/os/<name>.conf` replaces settings for that name. A new file there is another operating system. The built-in catalog is read on each run, so a later vm-bhyve update can change an upstream address. The override file keeps only the keys you set.

Downloads are written to temporary files, matched against the selected image's
published checksum and then atomically moved into the image store. A missing
or incorrect declared checksum stops the download. For a trusted custom entry
with no checksum source, set `allow_unverified=yes` explicitly. Windows media
is supplied manually and should be verified using Microsoft's published hash.
Disk-image entries use `kind=disk`, a compatible `arch` and template, and a
public SSH key supplied with `vm os install -k`.

For example, a custom ISO catalog entry can contain:

```conf
name=My image
summary=A local install ISO
resolver=static
iso_url=https://mirror.example/my.iso
sum_url=https://mirror.example/my.iso.sha256
version=1
disk=40G
cpu=2
memory=4G
```

### Instant cloud VMs

`vm os deploy` imports a verified cloud disk, sizes the virtual hardware,
generates a NoCloud seed, and starts the guest. Install `qemu-tools` and the
firmware reported by `vm doctor`. A network switch named `public` is used by
the shipped cloud templates.

```sh
vm os deploy -c 4 -m 8G -s 48G -k ~/.ssh/id_ed25519.pub debian devbox
vm os deploy -d fast -k ~/.ssh/id_ed25519.pub ubuntu ubuntubox
vm os deploy -N -k ~/.ssh/id_ed25519.pub freebsd bsdbox
vm os deploy -n 'ip=192.0.2.10/24;gateway4=192.0.2.1;nameservers=192.0.2.1' \
    -k ~/.ssh/id_ed25519.pub debian staticbox
```

Short names choose compatible cloud entries for the host. Explicit catalog IDs
can also be selected from the Plasma catalog. `-N` creates a stopped guest.
Debian and Ubuntu use their cloud-init `debian` and `ubuntu` users. FreeBSD
release `BASIC-CLOUDINIT` images use nuageinit and the `freebsd` user; the
compressed upstream image is verified and decompressed in a temporary file.
These entries are available for amd64 and arm64. Both Linux and BSD images
use the NoCloud seed mechanism. [NoCloud documentation](https://docs.cloud-init.io/en/latest/reference/datasources/nocloud.html), [FreeBSD VM image releases](https://download.freebsd.org/releases/VM-IMAGES/)

### Larger guests and host capacity

`vm limits` reports the host's logical CPUs, physical RAM and active bhyve
vCPU ceiling. `vm os install` and `vm os deploy` both accept CPU, memory,
disk, datastore and storage-preset overrides for new guests. The Plasma
catalog offers editable resource sizes and 8, 16 and 32 vCPU presets within
the reported host limit.

```sh
vm limits -J
vm os install -c 16 -m 32G -s 256G windows11 winbox
vm os deploy -c 32 -m 64G -s 512G -k ~/.ssh/id_ed25519.pub debian compute01
vm create -t linux-workstation workstation
vm create -t linux-gpu-large gamebox
vm create -t windows11-large winwork
```

The installed examples include `linux-workstation` and `freebsd-large`
(8 vCPUs, 16G RAM, 128G disk), plus `linux-gpu-large`, `windows11-large`
and `linux-arm64-large` (16 vCPUs, 32G RAM, 256G disk). The GPU template
uses wired memory and is ready for the device wizard. The Windows 11
templates present one virtual socket with an automatically derived core
count (`cpu_cores=auto`), including when `-c` overrides the template.
On amd64 and arm64, the VMM's actual capacity governs each guest's CPU
count. Recent FreeBSD releases expose this as `hw.vmm.maxcpu`, which can
be adjusted as a loader tunable. Profile previews show estimated aggregate
CPU and RAM use, including the guests that remain running. Wired guests
require sufficient physical host memory. [bhyve manual](https://man.freebsd.org/cgi/man.cgi?query=bhyve&sektion=8&manpath=FreeBSD+15.2-RELEASE+and+Ports.quarterly)

### Bridge-free networking with SLIRP

On FreeBSD 15.1 and later, install the `libslirp` package to use bhyve's
SLIRP NAT backend. `vm doctor` and `vm limits` check for the necessary
helper and library. This backend supplies DHCP and DNS on 10.0.2.0/24
and is useful on Wi-Fi and other hosts without a virtual switch.

```sh
pkg install libslirp
vm os deploy -b slirp -H 'tcp:127.0.0.1:2222-:22' \
    -k ~/.ssh/id_ed25519.pub debian natbox
ssh -p 2222 debian@127.0.0.1
# After natbox has shut down, change its forwarding port.
vm perf nic -b slirp -H 'tcp:127.0.0.1:2223-:22' natbox 0 virtio-net
```

Choose a unique host port for each guest. `-H` uses the native
`proto:hostaddr:hostport-guestaddr:guestport` format. Multiple rules can be
separated by semicolons. A loopback host address exposes a service locally,
and an empty host address binds all IPv4 interfaces. Direct guest settings
are `networkN_backend="slirp"`, `networkN_slirp_open="yes"` and
`networkN_slirp_hostfwd`. DHCP is the default, and static cloud-init
addresses on the native SLIRP subnet are supported. The Performance page
can configure SLIRP on stopped guests and the catalog supports it for new
guests. Linked guest clones receive fresh MACs and clear existing SLIRP
port forwards so each clone can be assigned its own endpoints.

The NAT backend performs packet handling in user space. Use virtual
switch networking for higher-throughput transfers and gaming workloads.
The SLIRP feature was inspired by the [amutu vm-bhyve fork](https://github.com/amutu/vm-bhyve/commit/d14d02fd0cd39bb5d3ea02b3de132c89337c2184).

### Vulkan and Proton

Proton and the Vulkan drivers inside a Linux guest are updated by that guest after installation. Steam updates Proton. CachyOS and Arch update packages with `pacman`. Bazzite updates with `rpm-ostree`. `vm os fetch` stores the current installer and checks the checksum published for that file. Run it again when you want a newer install image. The running guest keeps its own packages current after that.

Vulkan for a program on the FreeBSD desktop, including llama.cpp, comes from FreeBSD packages: the NVIDIA driver or `graphics/drm-kmod`, and the Vulkan loader. `pkg` updates that stack.

A current guest ISO leaves the FreeBSD bhyve passthrough gaps in place. On stock 15.x those include No Snoop together with the BAR0 config mirror, the hypervisor CPUID check in the NVIDIA Linux driver, the Blackwell GSP reboot hang ("unexpected WPR2 already up"), and PCI config being snapshotted before FLR finishes. IRQ delivery for passthrough is fixed in 14 and 15. Display passthrough is behind compute passthrough. The catalog does not patch the kernel. Passing an NVIDIA GPU through to a Linux guest is usable where that guest already survives it, and it is not a promise for every card.

The windows11 swtpm process is a guest TPM. It leaves those PCI gaps as they are. A headless compute guest can blacklist `nvidia_drm` and `nvidia_modeset` inside Linux. The comments in the `linux-gpu` template give that file. A gaming guest that drives a monitor keeps those modules. Forced poweroff while the guest driver is loaded can leave the Blackwell GSP firmware running.

## Machine-readable output and tests

List commands accept `-T` for escaped TSV with headers or `-J` for a JSON
array of objects with those same column names. All values are strings,
including empty values. Examples include `vm list -J -a`, `vm profile list -J`,
`vm profile plan -J gaming`, `vm device groups -J`, `vm os list -J`,
`vm snapshot list -J`, `vm jail list -J`, `vm switch list -J`,
`vm datastore list -J`, `vm limits -J` and `vm doctor -J`. Plasma consumes
the JSON interface and also accepts TSV. Diagnostics and dry-run reports
contain status fields such as `ERROR` or `Blocked` for automation to inspect.

Run `make test-shell` for the shell fixtures and native file-lock checks.
Run `make test-ui` with PySide6 installed for the offscreen desktop checks.
The CI workflow also runs `make test-freebsd` as root inside FreeBSD 14.x
and 15.x amd64 VMs and a FreeBSD 15.x arm64 VM.
That test creates a disposable file-backed ZFS pool and persistent test jail,
exercises real snapshots, clones, rollback, full/incremental replication and
jail discovery, tests native SLIRP configuration where supported, and
removes the test resources. Live bhyve and physical PCI
handoff need virtualization-capable FreeBSD hardware.

## Day-to-day workspace management

### Host diagnostics and profile previews

`vm doctor` checks host and guest configuration before normal initialization,
including missing firmware, kernel modules, IOMMU support, TPM tooling,
virtual switches, storage, and required cloud image tools. The Diagnostics
page runs the same report. `vm profile plan gaming` previews the proposed
guest and jail transitions, PCI handoffs, estimated vCPU and memory totals,
snapshots, boot environment and hooks. The Profiles page shows this preview
before applying a profile. It checks startup firmware, virtual disk paths,
CPU topology, configured networking and PCI ownership using read-only probes.

### GPU passthrough wizard

`vm device wizard` discovers GPU and USB controller groups, includes the
associated PCI functions, identifies current owners and flags unsafe groups.
Select a stopped guest and actual BSF values from the listing, then preview
and create a new profile. For example, with a secondary GPU at `1/0/0` and a
dedicated USB controller at `2/0/0`:

```sh
vm device wizard
vm device wizard plan gaming-new gamebox 1/0/0 2/0/0
vm device wizard create gaming-new gamebox 1/0/0 2/0/0
vm profile plan gaming-new
vm profile apply gaming-new
```

Creation updates the stopped guest's passthrough settings and writes a new
profile. Review the preview, any guests in the stop set, and the physical USB
connections on the selected controller before applying. The Devices page has
the same wizard and supports selecting multiple eligible USB controllers
for one GPU workspace.

### Guest networking, remote access and Ansible

`vm list -a` identifies guest IP addresses by virtual NIC MAC using the host's
ARP/NDP caches and current dnsmasq leases. To include other dnsmasq-format
lease files, configure `vm set 'ip_leases=/var/db/dnsmasq.leases /path/to/leases'`.
On routed networks where the host cannot observe a guest's MAC, add an
explicit address to the guest configuration:

```conf
guest_ip="192.0.2.10,2001:db8::10"
ssh_user="debian"
moonlight_app="Desktop"
```

The Guests page shows the address source. **Display** opens the bhyve VNC
console through KRDC or TigerVNC, including graphical installers. **Connect**
uses the guest address for SSH, RDP, guest VNC and Moonlight. Install KRDC
and Konsole (or xterm) for the corresponding connections. Guest-side SSH,
RDP or VNC services must be running and reachable. [KRDC command-line documentation](https://docs.kde.org/trunk_kf6/en/krdc/krdc/command-line.html)

For running SLIRP guests, `vm list -J -a` reports `SSH_HOST`, `SSH_PORT`,
`RDP_HOST`, `RDP_PORT`, `VNC_HOST` and `VNC_PORT` when those TCP services
have explicit forwards. The Connect menu uses those endpoints automatically,
and a catalog installer can open its graphical console once it is ready.

For Ansible, the installed inventory script accepts `--list` and `--host`.
Guests with known addresses are grouped under `vm_bhyve` and `tag_<name>`
(punctuation in tag names becomes underscores). The root CLI can be used
directly, or the Plasma **More → Export Ansible inventory** action saves a
static JSON inventory for use from the desktop or another host.
SLIRP SSH forwards contribute `ansible_host` and `ansible_port` to the
inventory of running guests. A loopback forward is reachable from the
FreeBSD host itself.

```sh
vm inventory --list
vm inventory --host devbox
ansible-inventory -i /usr/local/sbin/vm-bhyve-inventory --list
```

The executable inventory requires the same host privileges as `vm list`.
[Ansible dynamic inventory](https://docs.ansible.com/projects/ansible/latest/inventory_guide/intro_dynamic_inventory.html)

### Sunshine and Moonlight streaming

Install Sunshine inside the Linux or Windows gaming guest, using its distro
package or Windows installer. With the GPU and its driver operational, configure
Sunshine's encoder and applications (for example Desktop or Steam) in its web UI.
Install the FreeBSD `games/moonlight-qt` port or its corresponding package on
the desktop. Start the gaming profile, allow the guest to acquire an address,
and choose **Connect → Pair Moonlight** in Plasma. Enter the displayed PIN in
Sunshine, then choose **Stream with Moonlight**. Set `moonlight_app` to the
Sunshine application name when a guest should launch something other than
Desktop. The manager invokes the native Moonlight client as the desktop user.
[Sunshine documentation](https://docs.lizardbyte.dev/projects/sunshine/latest/), [Moonlight Qt FreeBSD port](https://cgit.freebsd.org/ports/tree/games/moonlight-qt)

### Performance manager

The **Performance** page provides hardware-aware profile tuning, live host
and guest metrics, saved benchmarks, storage placement, network tests and
remote connection settings. The same operations are available through the
CLI, with JSON output for automation.

```sh
vm perf audit
vm perf plan gaming
vm perf apply gaming
vm profile plan gaming
vm profile apply gaming
vm perf sample cachyos
vm perf monitor -J -i 2 cachyos
vm watch -v -j
```

The tuning plan reads the scheduler's physical CPU groups and the host's
allowed CPU mask. It allocates distinct sibling groups to managed vCPUs,
checks projected guest memory plus the host reserve, prefers a single NUMA
domain when one fits, and can assign a separate shared CPU pool to named
background guests. Pinning and memory admission are checked again before a
worker starts. Host processes can still run on those CPUs. Use the profile's
existing jail and guest stop lists to reduce other contention.

Set optional performance inputs in a profile such as
`$vm_dir/.config/profiles/gaming.conf`. Save the plan, then fully stop and
start guests to activate their updated CPU, memory and resource settings.

```ini
perf_reserve_cores="2"
perf_reserve_memory="4G"
perf_background="buildbox"
perf_background_cores="1"
perf_background_cpu="100"
perf_background_readbps="40M"
perf_background_writebps="20M"
perf_backup_rate="40M"
```

Background caps use RCTL/RACCT, and CPU pools and memory-domain preferences
use `cpuset`. The CPU percent limit is in units of one logical CPU. The
generated `cpu_affinity`, `cpu_pool`, `cpu_numa_domain`, `perf_reserve_memory`
and `perf_background_*` guest settings can also be edited with `vm configure`.
Keep `wired_memory` enabled where the guest's hardware requires it. Manual
`bhyve_options` pinning must be migrated to `cpu_affinity` before saving a
managed tuning plan for that guest. [bhyve](https://man.freebsd.org/cgi/man.cgi?query=bhyve),
[cpuset](https://man.freebsd.org/cgi/man.cgi?query=cpuset), [rctl](https://man.freebsd.org/cgi/man.cgi?query=rctl).

Running service jails have resource-limit controls on the Jails page. Use
`vm perf jail-limits -J web` to inspect the current RCTL rules, and set a
specific cap using commands such as `vm perf jail-limit web cpu 100` or
`vm perf jail-limit web writebps 20M`. The value `off` removes the selected
cap. A profile's `post_hook` can reapply a live jail limit after starting
its services.

#### Measure performance before and after tuning

Run the same gameplay or application workload when collecting each report.
`benchmark` samples the live workload and saves means, median, p95 and p99
under a named label in `$vm_dir/.config/performance/<guest>`. Pool I/O
latency is the average reported by ZFS for each interval. Host GPU metrics
are available through `nvidia-smi` for GPUs visible to the host driver.

```sh
vm perf benchmark -s baseline -n 20 cachyos
vm perf benchmark -s latest -n 20 cachyos
vm perf compare -J cachyos baseline latest
vm perf network -J cachyos
vm perf network -J -b cachyos
vm perf network -J -b -r cachyos
```

The throughput tests require `iperf3` on the host and an `iperf3 -s` server
in the guest. The Performance page also imports MangoHud and PresentMon
CSV captures and compares frame-time percentiles and sample-based 1% lows.
For guest GPU, audio or streaming counters, import a CSV with `metric`,
`value` and `unit` columns. The guest's GPU driver and capture application
provide measurements for passthrough hardware. [MangoHud](https://github.com/flightlessmango/MangoHud),
[PresentMon](https://github.com/GameTechDev/PresentMon).

#### Streaming, audio and networking

Use **Connect → Streaming settings** or the Performance page to select a
Moonlight preset. Competitive, 4K, remote and desktop presets expose
resolution, refresh rate, bitrate, codec, decoder selection, packet size,
frame pacing and the performance overlay. Settings are stored per guest
in the desktop user's configuration. The manager checks CLI options
against the installed Moonlight client before using them. Hardware codec
support depends on the guest encoder and host decoder.

PipeWire diagnostics show the audio quantum, rate and error counters when
`pw-top` is installed. An optional 48 kHz latency request applies to the
Moonlight process. Remote settings also offer SSH connection reuse, and the
network test menu can inspect a Tailscale path when the client is installed.
[Moonlight command-line options](https://github.com/moonlight-stream/moonlight-qt/blob/master/app/cli/commandlineparser.cpp),
[PipeWire tools](https://docs.pipewire.org/page_man_pw-top_1.html).

Create an isolated VALE network and add a secondary virtio NIC to an
existing powered-off guest. For Windows, install and test the virtio drivers
using the extra NIC before replacing an existing e1000 adapter. A configured
`networkN_mtu` is advertised to virtio-net and checked against the TAP/bridge
path. Use 1500 bytes for the managed VALE and netgraph paths.

```sh
vm switch create -t vale fastnet
vm perf nic cachyos add virtio-net fastnet 1500
vm perf nics cachyos
```

#### Fast storage and cloud deployment

Tag configured datastores as `fast`, `bulk` or `auto`. The planner recognizes
unambiguous NVMe device names in a pool or directly mounted filesystem, and
automatic placement checks the template's disk capacity requirements. A
storage benchmark uses a private temporary 128 MiB scratch file and requires
the `fio` package. Storage presets apply compression and creation-time
record or volume block sizes suitable as starting points for latency or
throughput testing.

```sh
vm perf storage
vm perf tier nvme fast
vm perf disk -J nvme
vm create -F -P latency -t linux-gpu gamingbox
vm os deploy -F -L -P latency -c 4 -m 8G -k ~/.ssh/id_ed25519.pub debian devbox
vm perf bases
```

The `-L` deployment option builds a ZFS base snapshot from a SHA-256 or
SHA-512 verified image and reuses it for subsequent compatible file-backed
cloud guests. Each linked guest gets a fresh UUID, virtual MAC and NoCloud
seed. ZFS keeps origin dependencies while clones exist. Directory datastores
and incompatible templates use the full image import path. Benchmark the
presets against your storage workload before choosing one for new guests.
[OpenZFS workload tuning](https://openzfs.github.io/openzfs-docs/Performance%20and%20Tuning/Workload%20Tuning.html).

The Plasma state watcher uses filesystem notifications and periodic
reconciliation on FreeBSD. It runs separately from lengthy commands, and
updates changed table cells while preserving selection and scroll position.
Inactive or tray-only sessions use a longer reconciliation interval.
`vm watch -n 1` returns a single JSON object with guest and profile state.
Catalog version queries use bounded parallel lookups and a five-minute
cache. Use `vm os versions -R` for fresh lookups.

### Snapshot history, retention and NAS backups

The Snapshots page shows ZFS restore points, timestamps, space use, clone
dependencies and holds. It supports snapshot creation, restore, deletion,
linked cloning, automatic snapshots and replication. Rolling back requires a
stopped guest with any suspended execution state discarded. Linked clones
receive a new host-side UUID and virtual MACs. Review guest-side static
network settings and machine/application identities before starting a clone.

```sh
vm snapshot devbox@before-upgrade
vm snapshot list devbox
vm clone devbox@before-upgrade devtest
vm rollback devbox@before-upgrade
vm snapshot policy devbox 7
vm snapshot auto devbox
vm snapshot retain devbox 7
vm snapshot retain -f devbox 7
```

The automatic policy applies to `auto-` snapshots only and respects holds and
clone dependencies. `vm snapshot auto` requires a stopped guest and can be
run by a root cron job during a maintenance window. The preview form of
`retain` lists proposed deletions. Manual, profile and backup snapshots have
their own lifetimes.

Replicate a snapshot to a NAS or another ZFS host using existing SSH credentials.
The receiving account needs ZFS receive and snapshot-query permissions for
the destination. Use a dedicated child dataset and configure SSH batch-mode
authentication and host keys for the account running `vm`.

```sh
vm backup send devbox@before-upgrade backup@nas tank/vms/devbox
vm backup create -i before-upgrade devbox backup@nas tank/vms/devbox
```

The first command sends a recursive full stream. The second creates a new
snapshot of the stopped guest and sends an incremental stream from the
matching base. Replication checks the base and remote resulting snapshot
GUIDs and retains local snapshots for later increments. The backup receiver
keeps datasets unmounted, inherits the destination mountpoint, and marks the
replica read-only. Encrypted source datasets use raw ZFS send streams. In Plasma, select
an existing snapshot, choose **Back up**, and enter the remote host, dataset
and optional incremental base. [OpenZFS send/receive documentation](https://openzfs.github.io/openzfs-docs/Basic%20Concepts/Operations/Send%20and%20Receive.html)

Use `-c` for compressed ZFS send records and `-l` to set an optional send
bandwidth limit through the `mbuffer` package. Profiles can specify
`perf_backup_rate` as their default. Backup transfers hold the source and
incremental base snapshots recursively, serialize by source and destination,
and release the global lifecycle lock before network I/O.
Guests with clone origins outside their dataset tree use independent
filesystem and volume streams so a NAS receives a self-contained copy of
the chosen snapshot. Incremental sends continue from matching saved GUIDs.

```sh
vm backup send -c -l 40M -i before-upgrade devbox@next backup@nas tank/vms/devbox
```

### Jails and notifications

The Jails page combines running jails with configured native FreeBSD and
Bastille jails, displaying the backend, state, JID, addresses and path for
running jails. Start, stop, restart, inspect or open a shell in a selected
jail. Profiles use the same backend selection for `jail_start` and `jail_stop`.

```sh
vm jail list
vm jail start web
vm jail info web
vm jail console web
vm jail stop web
```

Plasma monitors guest state and reports startups, shutdowns, download
completion and command failures through the system tray's native notifications.
The command queue streams output and refreshes the related page after operations.
[FreeBSD jail management](https://docs.freebsd.org/en/books/handbook/jails/), [Bastille documentation](https://docs.bastillebsd.org/en/latest/chapters/subcommands/list.html)

## Autocomplete

If you are using the default csh/tcsh shell built into FreeBSD, running the following command should allow
autocomplete to work for all the currently supported functions. This is especially useful for viewing
and completing guest & ISO file names. Please note that there's three occurrences of '/path/to/vm' which
need to be changed to the directory containing your virtual machines.

To make the autocomplete features available permanently, add the following to your `$HOME/.cshrc` file. Then either
logout/login, or run `source ~/.cshrc` to cause the `.cshrc` file to be reloaded.

    complete vm \
     'p@1@(list create install start stop console configure reset poweroff destroy clone snapshot rollback add switch iso device profile os doctor inventory jail backup)@' \
     'n@os@(list versions latest show fetch install deploy menu)@' \
     'n@create@n@' \
     'n@list@n@' \
     'n@iso@n@' \
     'n@switch@(list create add remove destroy vlan nat)@' \
     'N@switch@`sysrc -inqf /path/to/vm/.config/switch switch_list`@' \
     'N@install@`ls -1 /path/to/vm/.iso`@' \
     'N@nat@(off on)@' \
     'p@2@`ls -1 /path/to/vm | grep -v "^\." | grep -v "^images"`@'
