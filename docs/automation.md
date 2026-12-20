# Automation and structured interfaces

[Documentation home](../README.md#documentation) · [Host setup](getting-started.md) · [Performance](performance.md)

The CLI is the shared administrative interface for shell scripts, the Plasma application and external automation. Use full command names and structured output where supported.

## JSON and TSV

Most listing and planning commands accept `-J` for a JSON array of objects, or `-T` for escaped tab-separated records with a header. The two forms use the same case-sensitive column names. All values in these tables are strings, including numeric values, empty values, booleans represented as text and the `-` placeholder for missing information.

With TSV, fields are separated by actual tab bytes, and record endings are newline bytes. The encoder escapes backslashes, embedded tabs, carriage returns and newlines as `\\`, `\t`, `\r` and `\n`. Decode these escapes after splitting the fields. JSON mode returns the corresponding decoded strings using JSON conventions. Empty tables return `[]` in JSON mode.

Parse fields by their names and tolerate additional fields in future releases. Human-readable column alignment, ordering and descriptive status messages can change. Keep stdout and stderr separate when capturing results.

### Supported table commands and fields

| Command | Column names |
| --- | --- |
| `vm list -J` | NAME, DATASTORE, LOADER, CPU, MEMORY, VNC, AUTO, STATE, TAGS, ZFS, SUSPEND |
| `vm list -J -v` | Base guest fields plus %CPU, RSZ, UPTIME |
| `vm list -J -a` | Base guest fields plus IP, IP_SOURCE, SSH_USER, MOONLIGHT_APP, SSH_HOST, SSH_PORT, RDP_HOST, RDP_PORT, VNC_HOST, VNC_PORT |
| `vm doctor -J` | CHECK, STATUS, DETAILS |
| `vm limits -J` | ARCH, VCPUS, MAX_VCPUS, MEMORY_BYTES, SLIRP, SLIRP_DETAILS |
| `vm datastore list -J` | NAME, TYPE, PATH, ZFS_DATASET |
| `vm switch list -J` | NAME, TYPE, IFACE, ADDRESS, PRIVATE, MTU, VLAN, PORTS |
| `vm os list -J` | NAME, TEMPLATE, DISK, CPU, MEMORY, KIND, ARCH, DESCRIPTION, CONSOLE |
| `vm os versions -J [-R]` | NAME, LATEST |
| `vm device list -J` | DEVICE, BSF, PPT, GROUP, OWNER, DESCRIPTION |
| `vm device groups -J` | GROUP, MEMBERS |
| `vm device wizard -J` | TYPE, BSF, GROUP, MEMBERS, OWNERS, CONFLICTS, DESCRIPTION |
| `vm profile list -J` | PROFILE, DESCRIPTION |
| `vm profile status -J` | PROFILE, STATE |
| `vm profile plan -J <profile>` | ACTION, TARGET, STATE, DETAILS |
| `vm snapshot list -J [guest]` | SNAPSHOT, CREATED, USED, REFERENCED, CLONES, HOLDS, KEEP |
| `vm jail list -J` | NAME, BACKEND, STATE, JID, IPV4, IPV6, PATH |
| `vm perf audit -J`, `vm perf sample -J [guest]`, `vm perf benchmark -J <guest>` | METRIC, VALUE, UNIT, SOURCE |
| `vm perf plan -J <profile>` | TARGET, SETTING, VALUE, STATUS, DETAILS |
| `vm perf compare -J <guest>` | METRIC, BEFORE, AFTER, UNIT, DELTA_PERCENT |
| `vm perf storage -J` | DATASTORE, TIER, AVAILABLE_BYTES, TYPE, PATH, TIER_SOURCE |
| `vm perf bases -J` | DATASTORE, SNAPSHOT, USED_BYTES, REFERENCED_BYTES, CLONES, SOURCE |
| `vm perf nics -J <guest>` | INDEX, MODEL, SWITCH, MTU, SWITCH_MTU, MAC, BACKEND, OUTBOUND, HOSTFWD |
| `vm perf network -J <guest>` | METRIC, VALUE, UNIT, SOURCE |
| `vm perf jail-limits -J <jail>` | RULE |

The table commands above support TSV in addition to JSON, with `vm perf network` using `-J` for its structured latency report. Important separate interfaces include the watcher, Ansible inventory and raw benchmark-tool output. Throughput tests (`vm perf network -J -b`) return iperf3 JSON, and disk tests (`vm perf disk -J`) return fio JSON using those tools' respective schemas.

See `vm help <command>` for command-specific options.

### Guest records

`vm list -J -a -v` includes runtime statistics and guest connection metadata in a single listing. Use `NAME` as the machine key. State values include Running or Bootloader with the process ID, Starting, Stopping, Rebooting, Stopped, Suspended, Locked, Stale lock and Orphaned. Remote locks can include a hostname. Parse the state name before the optional parenthesized detail. `-r` filters out stopped and suspended guests and can still include transition or lock states.

`VNC` reports the running bhyve framebuffer endpoint. `IP` contains comma-separated discovered or explicitly configured guest addresses, and `IP_SOURCE` describes their origin. `SSH_USER` and `MOONLIGHT_APP` carry connection preferences.

The `SSH_HOST` / `SSH_PORT`, `RDP_HOST` / `RDP_PORT` and `VNC_HOST` / `VNC_PORT` pairs are additive SLIRP service-forwarding fields. Prefer a valid corresponding pair for local connections and otherwise use a reachable guest address. A missing `IP` is compatible with a forwarded SSH endpoint. These endpoint fields describe configured forwarding on a running guest. Check connection and service availability when needed.

For example, a structured record for a running SLIRP guest may contain the following fields among others.

```json
{
  "NAME": "devbox",
  "CPU": "4",
  "MEMORY": "8G",
  "STATE": "Running (4242)",
  "VNC": "-",
  "IP": "-",
  "IP_SOURCE": "SLIRP forwarding",
  "SSH_USER": "debian",
  "SSH_HOST": "127.0.0.1",
  "SSH_PORT": "2222",
  "ZFS": "Yes"
}
```

The PID and resources above are illustrative. `ZFS` indicates a ZFS guest datastore. `SUSPEND` describes host suspend capability. Guest application and device support can impose additional restrictions.

### Status and errors

Treat process exit status and report contents as separate inputs to your automation.

- `vm doctor` returns diagnostic rows with `OK`, `INFO`, `WARN` or `ERROR`. Resolve the checks relevant to your intended workload.
- `vm limits` returns the observed host capacity. Handle the unavailable value `MAX_VCPUS="-"` when the host has yet to expose a limit. `SLIRP` is `Yes` or `No` with details.
- `vm profile plan` is a read-only report. Its validation row is `Ready` or `Blocked`. An already-active profile can return a single `Profile` row with `Ready`. Capacity estimates can include `Warn` rows.
- `vm perf plan` uses `STATUS` values including `Ready`, `Configure` and `Blocked`. Its apply command refuses blocked plans.
- `vm os versions` can report `unavailable` for an individual upstream even when the overall listing succeeds.
- Lifecycle start/stop requests can return before guest initialization or shutdown finishes. Check current state and operation-specific logs, using a finite timeout in automation.
- Mutating commands can fail due to lifecycle/PCI locks, busy guests, insufficient resources or unsupported configurations. Check the error before retrying.

A script can use jq (an optional package) to continue only when the report has no ERROR rows.

```sh
report=$(vm doctor -J) || exit 1
printf '%s\n' "$report" | jq -e 'all(.[]; .STATUS != "ERROR")' || exit 1
```

Choose a condition appropriate to the workload. To gate a profile transition, check the exact profile preview, including resource warnings, or use `vm profile check <profile>` before applying. The apply operation reruns preflight validation.

## Event monitoring

```sh
vm watch -v -j -n 1
vm watch -v -j -i 5
```

`vm watch` emits newline-delimited JSON objects containing three arrays, `guests`, `profile` and `jails`. It emits the initial observation and a new complete object when the state changes. FreeBSD's native wait helper uses filesystem notifications with periodic reconciliation. On other platforms or when event waiting is unavailable, it uses periodic checks.

| Flag | Meaning |
| --- | --- |
| `-v` | Include runtime guest statistics |
| `-j` | Include jail state (otherwise `jails` is an empty array) |
| `-i <seconds>` | Reconciliation interval, 1–60 seconds, default 15 |
| `-n <count>` | Number of observations to perform, 1–3600. Use 1 for a single snapshot. Without the flag, monitor continuously. |
| `-q` | Exit when a supervising client closes its input pipe |

There can be fewer emitted objects than requested observations when state is unchanged. Consumers should update their local state from each complete object and reestablish the watcher after a disconnect or failure. The watch interval is a maximum reconciliation interval subject to probe execution and system load.

`vm perf monitor -J -i 2 gamebox` is a separate NDJSON stream of sampled metric arrays. These interfaces let the Plasma manager and external monitoring tools track changes without parsing terminal tables or repeatedly launching a privileged operation for every GUI cell.

## Ansible dynamic inventory

The installed executable `vm-bhyve-inventory` delegates to `vm inventory`. Both expose Ansible's inventory-script protocol using the configured and discovered IPs, available SSH forwarding endpoints, guest names and tags.

```sh
vm tags add devbox development linux
vm tags list devbox
vm list -J -t development
vm inventory --list
vm inventory --host devbox
```

Guests that have an address or a valid SSH forward are included in `all`, `vm_bhyve` and applicable `tag_<name>` groups. Punctuation in a tag is replaced by underscores in the group name. Each host has variables under `_meta.hostvars`. The available connection metadata determines which of the following variables are populated.

| Variable | Type / meaning |
| --- | --- |
| `ansible_host` | String, first guest IP or forwarded SSH host |
| `ansible_port` | Integer, present for a valid forwarded SSH port |
| `ansible_user` | String, present when an SSH user is configured |
| `vm_bhyve_state` | String, current guest state |
| `vm_bhyve_datastore` | String, datastore name |

For `--host`, an unknown or unaddressable guest returns an empty object. The inventory can include stopped guests with an explicit configured IP. Filter state and workload tags as needed. SLIRP forwarding endpoints are reported for running local guests, and loopback endpoints are reachable from the FreeBSD host providing the forwarding.

Use the installed script as an inventory source in an administrative environment that has permission to call the vm CLI.

```sh
ansible-inventory -i /usr/local/sbin/vm-bhyve-inventory --list
```

Alternatively, the Plasma Guests page's **More → Export Ansible inventory** action saves a static JSON inventory. This allows the unprivileged desktop account to use its own SSH credentials.

```sh
ansible-inventory -i ./inventory.json --list
ansible -i ./inventory.json tag_development -m ping
```

Save the export under the actual filename you choose, ensure endpoints are reachable from the control node, and refresh it as guest addresses change. See [Ansible dynamic inventory](https://docs.ansible.com/projects/ansible/latest/inventory_guide/intro_dynamic_inventory.html).

## Desktop authorization

The Plasma application is an ordinary desktop process. Its Polkit actions invoke a restricted helper for supported operations. The helper validates argument shapes, guest/profile names, network settings, public keys, backup destinations and command options, then invokes the installed vm program with a controlled environment.

The local active wheel rule authorizes the read action without repeated prompts. The control action uses Polkit administrator authentication. A successful control authorization permits the selected VM management actions, including guest lifecycle operations, ZFS changes and applying administrator-configured profiles. Keep vm-bhyve configuration, profile hook scripts and installed helper files under administrative ownership and appropriate permissions.

For public-key provisioning through the UI, select a regular OpenSSH public-key file owned by the desktop user. The helper reads the file through a validated file descriptor and passes a temporary copy of its public-key contents to the backend. The file must fit the helper's 64 KiB size limit. Use the guest's private key in the desktop SSH client.

| Environment variable | Purpose |
| --- | --- |
| `VM_PLASMA_ELEVATE=auto` | Default mode. Use the Polkit helper in an ordinary desktop session. |
| `VM_PLASMA_ELEVATE=doas` | Use an explicitly configured, trusted doas policy. Background commands use noninteractive doas. |
| `VM_PLASMA_ELEVATE=none` | Call the CLI directly in an already authorized or test environment. |
| `VM_PLASMA_VM` | Override the CLI path for direct invocation or a trusted test fixture. Polkit's installed helper uses its configured absolute vm path. |

Use root or the site's administrative mechanism for CLI-only operations outside the desktop helper's defined interface. Ensure authorized external automation supplies appropriate privileges through its execution environment. This keeps the normal user's GUI and remote desktop clients separate from privileged guest management.

## Shell completion

For FreeBSD tcsh/csh users, a lightweight completion rule can be added to `~/.cshrc`. The following suggests top-level commands and commonly used subcommands.

```csh
complete vm \
 'p@1@(version init doctor limits perf watch get set list info create install start stop restart suspend discard console configure add reset poweroff destroy rename startall stopall suspendall passthru device profile os datastore switch iso img snapshot rollback clone backup jail migrate image tags inventory help)@' \
 'n@os@(list versions latest show fetch install deploy menu)@' \
 'n@profile@(list show init check plan apply status)@' \
 'n@device@(list groups check wizard)@' \
 'n@perf@(audit plan apply sample monitor benchmark compare network nics nic storage tier disk bases jail-limits jail-limit)@' \
 'n@switch@(list info create add remove destroy vlan address private nat)@' \
 'n@datastore@(list add remove iso img)@' \
 'n@snapshot@(create list delete policy auto retain)@' \
 'n@jail@(list start stop restart info console)@' \
 'n@backup@(create send)@'
```

Run `source ~/.cshrc` in tcsh or start a new shell. For advanced completion tools, fetch guest or catalog names through their structured list interfaces with appropriate privileges.
