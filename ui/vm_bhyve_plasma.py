#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause
# SPDX-FileCopyrightText: 2026 vm-bhyve contributors
"""KDE Plasma window and tray icon for vm-bhyve.

The shell tool stays the source of truth. This program lists guests,
applies a workspace profile, and shows the install catalog by running vm.
make install places a menu entry and a tray autostart file for KDE.
"""

import ipaddress
import json
import os
import re
import sys

VM_PATH = "/usr/local/sbin/vm"
HELPER_PATH = "/usr/local/libexec/vm-bhyve-plasma-helper"
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,229}[A-Za-z0-9]")
IDENTIFIER_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
TSV_ESCAPE = re.compile(r"\\([\\trn])")


def unescape_field(value):
    characters = {"\\": "\\", "t": "\t", "r": "\r", "n": "\n"}
    return TSV_ESCAPE.sub(lambda match: characters[match.group(1)], value)



def parse_table(text):
    """Read the CLI's escaped TSV format, with legacy table support."""
    if text.lstrip().startswith("["):
        rows = json.loads(text)
        if not isinstance(rows, list) or any(
            not isinstance(row, dict) or any(not isinstance(value, str) for value in row.values())
            for row in rows
        ):
            raise ValueError("Malformed vm JSON table")
        return rows
    lines = text.splitlines()
    if not lines:
        return []
    if "\t" in lines[0]:
        names = lines[0].split("\t")
        if len(set(names)) != len(names):
            raise ValueError("Duplicate table headers")
        rows = []
        for line in lines[1:]:
            values = line.split("\t")
            if len(values) != len(names):
                raise ValueError("Malformed vm table row")
            rows.append(dict(zip(names, map(unescape_field, values))))
        return rows

    lines = [line.rstrip() for line in lines]
    while lines and not lines[0].strip():
        lines.pop(0)
    if not lines:
        return []
    # Human-formatted group output has a footer after a blank line.
    if "" in lines:
        lines = lines[:lines.index("")]
    header = lines[0]
    starts = []
    index = 0
    while index < len(header):
        if header[index] != " ":
            starts.append(index)
            while index < len(header) and header[index] != " ":
                index += 1
        else:
            index += 1
    names = []
    for pos, start in enumerate(starts):
        end = starts[pos + 1] if pos + 1 < len(starts) else len(header)
        names.append(header[start:end].strip())
    rows = []
    for line in lines[1:]:
        values = []
        for pos, start in enumerate(starts):
            end = starts[pos + 1] if pos + 1 < len(starts) else len(line)
            if start >= len(line):
                values.append("")
            else:
                values.append(line[start:end].strip())
        rows.append(dict(zip(names, values)))
    return rows


def valid_name(value):
    return bool(value) and NAME_RE.fullmatch(value) is not None


def valid_identifier(value):
    return bool(value) and IDENTIFIER_RE.fullmatch(value) is not None


def state_kind(state):
    """Group a vm list STATE cell for button rules and row color."""
    text = (state or "").strip().lower()
    if text.startswith("running"):
        return "running"
    if text.startswith("stopped"):
        return "stopped"
    if text.startswith("suspended"):
        return "suspended"
    if text.startswith("stale lock"):
        return "stale"
    for kind in ("locked", "starting", "bootloader", "rebooting", "stopping", "orphaned"):
        if text.startswith(kind):
            return kind
    return "other"


def row_visible(values, query):
    """True when a table row matches the filter. An empty filter matches all."""
    needle = (query or "").strip().lower()
    if not needle:
        return True
    return needle in " ".join(values).lower()


SNAP_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,254}")


def valid_snap(value):
    return bool(value) and SNAP_RE.fullmatch(value) is not None


_GUEST_ACTIONS = (
    "start",
    "stop",
    "restart",
    "suspend",
    "reset",
    "poweroff",
    "console",
    "display",
    "ssh",
    "rdp",
    "guest_vnc",
    "stream",
    "pair",
    "info",
    "snapshot",
    "rollback",
    "destroy",
)


