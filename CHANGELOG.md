# Changelog

This file records user-facing changes, platform requirements, configuration migrations and validation for releases of the fork.

## Unreleased

- Integrate the companion FreeBSD workstation's live feature schema, modern VirtIO block and console, direct TAP reception, I/O affinity, native memory admission and bounded ZFS ARC warming. Linux templates automatically select supported capabilities.
- Add native local console, VirtIO GPU 2D, VirGL, experimental Venus and IVSHMEM capture settings in Plasma, with the companion viewer and root-only guest-agent sockets.
- Share guest, device, disk and CPU reservations with vmprofile. Coordinate NVIDIA link recovery, optional PPT BAR caching and IRQ placement, individual USB plug-generation ownership and exclusive evdev input.
- Support opt-in VirtIO balloon sizes, Linux free-page reporting, live balloon target adjustment and cumulative reclamation counters on unwired non-DMA guests.
- Integrate the guest agent, coordinated host sleep and hibernate, on-demand LinuxBox guest starts and explicit stopped-guest recovery.
- Add a native Plasma panel widget, session D-Bus workspace controls, guest-launch shortcuts and automatic PowerDevil suspend inhibition. Detect the companion host's reserved hibernation writer and report its partition identity.

## 1.8.0-beta.1 — 2026-12-20

