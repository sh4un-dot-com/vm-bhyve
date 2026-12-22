# Performance management and game streaming

[Documentation home](../README.md#documentation) · [Workspaces](workspaces.md) · [Networking](networking.md) · [Storage](storage.md)

Performance management provides host-aware resource planning, passive measurements, opt-in benchmarks, workload comparisons and remote connection settings. Use the Performance page or the corresponding `vm perf` commands. Actual gains depend on the host, storage, guest drivers, application and network. Compare representative workloads before choosing a tuning configuration.

## Measure before tuning

For the companion workstation, the [measurement protocol](https://github.com/sh4un-dot-com/freebsd-src/blob/main/usr.sbin/bsdinstall/desktop/PERFORMANCE.md#measurement-protocol)
separates nested VM tests from physical results. Record the kernel and manager
revisions, the guest driver, the display path and whether WITNESS is enabled.
Compare the same workload on native Linux and in the guest with the same GPU,
monitor, refresh rate and input devices. Report tail latency alongside averages.

Start with the host audit and then capture a representative running workload.

```sh
vm doctor
vm limits
vm perf audit
vm perf sample gamebox
vm perf benchmark -s baseline -n 20 gamebox
```

The audit reports scheduler CPU groups, allowed logical CPUs, NUMA domains, physical memory, relevant capabilities and optional performance tools. The sample observes a short interval of the running workload. Benchmark captures repeated passive samples and saves a labeled report. The ordinary sample and benchmark commands observe the host and existing workload without launching a synthetic disk or network stress test.

After making a controlled change, repeat the same workload and collect a second report.

```sh
vm perf benchmark -s latest -n 20 gamebox
vm perf compare gamebox baseline latest
vm perf compare -J gamebox baseline latest
```

Keep the application, graphics settings, display resolution, guest size, data and background activity comparable. Record the host kernel, pool layout, GPU driver and software versions. Use a warm-up period and repeat the measurements where timing varies. This helps distinguish changes to latency, tail latency, bandwidth and resource consumption from ordinary workload variation.

## CPU and memory tuning

The performance planner uses the FreeBSD scheduler's actual physical-core and simultaneous multithreading (SMT) sibling groups within the process's allowed host CPU mask. It reserves separate physical groups for managed vCPUs, avoids overlapping groups with other managed allocations, and prefers a single NUMA memory domain when an assignment fits. It can also allocate a separate shared CPU pool for background guests.

When several domains fit, the planner prefers the most memory headroom and debits the estimated size of each guest before placing the next. `vm perf audit` reports per-domain estimates in bytes using free and inactive pages above the free target. Missing counters retain CPU topology order. The estimates describe current conditions and do not reserve memory.

For managed vCPU pins on a host advertising `numa-local`, bhyve rechecks the placement and applies a preference directly to guest RAM. The kernel can use remote pages under pressure. The launch path keeps explicit domain settings and uses the existing cpuset policy for shared CPU pools and older bhyve versions.

The planner estimates total guest allocation plus a host reserve and saves per-guest settings. The worker checks these allocations again before boot. Host tasks remain eligible to run on the CPUs allowed to them by the operating system. The reserved-core policy excludes them from generated guest allocations and leaves capacity for the desktop, kernel and services.

Configure tuning inputs in the relevant file under `$vm_dir/.config/profiles/`. The following example targets a gaming profile with a local background guest named `buildbox`.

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

The named background guests must exist. These settings are optional.

| Profile setting | Default | Effect |
| --- | --- | --- |
| `perf_reserve_cores` | 1 | Physical CPU groups reserved from managed guest allocations |
| `perf_reserve_memory` | 2G | Host memory headroom |
| `perf_background` | empty | Space-separated background guest names |
| `perf_background_cores` | 1 when background guests are listed | Physical groups in a shared background pool |
| `perf_background_cpu` | 100 | CPU cap per background guest, in percent of one logical CPU |
| `perf_background_readbps` | empty | Optional background read bandwidth limit |
| `perf_background_writebps` | empty | Optional background write bandwidth limit |
| `perf_backup_rate` | empty | Optional default backup send rate for the active profile, requiring mbuffer |

The foreground tuning plan applies to guests in the profile's `start` list. A background guest is a separate role from the profile's start and stop sets. Existing manual bhyve `-p` pin options require review and migration to managed affinity before tuning the same guest.

```sh
vm perf plan gaming
vm perf plan -J gaming
```

Review each allocation, including `Blocked` rows and the memory reserve. Ensure the host has enough physical CPU groups to serve the target vCPU counts and the requested reserves. Large compute templates can require more distinct cores than a host can allocate for exclusive affinity.

Save the plan after review.

```sh
vm perf apply gaming
vm profile plan gaming
```

The Performance page's **Plan tuning** and **Save tuning** actions use this workflow. The saved guest configurations apply on the next full shutdown and start, including when a guest is already running when the tuning plan is saved. Restart the applicable background and foreground guests through their normal lifecycle and apply the desired profile. Inspect `vm perf plan` and `vm list -v` after the transition.

### Generated guest settings

| Guest key | Meaning |
| --- | --- |
| `cpu_affinity` | Comma-separated host logical CPU IDs, one per guest vCPU in index order |
| `cpu_pool` | Whole-process CPU mask for a background guest |
| `cpu_numa_domain` | Preferred memory domain when the allocated CPUs fit a single domain |
| `wired_memory` | Wired guest allocation enabled by the foreground performance plan |
| `perf_reserve_memory` | Memory-headroom check at start |
| `perf_background_priority` | Scheduling niceness for the background guest |
| `perf_background_cpu`, `perf_background_readbps`, `perf_background_writebps` | Generated background RCTL limits |

The settings are persisted in a guest's configuration. You can edit them with `vm configure <guest>` while preparing the next start. Use `vm perf plan` again after changing guest vCPU counts or the topology of the host. Prefer saving a new plan when moving a tuned guest to hardware with a different CPU layout.

Performance caps use FreeBSD RCTL/RACCT where available, and CPU and NUMA affinity use cpuset. Named background guests can share the same pool. The host's scheduler, interrupts, other processes and shared storage remain relevant to measurable latency.

The following commands inspect and cap a running service jail.

```sh
vm perf jail-limits -J web
vm perf jail-limit web cpu 100
vm perf jail-limit web readbps 40M
vm perf jail-limit web writebps 20M
vm perf jail-limit web readiops 500
vm perf jail-limit web writeiops 500
```

Use `off` in place of a limit to remove that resource cap. This changes the live jail RCTL rule. For persistence, arrange jail startup configuration or a trusted profile hook. The Jails page provides current limits and the same controls. See [cpuset(1)](https://man.freebsd.org/cgi/man.cgi?query=cpuset&sektion=1) and [rctl(8)](https://man.freebsd.org/cgi/man.cgi?query=rctl&sektion=8).

## Native VirtIO, memory and ARC controls

On the companion [FreeBSD workstation fork](https://github.com/sh4un-dot-com/freebsd-src), `vm desktop features` detects the installed schema and kernel capabilities. Native settings are carried into the real bhyve configuration and validated before launch.

| Guest key | Effect |
| --- | --- |
| `virtio_modern=auto` | Modern VirtIO PCI transport when supported |
| `disk0_queues=auto`, `disk0_io_threads=auto` | Choose up to eight block queues and workers from the guest vCPU count |
| `network0_queues=auto` | Opt into up to eight VirtIO network queue pairs based on the vCPU count when modern transport and multiqueue are available. A fixed count from 2 to 16 requires a capable host and enables modern transport. |
| `network0_rx_direct=auto` | Direct receive into guest buffers on a supported single-queue TAP backend. With multiple active queue pairs, request `yes` to use TAP header inspection for steering on newer kernels. Older kernels fall back to buffered steering. |
| `network0_batch_size=64` | Optional VirtIO packet limit per batch, 1 through 1024. |
| `network0_adaptive_batch=auto` | Enable adaptive batching only when bhyve advertises it. After idle time the first packet runs alone. Full batches grow toward the limit. The default is `no` and `yes` requires support. |
| `io_affinity=0-1` | Place bhyve I/O workers on reserved host CPUs |
| `perf_reserve_memory=2G` | Carry the actual guest, shared-region and GPU allocations into host memory admission |
| `cache_warm=256M` | Opt-in bounded working-set learning and ARC warming before launch |
| `balloon_size=auto` | Enable free-page reporting for compatible unwired guests without PCI passthrough |
| `balloon_size=512M` | Ask the guest to inflate its balloon by that amount, with free-page reporting |

`balloon_size=0` explicitly enables reporting without requesting inflation, and `off` disables the device. The kernel reclaims guest-reported free RAM, skips temporarily wired or busy pages, excludes device mappings and refuses reclamation while passthrough DMA is active. A 4 KiB host page size is required for the current implementation. Guest support and actual performance need validation. The foreground wired GPU workload continues to use its fully allocated DMA-safe RAM. Native GPU and IVSHMEM buffers count toward the manager's resource estimates and the kernel's launch admission.

For a running guest with a native balloon enabled, inspect the target and cumulative counters or adjust the requested inflation without rebooting.

On FreeBSD hosts with `hw.vmm.balloon_stats`, the Plasma live memory dialog also shows guest-reported available memory, report age, swap activity, allocation stalls and OOM kills when provided by the driver. The optional [workstation memory service](https://github.com/sh4un-dot-com/freebsd-src/blob/main/usr.sbin/bsdinstall/desktop/README.md#automatic-guest-memory-management) manages only explicitly listed guests. A manual target change pauses automatic adjustments for that VM until the service restarts.

```sh
vm desktop balloon devbox
vm desktop balloon devbox 512M
vm desktop balloon devbox 0
```

Use the **Live memory balloon** action in Plasma for the same controls. The requested and actual inflation values are in bytes. `balloon_discarded_bytes` counts accepted guest-memory discard ranges and `balloon_reclaimed_resident_bytes` counts resident RAM pages actually removed, both cumulatively for the running device. A target change is delivered asynchronously to the guest driver and remains effective for the current VM session. On a cold restart the configured `balloon_size` is used. Automatic memory-pressure policies and physical guest acceptance remain under development.

The `auto` feature settings in the Linux templates resolve against the running host, including stock FreeBSD without these extensions. Explicit native requests require the corresponding capability. For cache warming, use the workstation `vmcache` helper and compare ARC pressure and I/O results under realistic concurrent guest loads.

## Live metrics and saved reports

```sh
vm perf sample
vm perf sample -J gamebox
vm perf monitor -J -i 2 -n 10 gamebox
vm watch -v -j
```

`sample` observes a short interval. Without a specific guest it provides host measurements. `monitor` repeats samples with an interval of 1–60 seconds between samples (default 2), optionally for a bounded count of 1–3600 samples. JSON mode emits one complete table per line. The Performance page's **Live metrics** option periodically updates the selected metrics outside the ordinary command queue.

![Performance manager showing a guest and profile selector with CPU, IOPS, storage wait and queue metrics](images/plasma-performance.png)

*Illustrative Performance page with synthetic metrics for the selected guest.*

Metrics are sourced from host counters and applicable optional utilities.

| Measurement | Scope |
| --- | --- |
| Host CPU and memory | FreeBSD CPU counter deltas and VM memory/sysctl values |
| Guest process | bhyve process CPU use, memory and runtime |
| Guest TAP traffic | Interval byte rates and host interface errors/drops where observable |
| ZFS pool | Pool-wide IOPS, bandwidth, interval-average read/write wait and available queue statistics |
| Host NVIDIA GPU | Utilization, memory use and temperature via nvidia-smi for GPUs visible to the host driver |

A forwarded SLIRP-only VM has a user-mode network path, so TAP measurements may be absent. PCI devices owned by a guest require guest-side tooling for actual GPU utilization, frame timings or audio statistics. Optional metrics appear as their sources become available.

Benchmarks use one to sixty passive samples (default five) and save the mean, nearest-rank median, p95 and p99 for each applicable metric. Files are stored as `$vm_dir/.config/performance/<guest>/<label>.tsv`. The default save label is `latest`, and `compare` defaults to the labels `baseline` and `latest`. Use distinct labels to retain a series of reports. A percentile of interval-average pool wait describes those sampled intervals and is distinct from individual I/O operation latency.

The compare report includes `METRIC`, `BEFORE`, `AFTER`, `UNIT` and `DELTA_PERCENT`. Whether a positive delta is desirable depends on the metric. Higher throughput or FPS can be useful, while higher wait time, packet loss and frame time are generally undesirable.

## Network measurements

Use a running guest with a reachable address known to the manager.

```sh
vm perf network -J gamebox
```

The latency test sends a bounded sequence of eight ICMP requests and reports packet loss, round-trip mean, median, p95, p99, standard deviation and range when available. ICMP response time is one component of a game's end-to-end latency. The non-JSON form also displays the route to the guest.

For throughput, install iperf3 on the host and guest. Start the server inside the guest on a network reachable from the host, then run these client tests on the host.

```sh
# In the guest
iperf3 -s
```

```sh
# On the host
vm perf network -J -b gamebox
vm perf network -J -b -r gamebox
```

The first throughput command tests traffic toward the guest for five seconds. The reverse direction uses iperf3's reverse mode. Stop the guest server when the test is finished. The test operates on the discovered or configured direct guest IP. For SLIRP-only guests use an independently reachable interface or an appropriately configured external iperf3 test path.

Review link speed, bridge path and end-to-end MTU when changing network hardware. Use **Performance → Tests and integrations → Virtio network configuration** or `vm perf nic` while the guest is off. The [networking guide](networking.md#network-hardware-and-mtu) covers staged virtio adoption and VALE.

If Tailscale is installed on the desktop and a guest is reachable via its configured address, choose **Network test → Tailscale connection path**. The manager invokes a bounded Tailscale ping to inspect the connection path. Compare direct and relayed paths with the client's telemetry where applicable.

## Storage measurements

```sh
vm perf storage
vm perf disk -J fast
vm perf bases
```

Configure storage tiers to guide deployment placement, use fio to compare the actual datastore path, and measure application behavior before and after applying a ZFS preset to a new guest. fio writes only its private scratch file and can temporarily consume shared I/O capacity. The reported sequential write and random read results characterize the specific bounded test and host caching/storage stack.

For latency-sensitive workspaces, keep sufficient free capacity and schedule heavy backup transfers, image downloads and disk benchmarks outside sensitive workload periods when possible. Use the backup subcommands' `-l <rate>` option or the profile's `perf_backup_rate` to limit network-side storage replication. See [storage and recovery](storage.md) for preset property values, placement, linked image import and incremental backups.

## Sunshine and Moonlight

Sunshine runs **inside** a Linux or Windows guest that has a working GPU, driver and supported encoding path. Moonlight runs on the FreeBSD desktop or another reachable client. This integration provides remote display, input and audio streaming through the guest's GPU and network.

1. Install Sunshine using the guest OS's supported package or installer. Enable the guest's GPU driver and configure Sunshine's encoder and applications (for example, Desktop or Steam) in its web interface.
2. Install the FreeBSD Moonlight Qt port or package on the desktop.
3. Establish a working guest network path and the necessary Sunshine service/firewall configuration. Use a bridge-backed guest IP where possible.
4. Apply the intended GPU workspace and ensure the guest GPU and Sunshine service are operational. Use `vm list -a` to confirm a reachable address, or configure `guest_ip` if discovery cannot observe it.
5. In Guests, choose **Connect → Pair Moonlight** and enter the displayed PIN in Sunshine. Choose **Stream with Moonlight** after pairing.
6. Select **Connect → Streaming settings** and adjust the per-guest settings to suit the encoding GPU, client decoder, display and network.

The application starts the installed Moonlight client as the desktop user. The default application name is Desktop. Set `moonlight_app="Steam"` in the guest configuration if Sunshine exposes an application named Steam and you want to launch it by default. See [Sunshine documentation](https://docs.lizardbyte.dev/projects/sunshine/latest/) and [Moonlight Qt for FreeBSD](https://cgit.freebsd.org/ports/tree/games/moonlight-qt).

### Streaming presets and options

The Plasma dialog includes the following presets. Bitrate values are in Kbps.

| Preset | Resolution | FPS | Bitrate | Selected options |
| --- | --- | ---: | ---: | --- |
| Client defaults | client setting | client setting | client setting | Use Moonlight's defaults |
| Competitive | 1920×1080 | 120 | 25000 | Hardware decoder, frame pacing off, overlay on |
| High quality | 3840×2160 | 60 | 60000 | Hardware decoder, frame pacing on, overlay on |
| Remote | 1280×720 | 60 | 8000 | 1024-byte packet size, frame pacing and overlay on |
| Desktop | 1920×1080 | 60 | 15000 | Frame pacing and overlay on |

Select a preset and customize resolution, frame rate, bitrate, packet size, codec, decoder, frame pacing and the performance overlay. The supported input ranges are 320×240 to 8192×8192 (each dimension in range), 20–240 FPS, 500–150000 Kbps and packet sizes 512–9000 bytes. Codec options include H.264, HEVC and AV1 where supported. The default setting delegates the choice to Moonlight. The manager checks the installed Moonlight client's advertised stream options before passing custom settings.

Use the overlay to observe network, decode and frame delivery behavior. Select a stable bitrate and codec that both encoder and decoder support. High refresh rate, high resolution and larger frame sizes can increase resource and network demands. The competitive preset prioritizes responsiveness, while the desktop and high-quality presets enable frame pacing. [Moonlight command-line implementation](https://github.com/moonlight-stream/moonlight-qt/blob/master/app/cli/commandlineparser.cpp)

Per-guest streaming preferences are saved by the Qt application's user settings. They can include SSH connection reuse (up to 60 seconds) using a private temporary socket directory for the desktop session.

### PipeWire audio

When PipeWire tools are available, open **Performance → Tests and integrations → PipeWire diagnostics**. The manager runs a noninteractive pw-top sample and displays the reported quantum (`QUANT`), rate (`RATE`) and error counter (`ERR`). Calculate the nominal audio processing period using the reported sample rate.

```text
period in milliseconds = 1000 × QUANT / RATE
```

| Quantum at 48 kHz | Nominal period |
| ---: | ---: |
| 128 frames | 2.67 ms |
| 256 frames | 5.33 ms |
| 512 frames | 10.67 ms |
| 1024 frames | 21.33 ms |

Choose the smallest stable period appropriate to the host and audio devices. A lower quantum increases scheduling pressure and may cause underruns. The optional per-guest streaming audio setting requests a process-local latency via `PIPEWIRE_LATENCY=<quantum>/48000` when the Moonlight client uses PipeWire. The actual device, server and streaming pipeline determine end-to-end audio latency. [PipeWire pw-top documentation](https://docs.pipewire.org/page_man_pw-top_1.html)

## Guest frame-time and application telemetry

The Performance page can import a MangoHud or PresentMon CSV capture or a generic numeric metrics CSV. Use the respective capture application inside the guest to record a representative workload. Keep captures below 100 MiB for the desktop import dialog.

The parser recognizes frame-time columns such as `Frametime`, `FrameTimeMs`, and `MsBetweenPresents`. PresentMon captures with multiple processes or swap chains are analyzed using the longest detected series. For MangoHud, the input can represent interval samples, so the results represent sample-based frame-time statistics.

Use **Import guest telemetry** to view metrics and **Compare guest captures** to compare two compatible inputs. The following CSV illustrates the generic metrics format.

```csv
metric,value,unit
Encoder_latency,4.2,ms
Encoder_latency,4.8,ms
Audio_underruns,2,count
Guest_GPU_usage,81,percent
```

The values above are illustrative fixture data. Frame-time reports include the sample count, mean, percentile measurements and a frame-time-derived sample-based 1% low estimate. For a before/after comparison, use comparable capture lengths, game settings and frame pacing conditions. Track both frame-time tails and GPU, CPU, audio and network observations when diagnosing stutter. [MangoHud](https://github.com/flightlessmango/MangoHud) · [PresentMon](https://github.com/GameTechDev/PresentMon)

## Example tuning workflow

Use this sequence with an existing GPU guest and its gaming profile.

1. Record `vm perf audit` and collect a baseline during a reproducible workload.
2. Review the profile's resource intent and run `vm perf plan gaming`. Adjust vCPUs, reserve memory or background workloads if blocked.
3. Save the plan and perform full guest shutdown/start as needed. Preview and apply the workspace.
4. Collect the same workload with the same measurement label scheme. Compare host metrics and guest capture reports.
5. Evaluate network jitter/throughput, storage contention and the Sunshine/Moonlight overlay if streaming.
6. Keep the measured workload results and the corresponding configuration together.
