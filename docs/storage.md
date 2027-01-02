# Storage, snapshots and disaster recovery

[Documentation home](../README.md#documentation) · [Guests](guests.md) · [Performance](performance.md)

vm-bhyve supports directory-backed and ZFS-backed guest storage, separate installation media stores, ZFS snapshots and clones, storage-aware provisioning, and SSH replication. A ZFS-backed guest has its own child dataset and can also use volumes directly below that dataset.

## Datastores

The default datastore is selected by `vm_dir` in rc.conf. Set `vm_dir="zfs:pool/dataset"` for a ZFS-backed default store. Use an absolute directory path for directory-backed guests. To register additional stores, create and mount their directories or datasets first.

```sh
vm datastore list
vm datastore list -J
zfs create datapool/vm-fast
vm datastore add fast zfs:datapool/vm-fast
mkdir -p /bulk/vm
vm datastore add bulk /bulk/vm
```

Use your actual pool and paths. Guest names must be unique across registered stores. The CLI resolves the mounted path of a ZFS datastore, even when it differs from the dataset name.

Add media-only stores for an existing directory containing ISOs or disk images.

```sh
vm datastore iso installers /media/installers
vm datastore img cloud-disks /media/cloud-disks
vm iso
vm img
```

The media stores make files available to guest provisioning commands and can be selected for explicit downloads. Catalog downloads use the default media locations. Use `vm create -d fast -t linux-workstation workstation` to allocate a guest on a registered guest store. Specify `-d` with the applicable catalog install/deploy command to use that store.

`vm datastore remove <name>` removes a registration. Confirm guest and media placement before removing a store so the associated resources remain discoverable as required.

### Disk types

| Device backing | Behavior |
| --- | --- |
| `file` | Sparse image file in the guest directory, suitable for both datastore types |
| `zvol` | ZFS volume with allocated reservation |
| `sparse-zvol` | Thin-provisioned ZFS volume |
| `custom` | Explicit absolute path to a disk image or block device |
| `iscsi` | Existing iSCSI target/LUN mapping |

The virtual device model is a separate setting, such as virtio-blk, AHCI or NVMe. Select a model with a supported guest driver. See [adding disks](guests.md#adding-custom-disks) and [config.sample](../sample-templates/config.sample). External/custom devices require a separate backup plan and correct exclusive access.

## Automatic storage placement

```sh
vm perf storage
vm perf tier fast fast
vm perf tier bulk bulk
vm perf storage -J
```

The tier can be `fast`, `bulk` or `auto`. In auto mode, the planner recognizes unambiguous NVMe pool members and directly mounted NVMe device names. Layered or unrecognized storage remains classified as auto. The available-byte calculation comes from the underlying ZFS or filesystem.

Use `-F` when creating or deploying a guest to select an eligible store with enough space for its provisioned disks. The planner ranks fast stores first, then auto and bulk, and uses free space within a tier. Explicit placement with `-d` is available when a particular store is required.

```sh
vm create -F -P latency -t linux-workstation workstation
vm os deploy -F -P throughput -k /home/alex/.ssh/id_ed25519.pub debian buildbox
```

The estimate uses template disk sizes, the first-disk size override and applicable managed disks. Thin-provisioned guests and snapshots still need ongoing capacity monitoring.

### ZFS storage presets

`-P latency` and `-P throughput` set properties on newly created guest datasets and volumes. The defaults of the selected template apply when a preset is omitted.

| Property | latency | throughput |
| --- | --- | --- |
| Dataset compression | lz4 | lz4 |
| Dataset recordsize | 16K | 128K |
| Zvol volblocksize | 16K | 64K |

The presets retain unrelated template options, such as sync and encryption settings. They are starting points for workload testing. Actual I/O latency and throughput depend on workload, pool layout, cache, free space and disk hardware. Select the preset during provisioning, especially for zvol block sizes.

```sh
vm perf disk -J fast
```

This command requires the Flexible I/O Tester (`fio`) and at least 256 MiB of datastore free space. It performs a bounded test using a private 128 MiB scratch file, requests direct I/O, writes sequentially and samples random reads before removing the scratch directory. Run benchmarks when their temporary I/O load is acceptable. See [storage measurements](performance.md#storage-measurements) and [OpenZFS workload tuning](https://openzfs.github.io/openzfs-docs/Performance%20and%20Tuning/Workload%20Tuning.html).

## ZFS snapshots

A snapshot includes the guest's dataset and descendant volumes. For a clean guest recovery point, shut down the guest and wait for `Stopped` in `vm list`. If a guest is suspended, resume it and shut it down cleanly first. The default snapshot command refuses guests with saved execution state.

```sh
vm stop devbox
vm list
```

Create and inspect the recovery point after the guest has stopped.

```sh
vm snapshot devbox@before-upgrade
vm snapshot verify devbox@before-upgrade
vm snapshot list devbox
vm snapshot list -J
```

Use `vm snapshot create devbox@before-upgrade` as the explicit creation form. An omitted snapshot name uses a timestamp. `vm snapshot -f` permits an active guest snapshot, which is a crash-consistent disk/configuration checkpoint. Quiesce databases, filesystems and application writers when consistency matters.

The Snapshots page displays snapshot names, creation time, used and referenced space, dependent clones, holds and retention policy. The CLI's structured output uses Unix creation seconds and byte counts. Space and hold totals include matching descendant snapshots.

![Snapshot manager showing recursive restore points, clone dependencies, retention policies and backup actions](images/plasma-snapshots.png)

*Illustrative ZFS snapshot history with synthetic guest and storage data.*

### Capture a running guest with memory

The experimental `-l` mode captures RAM, kernel and emulated device state alongside the guest disks. Use `-lp` first to check the guest, datastore and host capabilities without suspending the guest or creating a checkpoint.

```sh
vm snapshot create -lp devbox@before-test
vm snapshot create -l devbox@before-test
vm snapshot verify devbox@before-test
```

This requires a running vm-bhyve-managed amd64 UEFI guest with regular disk files on one mounted, writable, unencrypted ZFS filesystem. The host needs a snapshot-enabled kernel and bhyve with the pre-copy and suspend-delta extensions, plus `vm set suspend=yes`. The manager checks the actual running devices with `bhyvectl --check-snapshot`. PCI passthrough, USB forwarding, 9P, ZVOLs, external disks and custom bhyve options are excluded. Choose an explicit label outside the `auto-` retention prefix.

The guest runs during RAM pre-copy. It then pauses while bhyve captures the remaining memory and device state, the worker exits, ZFS captures the filesystem and the original guest resumes. Plan for an interruption and ensure the pool can accommodate guest memory plus changed disk blocks. **The retained snapshot contains sensitive RAM.** Restrict access to the dataset and any replicas.

`verify` checks the captured disk references, dataset identity, attempt record and sizes of the RAM, kernel and metadata files. It does not check every byte or boot the image. The source worker can claim its local resume once. The retained memory cannot be replayed. Use `restore -d` to recover just the disks or a stopped snapshot for a linked clone.

If pre-copy fails, use `vm migrate recover status devbox` to inspect the shared checkpoint guard. Only cancel a seed when the command confirms the original guest is still running and offers the exact cancellation command. If ZFS creation fails after a confirmed suspension, vm-bhyve attempts to resume the original guest and reports failure. If suspension or resume is uncertain, preserve `.vm-migration`, inspect `vm list` and the guest log, and keep the original disks isolated. Never remove the guard to force a cold boot.

### Recover disks from a live checkpoint

Use a new guest name to recover a local live checkpoint while the original guest continues to run.

```sh
vm snapshot restore -d devbox@before-test devrecovery
vm info devrecovery
```

The manager holds and verifies the snapshot, then copies the captured disk files into an independent ZFS filesystem on the same datastore. Allow space for a full copy. The original guest, newer writes and retained checkpoint stay intact. The new guest is stopped and has a fresh UUID, a minimal UEFI configuration and no network adapters. It receives the captured CPU count, memory size and disk models. RAM contents, firmware variables, device state, host attachments and custom options stay out of the copy.

This requires consecutively numbered `virtio-blk`, `ahci-hd` or `nvme` disks starting at `disk0`. Use distinct, sector-aligned regular files directly in the guest directory, without links, cloud-init media or disk options. The new files are named `disk0.img`, `disk1.img` and so on. If copying fails, inspect the reported `.vm-recovery-UUID` dataset and the target before retrying. The manager never deletes a dataset during this recovery.

**Treat the copy as a crash-consistent disk image.** A cold boot may need filesystem or database recovery, a boot entry or a recovery key. Disk contents still include the source machine ID, host keys and credentials. Review these before adding any network adapter.

### Restore a guest snapshot

Use a new name to inspect a recovery point without changing the source guest or deleting later snapshots.

```sh
vm snapshot verify devbox@before-upgrade
vm snapshot restore devbox@before-upgrade devtest
vm info devtest
```

`verify` reads the captured configuration from `.zfs/snapshot`, checks the configured disk files and ZVOLs, and checks that the captured datasets still exist in a single ZFS transaction. It checks storage references only. Boot and application recovery still need testing.

`restore` repeats those checks under a temporary recursive ZFS hold. It creates a stopped [linked clone](#linked-clones) on the same datastore with a new UUID and virtual MAC addresses. The source snapshot remains necessary while the clone depends on it. A volume added after the snapshot stays with the source. Review network settings, host paths, PCI assignments and guest identities before starting the recovered guest.

Checked clone recovery requires a local snapshot created by this version of `vm snapshot` on a stopped guest. The `org.vm-bhyve:recovery` property records the stopped state and a checksum of the dataset names. Older snapshots, manually created ZFS snapshots, received replicas and forced snapshots lack this local stopped record. They remain available to the existing clone and rollback commands subject to their normal checks.

Resolve pending stateful migrations before taking a stopped snapshot, restoring, cloning or rolling back. A snapshot that contains a pending migration cannot be used for checked recovery.

Use direct disk files or ZVOLs under the guest. A missing or renamed snapshot member, a symbolic link in place of a disk, or a custom, iSCSI or 9P backing path prevents checked recovery. Protect external storage separately. The checks cover `diskN_name` and `diskN_dev` in the captured configuration. Review any additional devices supplied through custom bhyve options yourself.

### Roll back the original guest

Verify the target and current state before overwriting the current guest.

```sh
vm snapshot list devbox
vm list
```

With the guest fully stopped, restore the latest snapshot and start the recovered guest.

```sh
vm rollback devbox@before-upgrade
vm start devbox
```

Rollback changes the dataset and associated virtual hardware configuration to the selected recovery point. The guest loses disk and configuration changes after that snapshot. Restoring an earlier snapshot requires `vm rollback -r devbox@before-upgrade`, which removes newer snapshots as required. Review the complete snapshot list before opting into that operation. Holds and linked clones can block it, and vm-bhyve preflights the affected filesystems and volumes.

The Plasma Restore action performs an in-place rollback with stopped-state checks and a destructive-action confirmation. Use the CLI's `vm snapshot restore` to recover to a new guest.

### Linked clones

```sh
vm clone devbox@before-upgrade devtest
vm info devtest
```

The source snapshot must exist on the guest dataset and appropriate child volumes. To clone the current disk state instead, stop the source completely and use `vm clone devbox devtest`. This creates an origin snapshot automatically. Clones live on the source guest's ZFS datastore and depend on their origin snapshots.

Each clone receives a distinct guest name, host-side UUID and virtual MAC addresses, a cleaned runtime state, and a fresh cloud-init instance ID and seed when applicable. Explicit guest connection metadata and SLIRP forwards are cleared, and the old generated cloud network-config is removed. Configure any needed static network or forwarded ports before the first start. For clones of installed operating systems, also review guest-internal hostname, machine identity, SSH host keys, static networking, TPM and application-specific identities. Linked clones of guests with external disk devices are rejected.

ZFS maintains origin relationships until dependent clones are removed or managed through ZFS promotion. Keep needed origin snapshots available.

### Snapshot retention

Automatic snapshots use the `auto-` prefix. A per-guest policy controls how many to keep (default seven, range 1–1000). Manual, profile and backup snapshot names have distinct lifetimes.

```sh
vm snapshot policy devbox 7
vm snapshot auto devbox
vm snapshot retain devbox 7
```

`vm snapshot auto` requires the guest to be stopped and creates a new automatic snapshot before applying the policy. A root cron job or external maintenance script can invoke it at an appropriate time after arranging a clean shutdown. The `retain` command shows deletion candidates by default. After reviewing the preview, use the apply flag to remove eligible snapshots.

```sh
vm snapshot retain -f devbox 7
```

Held snapshots and clone dependencies can prevent individual deletions. The command reports retained snapshots and failures for review. Use the Snapshots page's **Automatic snapshot**, **Retention policy**, and **Prune preview** actions for the same workflow.

To delete a selected snapshot explicitly, use `vm snapshot delete devbox@before-upgrade` after checking its dependencies and any backup-incremental requirements. Reserve the `auto-` naming prefix for policy-managed snapshots.

## Verified cloud-image bases

The catalog can reuse a verified ZFS base image instead of importing a complete new raw disk for every guest.

```sh
vm os deploy -L -P latency -N -k /home/alex/.ssh/id_ed25519.pub debian dev01
vm os deploy -L -P latency -N -k /home/alex/.ssh/id_ed25519.pub debian dev02
vm perf bases
```

The first compatible deployment constructs a raw image in a ZFS base dataset under the selected datastore's `.cloud-bases` hierarchy and snapshots it. Subsequent compatible deployments with the same source-image checksum and effective storage properties clone that base. Each guest receives its own UUID, MAC, boot disk growth and NoCloud metadata.

Linked deployment requires verified SHA-256 or SHA-512 media and compatible ZFS file-backed boot disk configuration. Directory datastores or incompatible storage/template configurations use the normal full import path. `vm perf bases -J` reports base provenance, space use and dependent clones. Plan capacity for changed copy-on-write blocks as guests diverge.

The base area is managed as shared origin storage. Review dependencies and preserve required bases before pruning it at the ZFS level. Backups of these guests use independent replication streams when they have origin dependencies outside their own dataset tree.

## Replicate backups to a NAS

Use a ZFS-capable destination host with a dedicated child dataset namespace, sufficient capacity and a suitably authorized SSH account. Both ends need compatible ZFS stream features. Configure host-key verification and batch-mode SSH authentication for the host account executing `vm backup`. The remote account needs permission to receive datasets and query their snapshot GUIDs. Recovery may require permission to send streams as well.

The backup examples assume this storage and SSH configuration.

- Source guest on ZFS, named `devbox`
- SSH destination `backup@nas`
- Destination dataset `tank/vms/devbox`, with its parent namespace already provisioned for this purpose
- Initial backup snapshot `before-upgrade`

### Full and incremental backups

First create a stopped-guest snapshot and send the initial full stream.

```sh
vm snapshot devbox@before-upgrade
vm backup send devbox@before-upgrade backup@nas tank/vms/devbox
```

After the next workload period, shut down the guest and create a new snapshot to send incrementally from the existing verified base.

```sh
vm snapshot devbox@after-upgrade
vm backup send -i before-upgrade devbox@after-upgrade backup@nas tank/vms/devbox
```

Alternatively, create a new timestamped backup snapshot and send it in a single operation while the guest is stopped.

```sh
vm backup create -i after-upgrade devbox backup@nas tank/vms/devbox
```

The resulting snapshot uses a `backup-` timestamp. Retain the local and remote base snapshots needed for future incremental sends. The command verifies the remote base GUID and the resulting snapshot GUID. It holds source and base snapshots during transfer and serializes transfers by guest and destination. Other guests and profile activity can proceed during long network transfers.

The receiver uses unmounted, read-only datasets with the destination's mountpoint hierarchy. Encrypted sources use raw streams. Guests with origins outside the guest dataset tree use independent filesystem and volume sends, preserving the snapshot GUIDs needed for incremental transfers. Both streaming stages and the optional rate limiter are checked. Local snapshots are retained after an unsuccessful transfer.

When retrying a failed backup, retain the intended base and target snapshots. Inspect the destination dataset and GUIDs first. Independent sends can skip already replicated datasets whose GUIDs match. Resolve conflicting or incomplete destination state using the NAS's ZFS administration tools before retrying. The backup command uses explicit receive targets and does not request a destructive `zfs receive -F`.

### Bandwidth and compression

Use `-c` for compressed ZFS send records and `-l <rate>` to throttle transfer through mbuffer. A rate is bytes per second, optionally with a `k`, `M` or `G` suffix. The example throttles an incremental send of a new snapshot named `next-backup`.

```sh
vm backup send -c -l 40M -i after-upgrade devbox@next-backup backup@nas tank/vms/devbox
```

Choose `-i` using the actual most recent shared base. An intervening successful receive can change the correct base. The active profile's `perf_backup_rate` is used when an explicit rate is omitted. Install mbuffer before configuring such a limit. Raw encrypted sends use the source encryption and compression representation.

In Plasma, select the snapshot, choose **Back up**, enter SSH host and destination dataset, and optionally specify an incremental base, compression and rate.

### Recover a replicated guest

Test recovery onto an independent host or into a separate unregistered staging dataset. Make sure the selected backup includes a clean configuration, all required disks and any firmware/TPM state. Also recover any external disks and host-side configuration needed by the guest.

For an unencrypted file-backed guest whose original source is stopped or offline, the following example illustrates recovery on a separate initialized FreeBSD host. The NAS account has send access, `zroot` is an existing local pool, and an empty `zroot/recovery` datastore mount is available.

1. Confirm the exact remote dataset and snapshot. Check the parent mountpoint and local available capacity.

   ```sh
   ssh backup@nas zfs list -r -t snapshot tank/vms/devbox
   zfs list zroot/recovery
   ```

2. Receive into the unused child `zroot/recovery/devbox`. This example saves the full stream in a file so you can verify send success before receiving it. Choose a private, sufficiently large local staging path.

   ```sh
   umask 077
   ssh backup@nas zfs send -R tank/vms/devbox@after-upgrade > /recovery-staging/devbox.zfs &&
       zfs receive -u -x mountpoint -o readonly=on zroot/recovery/devbox < /recovery-staging/devbox.zfs
   ```

3. Compare the remote and received snapshot GUIDs, and inspect the received dataset hierarchy and properties.

   ```sh
   ssh backup@nas zfs get -H -p -o value guid tank/vms/devbox@after-upgrade
   zfs get -H -p -o value guid zroot/recovery/devbox@after-upgrade
   zfs list -r -t filesystem,volume zroot/recovery/devbox
   ```

4. After verifying the receive, mount the recovered filesystem and review the restored `devbox.conf`, firmware and disk paths. Confirm inherited mountpoints, guest name availability and network isolation before registering the store. Only make the recovered guest writable when it is ready for a controlled recovery boot.

   ```sh
   zfs set readonly=off zroot/recovery/devbox
   zfs mount zroot/recovery/devbox
   vm datastore add recovery zfs:zroot/recovery
   vm info devbox
   vm doctor
   ```

5. Verify the guest's network, PCI assignments, CPU capacity, guest identity, and availability of any child volumes. With the original instance offline and the recovered instance prepared, run `vm start devbox` and test its data and services.

The example assumes a simple filesystem-backed disk and a clean stopped-guest snapshot. For recursive or encrypted backups, use the appropriate raw send/key-loading procedure, check descendant mountpoints, volumes and read-only properties, and validate the full recovered hierarchy. Keep the source replica independent and read-only during a recovery drill. See [OpenZFS send and receive](https://openzfs.github.io/openzfs-docs/Basic%20Concepts/Operations/Send%20and%20Receive.html).

## Packaged images and guest migration

The original ZFS image commands create an archival guest image and a manifest in `$vm_dir/images/`. They use the default ZFS datastore for image storage. Create images from powered-off guests with fully managed disks.

```sh
vm image create -d "Clean development image" devbox
vm image list
vm image provision 7a89771e-7198-4bfa-8e27-767721a17a3f devcopy
```

Replace the example UUID with the actual UUID from the image listing. Use `-d <datastore>` with provision to choose a different ZFS datastore. These are archival guest images, while cloud bases and linked clones are ZFS-native provisioning resources. Check archived images for external dependencies, especially when the source is itself a clone. Use the backup workflow for self-contained replication of guests with external clone origins.

To move a guest between prepared FreeBSD/ZFS hosts, start with the
[migration playbook](migration.md). The default transfer uses ZFS over
SSH and shuts down an active guest for the last incremental send.
Matching Adamantium builds can also test experimental RAM pre-copy
and resume with `-l`. On a source with page tracking, `-lD` adds a
running RAM refresh and a third ZFS transfer. If the same bytes occur
in different disk or RAM records, try [long-distance matching](migration.md#repeated-data-in-a-live-transfer)
with `-lZ`. This leaves storage deduplication settings unchanged.

```sh
vm migrate -p -d fast devbox admin@otherhost
vm migrate -n -d fast devbox admin@otherhost
```

The example leaves the target guest stopped, allowing a review of host networking, dataset paths and virtual hardware before starting it. It assumes an existing target datastore named `fast` and administrative SSH access to the target vm-bhyve CLI. For restart migration, use `-t` for a triple-snapshot transfer, or `-1` and `-2 -i <snapshot>` for explicitly staged migrations. Review `vm help migrate` for supported options. Source guests with PCI passthrough or disks external to the dataset need a separately planned transfer. Retain the original guest until recovery or migration verification is complete.