First public beta of the fork, following the upstream 1.7 release series and the 1.8 development line. The release includes the complete core and optional Plasma source distribution. See the [GitHub release](https://github.com/sh4un-dot-com/vm-bhyve/releases/tag/v1.8.0-beta.1) for downloads, SHA-256 verification and beta feedback.

### Provisioning and host readiness

- Added `vm doctor` for host and guest preflight diagnostics, including firmware, virtualization, IOMMU, TPM, disk paths, switch state and optional tools.
- Added `vm limits` to report architecture, host resources, the observed VMM vCPU ceiling and SLIRP availability.
- Added an operating-system catalog with release discovery, architecture-specific media selection, checksum verification, atomic image download and a local override mechanism.
- Added SSH-key deployment from compatible Debian, Ubuntu and FreeBSD cloud disks, custom NoCloud network settings, stopped provisioning and verified ZFS cloud-image bases.
- Added resource, datastore, networking and storage-preset overrides for catalog provisioning, and larger workstation, GPU, Windows 11, FreeBSD and arm64 templates.
- Added automatic single-socket topology for relevant templates and host-specific CPU limit validation. Improved PCI slot and multi-bus layout validation.
- Added software TPM lifecycle management and persistent UEFI variables for Windows 11. Windows installation media remains a manually supplied, verified ISO.
- Updated arm64 provisioning with U-Boot and architecture-compatible cloud disks, and mapped MidnightBSD host version values to the corresponding FreeBSD feature gates.

### Lifecycle and workspace management

- Added PCI topology grouping, exclusive device reservations, host driver handoff/restore, reset policy and workspace profiles.
- Added a GPU and multi-controller USB wizard, read-only profile previews, resource estimates and complete transition preflight.
- Serialized lifecycle operations, validated live guest startup and added recovery of previous guest, jail and driver state when a profile transition fails.
- Improved guest startup, bootloader poweroff, reboot and shutdown handling, stale-state reporting, atomic create rollback and cloud seed creation.
- Added native FreeBSD and Bastille jail discovery, lifecycle commands, console access, profile integration and live jail RCTL resource limits.

### Networking, automation and desktop

- Added native SLIRP user-mode NAT with DHCP, DNS and validated TCP/UDP port forwarding on FreeBSD hosts with the NAT-capable bhyve helper and libslirp (normally FreeBSD 15.1+).
- Added guest IP discovery by MAC from ARP/NDP and dnsmasq leases, explicit connection metadata and local SSH/RDP/VNC forwarding endpoints. Improved dual-stack switch reporting and network error propagation.
- Added structured JSON and escaped TSV output for guest, host, catalog, profile, PCI, snapshot, jail and performance reports.
- Added an executable Ansible inventory and JSON export, guest tags and a batched NDJSON watcher with kqueue notifications and periodic reconciliation.
- Added an optional native Qt/KDE manager with menu and tray integration, restricted Polkit authorization, queued operation output, periodic state refresh and native notifications.
- Added graphical installer launch through KRDC or TigerVNC, and direct SSH, RDP, guest VNC and Moonlight connections. Catalog provisioning exposes editable sizes, presets, datastore choice and SLIRP.
- Bound bhyve graphical consoles to 127.0.0.1 by default. Remote listeners can be explicitly configured.

### Storage and performance

- Added hardware-aware CPU affinity, SMT sibling allocation, NUMA preferences, host memory reserves and shared background CPU pools, with launch admission checks and RCTL controls.
- Added live performance sampling, labeled benchmark comparisons, passive host/ZFS/GPU metrics, bounded network tests, fio datastore benchmarks, tier-aware placement, virtio NIC/MTU configuration and ZFS storage presets.
- Added Moonlight per-guest streaming presets, optional process-local PipeWire latency requests, audio diagnostics, SSH connection reuse, Tailscale path inspection and CSV import for guest telemetry and frame-time comparisons.
- Added a ZFS snapshot manager with linked clones, recursive restore-point details, automatic retention policies and dependency-aware deletion. Clones use new guest identities, clear explicit connection metadata and SLIRP forwards, and regenerate cloud-init metadata.
- Added full and incremental ZFS replication over SSH with snapshot holds, send/receive status and GUID verification, raw encrypted send support, bandwidth limits and independent streams for guests with external clone origins.

### Packaging, tests and documentation

- Split core/UI installation targets, corrected staged installation and runtime prefix paths, packaged native locking/event helpers and removed tracked Python bytecode.
- Expanded automated CI with Linux shell and offscreen Qt fixtures, FreeBSD 14/15 amd64 and FreeBSD 15 arm64 native test jobs, and staged installation/man-page checks. Added manual workflow dispatch and the headless Qt runtime libraries required by the Linux runner.
- Documented host setup and upgrades, provisioned catalog and template defaults, GPU handoff and recovery, SLIRP, performance measurements, automation output, backup and restore procedures. Aligned the installed manual and example configuration with the current implementation.
- Added a documentation maintenance and verification workflow. See [development and validation](docs/development.md).

### Upgrade considerations

- Install the current source build to obtain this fork's capabilities. `make install-core` provides the CLI and helpers. Install the matching desktop component with `make install-ui` if used.
- Re-run `vm init` after upgrading. Built-in fallback templates and the bundled catalog are available automatically. Existing local templates, catalog overrides and profiles retain their authority.
- Review old templates and explicit CPU topology when increasing vCPUs. Wired memory and managed CPU allocations must fit actual host capacity.
- Review existing VNC clients if they relied on an implicit all-interface listener. Set an explicit `graphics_listen` only for the desired remote access path.
- Check FreeBSD bridge membership and host IP configuration when upgrading the host to FreeBSD 15. SLIRP deployment requires the newer helper and library.
- Review passthrough device group membership, stored reset policy and named profile guest/jail lists before applying on new hardware.
- Update incremental backup automation to preserve matching snapshot bases and review clone identity/network settings before starting linked guests.
- GPU rendering and reset, VR, live guest boot, real streaming and measured latency still depend on the actual supported hardware and installed bhyve. See the [validation matrix](docs/development.md#test-matrix).

### Attribution

The fork builds on [freebsd/vm-bhyve](https://github.com/freebsd/vm-bhyve) and work incorporated from the vm-bhyve development ecosystem. The SLIRP implementation follows the approach in [amutu/vm-bhyve](https://github.com/amutu/vm-bhyve/commit/d14d02fd0cd39bb5d3ea02b3de132c89337c2184). See the repository history and [BSD license](LICENSE) for author and copyright information.