def guest_actions(state, selected=True, zfs=True, suspend=True, vnc=False, ip=False):
    """Actions are enabled only for eligible guest states and capabilities."""
    flags = {name: False for name in _GUEST_ACTIONS}
    if not selected:
        return flags
    kind = state_kind(state)
    running = kind == "running"
    idle = kind in ("stopped", "suspended")
    flags.update(
        {
            "start": idle or kind == "stale",
            "stop": running or kind in ("starting", "rebooting"),
            "restart": running,
            "suspend": running and suspend,
            "reset": running,
            "poweroff": running or kind in ("bootloader", "orphaned", "stopping"),
            "console": running or kind == "bootloader",
            "display": bool(vnc) and running,
            "ssh": bool(ip) and running,
            "rdp": bool(ip) and running,
            "guest_vnc": bool(ip) and running,
            "stream": bool(ip) and running,
            "pair": bool(ip) and running,
            "info": True,
            "snapshot": zfs and (running or idle),
            "rollback": zfs and kind == "stopped",
            "destroy": idle,
        }
    )
    return flags


def guest_addresses(value):
    addresses = []
    for address in (value or "").split(","):
        address = address.strip()
        if "%" in address and not re.fullmatch(r"[A-Za-z0-9:]+%[A-Za-z0-9_.-]+", address):
            continue
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            continue
        if not ip.is_unspecified and not ip.is_multicast and str(ip) not in addresses:
            addresses.append(str(ip))
    return addresses


def remote_url(protocol, address, port=None):
    ip = ipaddress.ip_address(address)
    host = f"[{str(ip).replace('%', '%25')}]" if ip.version == 6 else str(ip)
    return f"{protocol}://{host}{':' + str(port) if port else ''}"


def vnc_target(endpoint):
    """Return a VNC URL or an absolute Unix socket path from vm list."""
    endpoint = (endpoint or "").strip()
    if endpoint.startswith("/"):
        return endpoint
    host, separator, port = endpoint.rpartition(":")
    if not separator or not port.isascii() or not port.isdigit():
        return ""
    if not 1 <= int(port) <= 65535:
        return ""
    host = host.strip("[]")
    if host in ("", "0.0.0.0", "*"):
        host = "127.0.0.1"
    elif host == "::":
        host = "::1"
    try:
        if ipaddress.ip_address(host).version == 6:
            host = f"[{host}]"
    except ValueError:
        if not re.fullmatch(r"[a-zA-Z0-9._-]+", host):
            return ""
    return f"vnc://{host}:{int(port)}"


def columns_for(rows, preferred):
    """Header order. Known columns stay in front. Unexpected columns follow."""
    if not rows:
        return list(preferred)
    present = [key for key in preferred if key in rows[0]]
    extra = [key for key in rows[0] if key not in present]
    return present + extra


def read_command(args):
    if not args:
        return False
    if args[0] in ("version", "list", "info", "doctor", "inventory"):
        return True
    if len(args) < 2:
        return False
    if tuple(args[:2]) == ("device", "wizard"):
        return len(args) < 3 or args[2] != "create"
    return args[1] in {
        "profile": ("status", "list", "show", "check", "plan"),
        "device": ("list", "groups", "check"),
        "os": ("list", "show", "versions"),
        "snapshot": ("list", "retain") if "-f" not in args else ("list",),
        "jail": ("list", "info"),
    }.get(args[0], ())


def command_argv(args, control=False, interactive=False):
    """Keep the desktop process unprivileged and use the session's Polkit agent."""
    vm = os.environ.get("VM_PLASMA_VM", VM_PATH)
    mode = os.environ.get("VM_PLASMA_ELEVATE", "auto")
    if mode == "none":
        return [vm, *args]
    try:
        root = os.geteuid() == 0
    except AttributeError:
        root = False
    if mode == "auto" and root:
        return [vm, *args]
    if mode == "doas":
        return ["doas", *([] if interactive else ["-n"]), vm, *args]
    operation = "control" if control or not read_command(args) else "read"
    pkexec = ["pkexec"]
    if not interactive:
        pkexec.append("--disable-internal-agent")
    return [*pkexec, HELPER_PATH, operation, *args]


def interactive_argv(args):
    return command_argv(args, interactive=True)


def main(argv=None):
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    from plasma_window import run

    return run(list(sys.argv if argv is None else argv))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ModuleNotFoundError as exc:
        if exc.name and "PySide6" in exc.name:
            sys.stderr.write(
                "vm-bhyve-plasma needs PySide6.\n"
                "On FreeBSD: pkg install py311-pyside6\n"
                "The port is devel/pyside6. Use the package that matches\n"
                "the system Python.\n"
            )
            sys.exit(1)
        raise
