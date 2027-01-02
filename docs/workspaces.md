# Workspace profiles, GPU passthrough and jails

[Documentation home](../README.md#documentation) · [Performance and streaming](performance.md) · [Recovery points and backups](storage.md)

Workspace profiles describe desired guest, PCI and service-jail state. They can represent a native desktop, a GPU-enabled development or gaming guest, a low-contention compute workspace or a service-only host. Profile commands preview and apply these transitions using the same lifecycle and device ownership checks as ordinary guest management.

## Prepare the hardware

For PCI passthrough on amd64, enable CPU virtualization and IOMMU support in the system firmware. Dedicate a GPU to guest workloads while the host uses another video device. Keep a separate controller for the host keyboard, mouse, network and storage. Test each intended GPU function and USB controller on actual hardware.

```sh
vm doctor
vm device list
vm device groups
```

The device inventory shows the host driver, bus/slot/function (BSF), ppt status, inferred group, current owner and device description. The group identifier comes from PCI bridge windows and enabled Access Control Services (ACS) redirects.

Choosing a host graphics driver in the workstation installer leaves PCI
assignment to the administrator. Check every function by address, including
the GPU's audio function, even if both GPUs have the same vendor. Confirm the
guest devices show `ppt` and that the host still has working video and input
before the first launch.

| Group prefix | Interpretation |
| --- | --- |
| `br:` | Devices behind a bridge without enabled peer-to-peer ACS redirects |
| `acs:` | Slot behind a bridge with the relevant redirects enabled |
| `slot:` | Root-bus or other slot without an identified downstream bridge |

These are conservative topology groups. Treat them as an inspection and validation aid when planning PCI isolation. Pass the GPU's associated audio and other required functions together and inspect all group members. A group containing host storage is rejected. Other devices in a shared group can affect the host if transferred.

Choose a dedicated boot-time reservation or a dynamic profile handoff for each device group.

- Reserve dedicated hardware at boot using FreeBSD's `pptdevs` configuration in `/boot/loader.conf`. Configure actual BSF numbers from the host inventory. The device remains attached to `ppt` after guest shutdown.
- List dynamically handed-off devices in a workspace profile. vm-bhyve binds them to `ppt`, records their original drivers and ordinarily restores those drivers after the guest exits.

Keep deliberate PCI reservations aligned with the guest configuration. The lifecycle and PCI locks enforce one owner for a device while the guest starts, runs, reboots and releases its hardware. Refer to [FreeBSD PCI passthrough guidance](https://wiki.freebsd.org/bhyve/pci_passthru) and the installed bhyve(8) manual for platform requirements.

## GPU passthrough wizard

Install a compatible guest first and shut it down completely. The wizard can use any suitable stopped guest and will update its passthrough entries. For a GPU-oriented guest, use hardware settings with wired memory, sufficient capacity and an appropriate guest driver.

```sh
vm device wizard
vm device wizard -J
```

The wizard lists candidate GPU and USB controller functions together with group membership, ownership and reasons a group may be blocked. It rejects unsuitable groups, including host console graphics, host bridges, network controllers and storage. It accepts multiple dedicated USB controllers for one GPU workspace.

The example uses a hypothetical GPU at `1/0/0`, a dedicated USB controller at `2/0/0`, and an existing powered-off guest named `gamebox`.

```sh
vm device wizard plan gaming-new gamebox 1/0/0 2/0/0
```

Review the generated profile, guest passthrough entries, other group members, existing owners and stop list. Replace the sample BSFs with actual devices from your own system. Generate the configuration after confirming the proposed hardware layout.

```sh
vm device wizard create gaming-new gamebox 1/0/0 2/0/0
vm profile plan gaming-new
```

Creation writes a new profile and updates the stopped guest's passthrough configuration, including required companion functions and any eligible current owners that must stop. Applying the resulting profile is a separate action, after review.

In Plasma, open **Devices → GPU wizard**, select the guest, GPU, optional USB controllers and new profile name, and review the proposed configuration before creating it.

![GPU wizard showing selection of a dedicated adapter, two USB controllers, PCI ownership and a blocked console GPU](images/plasma-gpu-wizard.png)

*Illustrative GPU wizard capture with synthetic PCI devices and owners.*

### Manual passthrough configuration

For an already prepared device group, add its actual functions to the guest in PCI function order.

```ini
wired_memory="yes"
passthru0="1/0/0"
passthru1="1/0/1"
passthru2="2/0/0"
passthru_strict="yes"
passthru_reset="no"
passthru_rebind="yes"
```

Use `vm device check gamebox` for direct-start preflight. If hardware is currently attached to host drivers and is intended for a profile handoff, use `vm profile plan <profile>` to validate the proposed transfer.

Optional `passthruN_options` contains bhyve passthrough options such as a guest-visible ROM path. To control an unusual PCI layout, `passthruN` supports a suffix specifying a guest PCI address, for example `1/0/0=6:0`. On amd64, a guest PCI bus can also be specified as `bus:slot:function`. Use valid unique addresses, accounting for other emulated devices. The builder validates the slot range and multi-bus layout. See [config.sample](../sample-templates/config.sample) for detailed settings.

For an experimental amd64 pin interrupt trial with matching Adamantium
`vmm.ko`, `libvmmapi` and `bhyve` builds, add `passthru0_options="intx=on"`.
If options already exist, append `,intx=on` to that function's list.
Use a PCIe function with a host interrupt pin and a guest with a
level-triggered I/O APIC. Check `dev.ppt.N.intx_interrupts` and
`dev.ppt.N.intx_rearms` with `sysctl` on the host during the workload.
Replace `N` with the assigned PPT unit. Guest MSI or MSI-X takes
precedence. Keep the option off outside the lab pending GPU testing.

### Reset and rebind policy

`passthru_reset="yes"` enables device reset before guest start and reboot only when the BSF has a matching affirmative entry in `$vm_dir/.config/pci-quirks.conf`. Keep reset disabled until you have established reliable behavior for the specific card across reboots and stop/start cycles.

```text
1/0/0 no GPU under validation
1/0/1 no associated audio function
2/0/0 yes verified USB controller reset
```

These are illustrative records. The first matching line determines eligibility. `passthru_rebind="yes"` is the default and restores the recorded original driver for dynamically transferred hardware. Explicitly reserved boot-time ppt devices remain available to guests.

Manual console GPU handoff requires an explicitly configured `allow_console="yes"` in the profile and `passthru_console="yes"` for the guest's launch checks. The wizard excludes it. Keep a working host display or alternate administrative connection and use a separate guest GPU.

## FreeBSD workstation integration

The [FreeBSD workstation fork](https://github.com/sh4un-dot-com/freebsd-src) includes the native vmprofile runner, local display viewer, guest-agent client, USB ownership helper and coordinated host sleep. Install matching versions of both projects. The desktop installer can bundle the adjacent vm-bhyve checkout or install a selected checkout via `BSDINSTALL_VM_BHYVE_SOURCE`.

```sh
vm desktop features -T
vm desktop configure fedora-dev 2d yes
vm desktop configure gamebox ivshmem yes 3840x2160 120 128M 256M 4G /dev/dri/renderD128 off
vm desktop settings -J gamebox
vm desktop agent gamebox info
vm desktop power sleep
```

The display options are `off` (retain existing graphics settings), `auto` (use the local firmware console where supported), `console`, `2d`, `virgl`, `venus` and `ivshmem`. The latter supports the workstation's Linux `vmframe` GPU capture producer. Virtual GPU rendering uses a host DRM render node. Venus supports bounded asynchronous context fences and direct DMA-BUF/SHM exports. On kernels reporting `hw.vmm.remote_user_mem=1`, it can also share memory owned by the isolated Vulkan renderer. `vm desktop features` reports `venus-remote-map` and the Plasma display dialog exposes this capability. Physical FreeBSD DRM and Linux guest compatibility testing remains outstanding. Install the QEMU guest agent inside the guest and enable its service. The local console socket is accessible to wheel members and the agent socket is root-only. Plasma launches the display-only `vmcenter --view` window for the local endpoint, with accelerated scanout or capture selected automatically.

The two managers share the host registry and exclusive file, PCI and USB reservations. Each reserves its guest before launch and retains ownership while a failed cleanup needs recovery. Use `vm desktop recover <guest>` after the guest has stopped if its device or display journal remains present. `vm desktop ensure <guest>` starts a stopped guest or succeeds if its managed worker is already active. The desktop power hook stops every managed guest with a functioning agent, restores host device ownership, and restarts the recorded guests on wake. Sleep and hibernate must be supported by the running FreeBSD kernel and firmware. `vm doctor` reports the dedicated hibernation partition and required capacity when the host implements `hw.hibernate.storage`. `vm desktop features` reports `hibernate-polled` when a claimed partition has a usable reserved-memory disk transport. Workstation Settings provides storage and synthetic image integrity diagnostics. Software suspend-to-disk poweroff remains under development.

For individual devices, add numbered settings to the stopped guest's configuration. These are distinct physical device selectors for the workstation's native xHCI and evdev implementations. Inspect `usbconfig list`, `usbconfig -d ugen1.5 dump_device_desc` and available `/dev/input/event*` nodes to identify the actual devices.

```ini
usb0_bus="1"
usb0_address="5"
usb0_vendor="0x1234"
usb0_product="0x5678"
# Optional USB serial identity
# usb0_serial="controller-serial"
input0_path="/dev/input/event4"
# Optional identifier reported by EVIOCGUNIQ
# input0_serial="controller-serial"
passthru0_wc_bars="auto"
passthru0_irq_cpu="2"
```

Set `usb0_address="auto"` with a nonempty `usb0_serial` to follow a device that moves to a different address on the same bus between launches. The FreeBSD workstation's `vmusb resolve` must find exactly one matching vendor, product and serial. Moving the device during a session still requires restarting the guest.

For an evdev device with a stable identifier, set `input0_serial` to guard against reuse of its event number. The `evdev-serial` feature must be present. bhyve checks the opened device before grabbing it and rejects an absent or different identifier. If the device has moved, update `input0_path`. A serial cannot distinguish interfaces that report the same identifier.

Use consecutive indices starting at zero. USB uses the physical bus/address, vendor/product and optional serial to verify the device generation before detaching host drivers. The launch records that generation for bhyve and restores the original interface configuration and driver ownership on exit or recovery. A USB device and its host evdev endpoint should be assigned through only one path. Whole-controller PCI passthrough continues to provide the full native guest USB driver path for demanding VR and audio devices. The opt-in PPT settings apply to an existing `passthru0` PCI function and are restored when the devices are released.

### Coordinating desktop and guest resources

When the host administrator enables `/etc/bhyve/workloads.json`, vm-bhyve checks the generated configuration under the same lock as the independent profile runner. Set guest memory, vCPU pins and I/O affinity to match the named guest budget. This requires the workstation's vmprofile helper, hostbroker and bhyve configuration validation. Missing budgets, conflicting physical cores, mismatched I/O pools and insufficient memory block launch. Run `sudo desktopctl workloads` to see reservations. The workstation desktop README includes the policy format and its limits.

## Configure workspace profiles

Open **Profiles → Edit** in Plasma to change a workspace's guest and jail
actions, ZFS snapshot choice and notification preference. The editor reads
the current inventory and keeps absent assignments visible. Choose **Leave
alone** to remove an assignment. Saving does not change any running service.
Use **Preview** and then **Apply** to review and activate the new policy.

The shipped Work profile requests quiet notifications from Plasma. Switching
to Desktop or Clean releases only the manager's own request. A separate
Focus timer remains in effect. A service started by Work remains running
unless another profile explicitly includes it in its stop list. To end a
work session, assign those services to **Stop** in Clean.

For automation, read the current `REVISION` from `vm profile list -J`.
`vm profile configure NAME REVISION START STOP JAIL_START JAIL_STOP SNAPSHOT QUIET`
accepts comma-separated lists, `-` for an empty list and `yes` or `no` for
the final two flags. A revision mismatch rejects the edit. Use
`vm profile apply NAME REVISION` to refuse a switch after a settings change.
The active marker lasts for this boot. Saved policies persist.

`vm init` seeds the example profiles and PCI quirks file. Use `vm profile init` to add missing examples later. Edit profiles under the mounted default datastore's `.config/profiles/` directory. Existing profiles are preserved when examples are installed or initialized.

```sh
vm profile list
vm profile show gaming
vm profile check gaming
```

The following bundled profiles provide starting configurations.

| Profile | Intended use |
| --- | --- |
| `desktop` | Native host graphics and USB, stop GPU guests |
| `work` | Native desktop plus configured service jails |
| `dev` | A development guest owns the GPU and dedicated input controller |
| `gaming` | A gaming or VR guest owns the GPU and dedicated input controller |
| `clean` | Stop configured GPU guests and create restore points before returning devices |

The example guest names (`cachyos`, `fedora`, `windows`) and BSFs must be adapted to the users and hardware of your host. Every guest in a `start` list and every referenced jail must exist. Guests in `stop` that are not configured on the host are skipped, so the seeded desktop and clean profiles can be applied before GPU guests exist; they stop those guests once present. A guest cannot be in both the start and stop lists. The handoff set must cover all required PCI group members, with each device assigned to a guest in the start list.

The following example configures ZFS-backed guests named `gamebox` and `devbox` to share a dedicated GPU through workspace transitions.

```ini
description="Gaming workspace"
start="gamebox"
stop="devbox"
handoff="1/0/0 1/0/1 2/0/0"
jail_start=""
jail_stop="buildcache"
snapshot="yes"
bootenv="no"
allow_console="no"
start_timeout="30"
stop_timeout="45"
force_poweroff="no"
```

The example assumes a configured jail named `buildcache`. Use your actual profile names and resources. To return hardware to the host, a corresponding desktop profile could contain `start=""`, `stop="gamebox devbox"` and `handoff=""`, with any applicable service jails in `jail_start`.

### Profile settings reference

| Setting | Default | Meaning |
| --- | --- | --- |
| `description` | empty | Human-readable profile description |
| `start` / `stop` | empty | Space-separated guest names to start or stop; missing stop guests are skipped |
| `handoff` | empty | BSFs to bind to ppt for target guests |
| `jail_start` / `jail_stop` | empty | Space-separated configured jail names |
| `snapshot` | yes | Recursive guest snapshots before switching. All configured listed guests must be on ZFS; absent stop guests are skipped. |
| `bootenv` | no | Create a host ZFS boot environment using bectl |
| `allow_console` | no | Explicit manual console GPU handoff permission |
| `start_timeout` | 30 | Seconds to verify live guest startup (1–600) |
| `stop_timeout` | 45 | Seconds to wait for guest shutdown (1–600) |
| `force_poweroff` | no | Permit forced guest poweroff after a shutdown timeout |
| `pre_hook` | empty | Host shell command before starting target guests |
| `display_hook` | empty | Host shell command after guest transitions |
| `post_hook` | empty | Host shell command after the transition |
| `perf_*` | See guide | Optional performance planning inputs and backup rate |

Set `snapshot="no"` for profiles including directory-backed guests. If snapshots are enabled, the manager validates all existing referenced datastore types and creates snapshots for configured guests before shutdown; absent stop guests are not snapshotted. Snapshots of active guests are crash-consistent and can contain in-flight application data. For application-consistent recovery points, quiesce applications and create stopped-guest snapshots separately.

Hooks run as the administrative account executing the profile. Use trusted scripts or commands with explicit arguments and paths. A failed pre-hook aborts the transition and triggers recovery. Display and post-hook failures are reported in the operation output. Use `display_hook` for a monitor-input command such as `ddcutil` where configured. For hardware-aware performance inputs, see [CPU and memory tuning](performance.md#cpu-and-memory-tuning).

## Preview and apply

```sh
vm profile plan gaming-new
vm profile plan -J gaming-new
vm profile check gaming-new
vm profile apply gaming-new
vm profile status -J
```

The Profiles page uses the same dry-run report and displays it before applying. The plan includes the current state, guest and jail transitions, device transfers, snapshots, hooks, CPU and memory estimates and validation results. It uses read-only probes and can be run before normal VMM initialization when the configured datastore is accessible.

![Profile confirmation displaying guest shutdown, snapshot, resource estimates, PCI restoration, jail startup and validation](images/plasma-profile-plan.png)

*Illustrative profile preview showing the proposed return from a gaming workspace to the host desktop.*

Review the `STATE` values in the report. A `Blocked` validation row contains details requiring attention, and a `Warn` capacity row identifies estimated overcommit. The estimate includes running guests outside the profile that will remain active. Preview checks are repeated immediately before applying.

After taking the host lifecycle lock, an apply proceeds through these stages.

1. Validate the complete profile, guest hardware, PCI ownership and resource constraints.
2. Create requested recursive guest snapshots and optional boot environment.
3. Stop listed guests and jails, waiting for actual shutdown.
4. Restore unused handoff devices, then reserve and bind the intended device groups to ppt.
5. Start listed service jails, run the pre-hook and start target guests.
6. Verify live bhyve processes and the requested stop state, run display/post hooks, and record the active profile.

The progress output shows these stages. Guest startup verification checks the VMM and bhyve process. Guest service readiness, driver installation and application health can take longer. A profile already in the requested live state is idempotent.

### Recovering a workspace

When a transition fails, vm-bhyve attempts to stop newly started resources, restore changed driver bindings, restart guests and jails stopped by that attempt, and reestablish the former profile if its live state matches. Driver changes and reservations remain protected during recovery. Snapshots are retained as recovery points.

Inspect the state and operation log before retrying.

```sh
vm profile status
vm list -v -a
vm device list
vm jail list
vm doctor
vm profile plan desktop
```

The status is `Active`, `Degraded` or `Inactive` in structured output. A degraded profile reflects drift from the last applied state. When recovery reports incomplete, look for the affected guest logs (<guest>/vm-bhyve.log and optionally bhyve.log), ownership records, and any saved handoff journal under `/var/run/vm-bhyve/`. Let pending shutdowns complete before trying another transition. Restore a safe profile only after its plan passes.

Preserve a live guest's device reservation and protect running host services during recovery. If a PCI reset or driver reattach fails at the hardware level, arrange a controlled host reboot after shutting down workloads. For application or disk rollback, use the [ZFS recovery procedure](storage.md#restore-a-guest-snapshot).

## Gaming, VR and GPU compute

A typical desktop uses the host GPU for KDE and reserves a different GPU's physical outputs for the guest's monitor or headset. Attach gaming input devices to the dedicated USB controller. This can support devices such as gamepads, joysticks, VR headsets and specialized USB hardware using their native guest drivers. Keep essential host input and storage devices on host-owned controllers.

Choose either the physical graphics outputs or a guest desktop streamed via Sunshine to Moonlight. The bhyve graphical framebuffer is intended for installation and administration. Whole PCI controller passthrough provides the direct guest USB path. The manager's display hook can switch monitor inputs using an external tool. See [Sunshine and Moonlight](performance.md#sunshine-and-moonlight).

### Vulkan, Proton and hardware compatibility

Guest drivers, Vulkan and Proton come from the guest OS and Steam. Update CachyOS or Arch with the guest's package manager, Bazzite with its supported update mechanism, and Proton through Steam. FreeBSD's native Vulkan stack follows its installed GPU driver and Vulkan packages.

The GPU templates document observed NVIDIA compatibility issues, including No Snoop/BAR0 config behavior, hypervisor CPUID handling, Blackwell GSP state across reboots and FLR timing. The manager validates device ownership and orchestrates transfers using the installed bhyve and host drivers. Actual rendering, reset and VR compatibility depends on the GPU, firmware, guest driver and FreeBSD kernel version. Validate your target card through boot, graceful guest reboot, shutdown and a second start.

For some headless NVIDIA compute workloads, the [linux-gpu template notes](../sample-templates/linux-gpu.conf) describe a guest-side display-module blacklist. This is a hardware-specific workaround for a compute-only Linux guest. Use normal display drivers in guests that drive a monitor. Keep reset policy conservative and prefer graceful shutdown. Forced poweroff with a guest GPU driver loaded can leave device firmware in a state that requires host intervention.

## Service jails

The Jails page combines configured and running native FreeBSD jails and Bastille jails. The native discovery path reads jail configurations in `/etc/jail.conf`, `/etc/jail.conf.d/`, legacy rc.conf names and active jail state. Bastille discovery reads its configured jail directory when installed.

Create and configure services using FreeBSD's jail tooling or Bastille before managing them in vm-bhyve. See the [FreeBSD Handbook jails chapter](https://docs.freebsd.org/en/books/handbook/jails/) and [Bastille documentation](https://docs.bastillebsd.org/).

```sh
vm jail list
vm jail list -J
vm jail start web
vm jail info web
vm jail console web
vm jail restart web
vm jail stop web
```

The examples assume a configured jail named `web`. The CLI selects the jail's backend. Native operations use the jail service, Bastille operations use its commands, and a shell in a running jail uses jexec. Running-jail rows include JID, IPv4, IPv6 and filesystem path where available.

Add or remove existing jails through a profile's `jail_start` and `jail_stop` lists. To reduce resource contention during gameplay or compute work, set live jail RCTL caps if RACCT/RCTL is enabled on the host.

```sh
vm perf jail-limits -J web
vm perf jail-limit web cpu 100
vm perf jail-limit web writebps 20M
vm perf jail-limit web cpu off
```

These commands require a running jail. The CPU limit is measured as a percentage of one logical CPU. Disk limits use bytes per second or operations per second. Use `off` for the selected cap, and arrange persistence through your jail configuration or a trusted profile post-hook.

Plasma reports state changes through the tray and refreshes the Jails page after lifecycle operations. See [performance resource limits](performance.md#cpu-and-memory-tuning) and [automation](automation.md).
