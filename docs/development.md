# Development, validation and documentation maintenance

[Documentation home](../README.md#documentation) · [Changelog](../CHANGELOG.md) · [Manual source](../vm.8)

The development baseline combines the original vm-bhyve shell libraries with host diagnostics, catalog provisioning, profiles, ZFS backup, performance management and an optional PySide6 desktop application. Keep changes available through the normal CLI entry point, with the GUI consuming the same validated backend behavior.

## Repository overview

| Path | Responsibility |
| --- | --- |
| [vm](../vm) | Installed CLI launcher and trusted library loading |
| [lib/vm-cmd](../lib/vm-cmd), [lib/vm-base](../lib/vm-base), [lib/vm-help](../lib/vm-help) | Dispatch, initialization, command help |
| [lib/vm-core](../lib/vm-core), [lib/vm-run](../lib/vm-run), [lib/vm-guest](../lib/vm-guest) | Guest configuration, creation, worker lifecycle and bhyve device construction |
| [lib/vm-device](../lib/vm-device), [lib/vm-profile](../lib/vm-profile), [lib/vm-wizard](../lib/vm-wizard) | PCI group inference, reservation and handoff, profile planning and recovery, configuration wizard |
| [lib/vm-doctor](../lib/vm-doctor), [lib/vm-util](../lib/vm-util) | Preflight diagnostics, host limits, common helpers, table encoders |
| [lib/vm-os](../lib/vm-os), [os/](../os/), [sample-templates/](../sample-templates/) | Image catalog, resolvers, provisioning, virtual hardware and example profiles |
| [lib/vm-switch](../lib/vm-switch), [lib/vm-slirp](../lib/vm-slirp), [lib/vm-network-info](../lib/vm-network-info) | Switch backends, SLIRP validation and construction, connection metadata, inventory |
| [lib/vm-datastore](../lib/vm-datastore), [lib/vm-zfs](../lib/vm-zfs), [lib/vm-backup](../lib/vm-backup), [lib/vm-migration](../lib/vm-migration) | Datastore discovery, snapshots, clones, replication and migration |
| [lib/vm-perf](../lib/vm-perf), [lib/vm-metrics](../lib/vm-metrics), [lib/vm-rctl](../lib/vm-rctl), [lib/vm-jail](../lib/vm-jail) | Topology, admission, measurements, resource limits and jail lifecycle |
| [src/](../src/) | Native file descriptor lock and event-wait helpers, executable inventory wrapper |
| [ui/](../ui/) | Qt window and tray, parsing and client integration, Polkit helper and desktop packaging |
| [rc.d/](../rc.d/) | Boot and shutdown integration |
| [tests/](../tests/) | Shell fixtures, native host integration and Qt tests |

The CLI loads the installed libraries and dispatches to the corresponding shell function. Host diagnostics and limits can run before ordinary guest initialization. Normal guest lifecycle and profile operations share a host-local lifecycle lock and separate PCI ownership protection. The worker maintains its reservation and cleans up devices and state when it exits.

The Plasma desktop process uses the CLI through a restricted helper, consumes structured tables and batched state events, and invokes remote client applications with the user's session privileges. Shared interfaces are documented in [automation](automation.md).

## Test matrix

| Check | Command | What it exercises |
| --- | --- | --- |
| Shell syntax and fixtures | `make test-shell` | PCI topology and ownership, profile validation and recovery, lifecycle, TPM, MAC and version gates, catalog checksums and architecture, SLIRP, capacity and PCI addresses, snapshot/backup logic, performance and JSON |
| Offscreen Qt | `make test-ui` | Parsers, actions, remote connections, command validation, catalog dialogs, polling, queuing, state and result handling |
| Documentation | `make test-docs` | Local Markdown links/anchors, shell and JSON example syntax, and catalog and template resource tables |
| Combined portable checks | `make test` | Shell, Qt and documentation checks |
| FreeBSD native | `make test-freebsd` | Actual disposable ZFS datasets/volumes, snapshots, clones, rollback and full/incremental sends, cloud import, SLIRP configuration when available, native jail operations and creation cleanup |
| Manual | `mandoc -Tlint vm.8` | Installed mdoc reference syntax and cross-references |
| Staged installation | `make install-core DESTDIR=... PREFIX=...`, then `make install-ui ...` | Core/UI separation, helper and template installation, rewritten runtime prefix and manual alias |

Linux and FreeBSD can run the portable fixture suite. The shell tests source library files directly and provide controlled fixture data in an isolated environment. PySide6 is required for the Qt checks. Run the following commands in an isolated local environment with PySide6 available to the selected Python interpreter.

```sh
make test-shell
make test-ui PYTHON_TEST=python3
make test-docs
```

The native integration suite requires root on a FreeBSD test host and the appropriate tools (`bash`, `tmux`, `doas`, `qemu-tools` and `libslirp` where supported). It creates a disposable file-backed pool and persistent test jail and tears them down on exit. The backup exercise uses local SSH stand-ins around genuine ZFS send/receive, and the cloud import uses a controlled verified fixture image. Run it on an isolated FreeBSD system.

The [GitHub Actions workflow](../.github/workflows/ci.yml) runs portable shell, Qt and documentation checks and native test jobs for FreeBSD 14 and 15 amd64 and FreeBSD 15 arm64. The FreeBSD jobs also lint the man page and check staged core/UI installations. The amd64 jobs perform full mdoc style and cross-reference linting. The arm64 job checks warnings and errors because its installed base manual omits the amd64-specific vmm(4) and bhyveload(8) references. Use workflow results for the actual build status of a revision.

### Hardware validation

For virtual hardware changes or a release intended for GPU and streaming use, record the target host architecture, FreeBSD and bhyve versions, firmware, GPU/device models and guest OS versions. Validate applicable features on hardware that provides working VMM virtualization.

| Area | Live validation |
| --- | --- |
| Guest boot | Fresh install, cloud first boot, shutdown, second start, runtime state and console |
| Networking | DHCP, static/dual-stack connectivity, SLIRP outbound and forwards, competing ports, bridge/MTU behavior |
| GPU | Full device group, ownership conflicts, guest driver initialization, guest reboot, shutdown and host driver restoration |
| Windows | UEFI variables and TPM state across boot/reboot, correct guest drivers and recovery-key behavior |
| Profiles | Dry-run versus actual transitions, timeout and failed-start recovery, jail state and device restoration |
| Storage | Stopped-guest recovery, linked clone dependencies, NAS receive verification and a recovery drill |
| Streaming | Sunshine encoder, Moonlight decoder, pairing, frame pacing, audio stability and measured latency |
| Desktop | Real KDE login/tray, Polkit agent, native notifications and installed remote clients |

The portable and native storage tests provide regression coverage for these workflows' host management logic. A successful shell or Qt test, or a native integration run in an emulated test VM, leaves physical device, live guest and media-streaming compatibility to separate hardware validation. Record measured results with their hardware and workload context.

## Documentation standards

Maintain the following set of references together whenever changing user-facing behavior.

| Reference | Keep current |
| --- | --- |
| [README](../README.md) | Project scope, capabilities, install and first-guest paths, links and support boundaries |
| [Getting started](getting-started.md) and topic guides | Complete operating procedures, prerequisites, recovery, platform-specific details and practical examples |
| [vm.8](../vm.8) | Installed command syntax, flags, configuration settings and platform limitations |
| [CLI help](../lib/vm-help) | Accepted command arguments, defaults and error-relevant conditions |
| [config.sample](../sample-templates/config.sample), templates and catalog files | Actual supported keys, resource defaults, examples, naming and compatibility |
| [Automation interface](automation.md) | Case-sensitive output fields, units, types, event and inventory semantics |
| [Changelog](../CHANGELOG.md) | User-facing features, fixes, changed defaults, upgrade considerations and relevant verification |

Use the implementation and actual command output as the source for defaults, option syntax and behavior. Document prerequisites and capabilities by platform. Include resource sizes and units, current example paths, relevant state requirements, and specific instructions for recovery from a failed operation. For operations that can discard data or change device ownership, describe the affected resource before giving the command.

Use real command/GUI captures with their context. Sample addresses, guest names, PIDs, metrics and screenshots should be identifiable as fixtures when illustrative. Avoid freezing upstream release or package versions in general instructions when a live discovery command or package query is more appropriate. Link directly to the official product or platform documentation for external requirements and integrations.

When extending structured output, preserve existing field names and string semantics where possible. Add fields in a compatible manner. Update the automation reference and tests when the observable contract changes.

### Review and verify a change

Review user-facing feature changes using the following steps.

1. Compare the public option syntax, defaults, resource limits and configuration keys against the implementation.
2. Review the applicable guide and the installed manual. Confirm that examples work with the described starting state and that link targets resolve.
3. Run `make test-docs`, `mandoc -Tlint vm.8` and the applicable shell or Qt tests. The default `make test` also checks documentation links and resource tables.
4. Exercise the affected workflow using the portable fixtures or a suitable FreeBSD host, including failure or recovery paths where relevant.
5. Refresh walkthrough screenshots after meaningful UI changes. Run `python3 docs/capture-screenshots.py` with PySide6 installed to regenerate the illustrative screenshots from actual Qt widgets using isolated synthetic host/guest data.
6. Update the changelog with the user-facing effect, upgrade requirements and validation scope.

Keep the manual authoritative for installed command syntax and the topic guides authoritative for practical workflows. Keep the README focused on discovery and navigation. Documentation updates should accompany the feature changes they describe.

## Release preparation

Use a versioned source release with a tag matching `VERSION` in [vm-base](../lib/vm-base). For a beta, use a prerelease version such as `1.8.0-beta.1` and tag it as `v1.8.0-beta.1`.

1. Update the changelog, version output, README release links and any release-specific installation examples.
2. Run the applicable fixture, documentation, native FreeBSD and staging checks. Review the actual CI results and record any hardware validation still outstanding.
3. Tag the reviewed source revision and create a source archive directly from the tag. Include its SHA-256 checksum alongside the archive. Keep release artifacts outside the working tree.
4. Publish the GitHub release with the corresponding tag, installation and upgrade instructions, compatibility scope, feature highlights and links to the guides. Mark development previews as prereleases.
5. Verify the public release, uploaded checksums and issue-reporting path.

Use [GitHub Issues](https://github.com/sh4un-dot-com/vm-bhyve/issues) for beta feedback. Hardware reports and repeatable performance comparisons help establish the supported configurations for later releases.
