# Networking and remote access

[Documentation home](../README.md#documentation) · [Guests](guests.md) · [Performance](performance.md)

A guest NIC specifies a virtual device model and a network backend. The usual `virtio-net` adapter uses a host TAP or another virtual switch path. SLIRP adds a user-mode NAT alternative with its own DHCP and forwarding configuration.

| Network path | Best suited for | Host requirements |
| --- | --- | --- |
| Standard Ethernet bridge | General guests, local LAN services and gaming | Compatible wired network or existing bridge |
| Manual bridge | Host networking already managed in rc.conf | Existing host bridge |
| Isolated bridge or VALE | Private guest-to-guest traffic, secondary high-throughput path | Supported host networking modules and explicit guest addressing or DHCP |
| SLIRP | Workstations, Wi-Fi and quick cloud deployments | NAT-capable bhyve helper and libslirp on FreeBSD 15.1+ |
| VLAN, netgraph or VXLAN | Advanced segmented and multi-host networks | Appropriate FreeBSD support and network configuration |

## Virtual switches

A virtual switch is referenced by name in the guest template or configuration.

```ini
network0_type="virtio-net"
network0_switch="public"
```

vm-bhyve provisions guest network interfaces and connects them to the named switch. Most shipped templates use `public`. An unconnected TAP is possible when no switch or custom connection is configured.

### Standard bridge

Use a wired interface such as a spare Ethernet port that has no host IP addresses. The device must reach the intended physical network.

```sh
vm switch create public
vm switch add public em1
vm switch list
vm switch info public
```

Replace `em1` with the actual interface. Guest DHCP and routing follow the attached network. The host can reach guests through its existing route to that network.

Before adding the host's current management interface to a bridge, plan how to retain its addresses, default route, VLANs, firewall and remote management access. Perform the change from a local console. FreeBSD 15 warns about IP addresses assigned to bridge member interfaces. Configure the host address on the bridge itself. [FreeBSD 15 release notes](https://www.freebsd.org/releases/15.0R/relnotes/) · [FreeBSD Handbook bridging](https://docs.freebsd.org/en/books/handbook/advanced-networking/#network-bridging)

When the host bridge needs an explicit address, use the standard switch's address command after preparing the member interface and network configuration.

```sh
vm switch address public 192.0.2.10/24
vm switch address public 2001:db8::10/64
```

The example uses documentation addresses. Configure the appropriate host gateway and firewall separately. `vm switch list` reports the configured IPv4 and IPv6 addresses in a single switch record.

The initializer loads the required modules. If bridge creation fails, check `vm doctor`, `kldstat` and `ifconfig -C`. Some host configurations benefit from early loading of `if_bridge` and `bridgestp` through `/boot/loader.conf`.

### Existing bridge and persistent host configuration

For a host that manages its network through rc.conf, register an existing bridge. The following rc.conf example defines a persistent static bridge configuration.

```ini
cloned_interfaces="bridge0"
ifconfig_em0="up"
ifconfig_bridge0="addm em0 inet 192.0.2.10/24 up"
defaultrouter="192.0.2.1"
```

This is an illustrative static configuration for one Ethernet link. Merge it with existing rc.conf settings, substituting actual interface names, addresses, routes, IPv6 and DNS settings. Establish the host bridge before registering it with vm-bhyve.

```sh
vm switch create -t manual -b bridge0 public
vm switch list
```

Create this switch in place of the standard `public` switch. Interface membership, VLANs and addresses of a manual bridge are administered through FreeBSD's network configuration. vm-bhyve connects the virtual guest ports.

### Isolated switches, segmentation and host NAT

A switch can exist without a physical member. For example, configure an isolated bridge and a host gateway address.

```sh
vm switch create -a 192.0.2.1/24 private-lan
```

Assign guest addresses in the chosen subnet. Configure DHCP and forwarding/firewall rules on the host if you require routed access. The legacy `vm switch nat` command reports that internal switch NAT is disabled and points to manual firewall configuration. User-mode NAT is available through SLIRP.

When the Adamantium Workstation Plasma tools are installed, VM Manager can enable **Tor routing** for a stopped guest. It creates and owns a private isolated standard switch named `torvms` on bridge `vm-torvms` with gateway `172.31.253.1/24`, moves every guest NIC to it, forwards guest DNS and TCP traffic to local Tor and blocks IPv6 on the bridge. There is no DHCP: configure a unique static IPv4 address in `172.31.253.0/24` with gateway and DNS server `172.31.253.1` in the guest. On the host, `adam --json network tor status` reports the recorded address and gateway for each routed guest.

Enabling requires a stopped guest with at least one supported `virtio-net` or `e1000` adapter. Missing NICs, SLIRP networking, subnet or bridge conflicts, an administrator-created `torvms` switch and more than 16 routed guests are refused. Disabling restores the guest's previous switch membership and MTUs. Removing the last routed guest destroys `torvms`, restores host IPv4 forwarding and stops Tor unless system routing or other routed guests remain. Per-VM routing does not redirect host traffic unless system Tor routing is also enabled. Manage `torvms` through VM Manager rather than `vm switch`; see the Workstation Settings guide for host Tor and Mullvad conflict rules.

Use the following switch types and settings for additional network configurations.

| Type / operation | Usage |
| --- | --- |
| `standard` (default) | Bridge, optional member interfaces, VLAN and IP configuration |
| `manual` | Attach guests to an existing bridge |
| `netgraph` | Virtual switching through netgraph |
| `vale` | Virtual switching through netmap VALE |
| `vlanfilter` | FreeBSD 15+ VLAN-filtering bridge. IP assignment through `vm switch address` is currently unsupported for this type. |
| `vxlan` | L2 network overlay using an interface and VNI appropriate to the host configuration |
| `vm switch vlan <name> <id>` | Configure the standard bridge's VLAN. Use ID 0 to clear it. |
| `vm switch private <name> on` | Isolate guest ports from each other on supported switches. The setting applies at the next fresh guest start. |
| `vm switch remove <name> <interface>` | Remove a managed switch member |
| `vm switch destroy <name>` | Remove a virtual switch and its managed configuration |

Use `vm help switch` and `man vm` for backend-specific options. A guest whose switch is removed may lose connectivity. Shut down or reconfigure affected guests first.

## Bridge-free networking with SLIRP

SLIRP provides user-mode IPv4 NAT, DHCP and DNS through bhyve's native SLIRP backend. The full implementation requires `/usr/libexec/bhyve-slirp-helper` and `libslirp.so.0`, normally present with FreeBSD 15.1+ and the libslirp package. The CLI checks the installed helper and library. The Plasma catalog disables SLIRP selection if host limits report it unavailable. [FreeBSD 15.1 bhyve(8)](https://man.freebsd.org/cgi/man.cgi?manpath=FreeBSD+15.1-RELEASE&query=bhyve&sektion=8)

```sh
pkg install libslirp
vm limits
vm doctor
```

The SLIRP network uses the following default values.

| Setting | Value |
| --- | --- |
| Subnet | `10.0.2.0/24` |
| Default DHCP address | `10.0.2.15` |
| Gateway | `10.0.2.2` |
| DNS | `10.0.2.3` |

Each NIC has its own SLIRP network. A guest obtains an IPv4 address and outbound NAT connectivity automatically when the guest uses DHCP. Direct host access to its private address normally requires a forwarding rule or another reachable NIC.

### Provision with NAT

```sh
vm os deploy -b slirp -H 'tcp:127.0.0.1:2222-:22' \
    -k /home/alex/.ssh/id_ed25519.pub debian natbox
vm list -J -a
```

Connect from your desktop account once the guest SSH service is ready.

```sh
ssh -p 2222 debian@127.0.0.1
```

For a newly created amd64 installer guest use `vm os install -b slirp freebsd natbsd`, or `vm create -b slirp -t linux natlinux` and then boot a verified installer. The Catalog dialog exposes the same backend and forward options. When SLIRP is selected for cloud deployment, the dialog proposes a loopback SSH forward on port 2222. Choose a unique host port for each concurrently running guest.

### Configure port forwarding

Specify each forwarding rule using the following native syntax.

```text
proto:hostaddr:hostport-guestaddr:guestport
```

| Field | Accepted values |
| --- | --- |
| `proto` | Lowercase `tcp` or `udp` |
| `hostaddr` | An IPv4 address, or an empty address for all IPv4 interfaces |
| `hostport` | 1–65535, on the host |
| `guestaddr` | A guest IPv4 address, or an empty address for the default DHCP address |
| `guestport` | 1–65535, in the guest |

Quote the rule string. Separate multiple rules using semicolons or spaces. The following example forwards host ports 2222 and 33890 to guest SSH and RDP ports.

```text
tcp:127.0.0.1:2222-:22;tcp:127.0.0.1:33890-:3389
```

Use a loopback bind for host-local access. To expose a service to other machines, select the intended host address and configure host and guest firewall rules and service authentication. An empty host address or `0.0.0.0` binds all IPv4 interfaces. The CLI rejects malformed ports and overlapping listener definitions, and checks for existing host listeners at startup. If a service is inaccessible, also examine the actual listening sockets with `sockstat -4l`.

The same forwarded endpoints can be configured directly in a stopped guest.

```ini
network0_type="virtio-net"
network0_backend="slirp"
network0_slirp_open="yes"
network0_slirp_hostfwd="tcp:127.0.0.1:2222-:22;tcp:127.0.0.1:33890-:3389"
```

`network0_slirp_open="yes"` is the default and allows outbound network access. Set it to `no` for restricted forwarding-only operation. Remove incompatible switch, custom device, interface name, VLAN and span settings from the NIC when setting SLIRP manually. The CLI's explicit backend override clears those settings automatically.

### Static cloud networking

SLIRP supports one configured IPv4 address in `10.0.2.4` through `10.0.2.254` with prefix length 24, and gateway `10.0.2.2`. The forwarding destination must match the static guest address. The default DNS address is `10.0.2.3`.

```sh
vm os deploy -b slirp -H 'tcp:127.0.0.1:2224-10.0.2.20:22' \
    -n 'ip=10.0.2.20/24;gateway4=10.0.2.2;nameservers=10.0.2.3' \
    -k /home/alex/.ssh/id_ed25519.pub debian natstatic
```

### Change the guest network

Stop the guest with `vm stop natbox` and wait until `vm list` reports it stopped. Hardware changes require a powered-off guest with any saved execution state discarded.

```sh
vm perf nic -b slirp -H 'tcp:127.0.0.1:2223-:22' natbox 0 virtio-net
vm perf nics natbox
vm start natbox
```

To add a secondary SLIRP NIC to a stopped guest, use `vm perf nic -b slirp -H '<rules>' <guest> add virtio-net` or `vm add -d network -b slirp -H '<rules>' <guest>`. To return the primary NIC to a configured bridge, use `vm perf nic natbox 0 virtio-net public 1500` while stopped and discard or adjust guest-side static networking as appropriate.

Cloning assigns new virtual MACs and clears explicit guest connection metadata and SLIRP forwarding rules from the clone. Assign new forwarded ports before starting a clone that needs them.

The SLIRP user-mode datapath is useful for portability and low-configuration access. Use a bridge or an appropriate VALE path for high-throughput and latency-sensitive guest traffic, and measure your workload. SLIRP support was inspired by [amutu/vm-bhyve](https://github.com/amutu/vm-bhyve/commit/d14d02fd0cd39bb5d3ea02b3de132c89337c2184).

## Network hardware and MTU

virtio-net is generally the preferred paravirtual network device where the guest has a driver. e1000 is useful for compatibility. For Windows, add a secondary virtio adapter and test the driver and network before replacing an existing e1000 adapter.

To create an isolated VALE switch and attach a secondary NIC, start with a stopped guest.

```sh
vm switch create -t vale fastnet
vm perf nic devbox add virtio-net fastnet 1500
vm perf nics devbox
vm start devbox
```

Configure both endpoints on this isolated network. A second guest on the same switch or an appropriately configured host-side endpoint is required for traffic. The two NICs should have guest-side routes appropriate to their separate networks.

`networkN_mtu` specifies an explicit virtio-net MTU in bytes. The supported configured range is 1280–9000. For TAP configurations, match the MTU to the host bridge and the full path, including physical members and endpoints. Use 1500 for managed VALE and netgraph paths. The legacy `networkN_slirp_mtu` alias is accepted for SLIRP. Use `networkN_mtu` in new configurations.

A fixed virtual MAC is written when creating a guest. Preserve it when moving a guest or retaining DHCP reservations. A missing MAC uses the runtime generation behavior, and a clone receives its own addresses. Relevant NIC configuration options are annotated in [config.sample](../sample-templates/config.sample).

For a VLAN-filtering bridge on FreeBSD 15+, configure `networkN_vlan_untagged` with the untagged VLAN ID and `networkN_vlan_tagged` with tagged IDs or ranges separated by commas (for example, `20,30-32`). The underlying switch uses the FreeBSD bridge VLAN access-list syntax. [ifconfig(8)](https://man.freebsd.org/cgi/man.cgi?query=ifconfig&sektion=8)

## Guest IP discovery

```sh
vm list -a
vm list -J -a
```

vm-bhyve reads the host's ARP, IPv6 NDP and current dnsmasq leases and matches addresses to a running local guest's configured virtual NIC MAC. These observations depend on current neighbor/lease data. A routed guest or a guest with no recent network activity may need an explicit address.

The following command adds a second path to the configured dnsmasq-format lease files.

```sh
vm set 'ip_leases=/var/db/dnsmasq.leases /path/to/other.leases'
```

Use `vm configure <guest>` to specify reachable addresses and connection preferences.

```ini
guest_ip="192.0.2.10,2001:db8::10"
ssh_user="debian"
moonlight_app="Desktop"
```

`guest_ip` accepts comma- or space-separated addresses with optional CIDR suffixes, and takes precedence over passive discovery. This setting is connection metadata. Set network configuration inside the guest or through cloud-init separately. Use an address actually reachable from the desktop.

For running SLIRP guests, the CLI reports host-side endpoints for TCP forwards targeting guest port 22 (SSH), 3389 (RDP) or 5900 (guest VNC). When the host address binds all interfaces, the local connection uses 127.0.0.1. The `IP_SOURCE` field identifies the discovery method or SLIRP forwarding. An explicit forwarded endpoint can be useful even if `IP` is `-`. See the [structured guest output](automation.md#guest-records) for field names.

## Remote access

Plasma offers three separate connection paths.

| Action | Destination |
| --- | --- |
| **Serial** | Host-side bhyve console via `vm console` |
| **Display** | Bhyve's graphical framebuffer VNC endpoint, including graphical installers |
| **Connect** | SSH, RDP, VNC and Moonlight services inside the guest using its address or the applicable forwarded endpoint |

Graphical installation templates use a loopback VNC listener by default, and existing guest configs with unset `graphics_listen` inherit that default. The active VNC endpoint is displayed in `vm list` and `vm info`. Use KRDC or TigerVNC viewer to open it. For a console assigned port 5900, the KRDC command is shown below.

```sh
krdc vnc://127.0.0.1:5900
```

Plasma uses the actual assigned guest port. A configured graphical console password is passed through to bhyve using the guest's `vnc_password` setting. Keep console endpoints accessible only through intended host interfaces or secure tunnels. [KRDC command-line documentation](https://docs.kde.org/trunk_kf6/en/krdc/krdc/command-line.html)

For guest-side connections, install and enable the corresponding guest service and configure routing or port forwarding. Plasma starts an SSH terminal with the configured user and port, or launches KRDC for remote RDP/VNC. Use the [Sunshine/Moonlight procedure](performance.md#sunshine-and-moonlight) for streaming. Sunshine needs its own reachable guest network path and is best paired with switch-backed networking.

### Troubleshoot connectivity

| Symptom | Check |
| --- | --- |
| No virtual switch / failed interface attachment | `vm switch list`, `vm switch info`, guest NIC config and the host interfaces |
| DHCP timeout | Physical link, VLAN, DHCP service, guest driver and backend |
| Missing guest IP | `vm list -J -a`, host neighbor caches, configured leases or explicit connection metadata |
| SLIRP unavailable | `vm limits`, helper, libslirp and `vm doctor` |
| Forwarded service unavailable | Host bind address and port, guest address, guest service/firewall and `sockstat -4l` |
| Slow path or packet loss | Guest/host MTU, physical switch and link, `vm perf network` and [performance diagnostics](performance.md#network-measurements) |

Guest discovery is passive. For explicit measurement of an addressable running guest, `vm perf network <guest>` performs a bounded ping test and optional throughput measurement as described in the performance guide.
