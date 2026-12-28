#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause
# SPDX-FileCopyrightText: 2026 vm-bhyve contributors
"""KDE Plasma window and tray icon for vm-bhyve.

The shell tool stays the source of truth. This program lists guests,
applies a workspace profile, and shows the install catalog by running vm.
make install places a menu entry and a tray autostart file for KDE.
"""

import ipaddress
import csv
import json
import math
import os
import re
import sys
from statistics import mean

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
    "desktop_config",
    "balloon_control",
    "agent_info",
    "ssh",
    "rdp",
    "guest_vnc",
    "stream",
    "pair",
    "info",
    "tor",
    "snapshot",
    "rollback",
    "destroy",
)


def guest_actions(state, selected=True, zfs=True, suspend=True, vnc=False, ip=False, forwards=()):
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
            "desktop_config": kind == "stopped",
            "balloon_control": running,
            "agent_info": running,
            "ssh": (bool(ip) or "ssh" in forwards) and running,
            "rdp": (bool(ip) or "rdp" in forwards) and running,
            "guest_vnc": (bool(ip) or "vnc" in forwards) and running,
            "stream": bool(ip) and running,
            "pair": bool(ip) and running,
            "info": True,
            "tor": kind == "stopped",
            "snapshot": zfs and (running or idle),
            "rollback": zfs and kind == "stopped",
            "destroy": idle,
        }
    )
    return flags


def balloon_pressure(values):
    """Format optional driver counters from vm desktop balloon."""
    if "balloon_sample" not in values:
        return ""
    try:
        age = int(values["balloon_age_ms"])
        capacity = int(values["balloon_capacity_bytes"])
        total = int(values["balloon_guest_total"])
        available = int(values["balloon_guest_available"])
    except (ValueError, KeyError):
        return "Guest memory report is incomplete.\n"
    if age >= 5000:
        return "Guest memory report is stale.\n"
    if age < 0 or not 0 <= available <= total <= capacity or not total:
        return "Guest memory report is inconsistent.\n"
    mib = 1024 * 1024
    message = (f"Guest has {available / mib:,.0f} of {total / mib:,.0f} MiB available "
               f"(sample age {age / 1000:.1f} s)\n")
    details = []
    for key, label in (("oom_kills", "OOM kills"), ("alloc_stalls", "allocation stalls"),
                       ("swap_out", "MiB swapped out")):
        value = values.get("balloon_guest_" + key, "")
        if re.fullmatch(r"[0-9]{1,20}", value):
            amount = int(value) / mib if key == "swap_out" else int(value)
            if key != "swap_out" and amount == 1:
                label = label.removesuffix("s")
            details.append(f"{amount:,.0f} {label}")
    return message + (" · ".join(details) + "\n" if details else "")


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


def forwarded_endpoint(row, protocol):
    """Validate the host side of a configured guest service forward."""
    if protocol not in ("ssh", "rdp", "vnc"):
        return None
    prefix = protocol.upper()
    addresses = guest_addresses(row.get(prefix + "_HOST", ""))
    port = row.get(prefix + "_PORT", "")
    if len(addresses) == 1 and re.fullmatch(r"[0-9]{1,5}", port) and 1 <= int(port) <= 65535:
        return addresses[0], int(port)
    return None


def remote_url(protocol, address, port=None):
    ip = ipaddress.ip_address(address)
    host = f"[{str(ip).replace('%', '%25')}]" if ip.version == 6 else str(ip)
    return f"{protocol}://{host}{':' + str(port) if port else ''}"


NATIVE_VIEWER = "/usr/local/bin/vmcenter"


def native_view_argv(name, endpoint):
    if (valid_name(name) and endpoint == f"/var/run/bhyve-view/{name}/console.sock"
            and os.access(NATIVE_VIEWER, os.X_OK)):
        return [NATIVE_VIEWER, "--view", name]
    return None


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
    if args[0] in ("version", "list", "info", "doctor", "limits", "inventory", "watch"):
        return True
    if len(args) < 2:
        return False
    if tuple(args[:2]) == ("desktop", "balloon"):
        return len(args) == 3
    if tuple(args[:2]) == ("device", "wizard"):
        return len(args) < 3 or args[2] != "create"
    return args[1] in {
        "profile": ("status", "list", "show", "check", "plan"),
        "desktop": ("features", "settings"),
        "device": ("list", "groups", "check"),
        "os": ("list", "show", "versions"),
        "snapshot": ("list", "retain") if "-f" not in args else ("list",),
        "jail": ("list", "info"),
        "switch": ("list",),
        "datastore": ("list",),
        "perf": ("audit", "plan", "sample", "compare", "storage", "nics", "bases", "jail-limits"),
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



# Moonlight's client defaults remain available for older installations.
# All explicit arguments are validated before being passed to its CLI.
STREAM_PRESETS = {
    "Client defaults": {},
    "Competitive (1080p / 120 FPS)": {"resolution": "1920x1080", "fps": 120, "bitrate": 25000,
                                      "decoder": "hardware", "frame_pacing": False, "overlay": True},
    "High quality (4K / 60 FPS)": {"resolution": "3840x2160", "fps": 60, "bitrate": 60000,
                                    "decoder": "hardware", "frame_pacing": True, "overlay": True},
    "Remote (720p / 60 FPS)": {"resolution": "1280x720", "fps": 60, "bitrate": 8000,
                                "packet_size": 1024, "frame_pacing": True, "overlay": True},
    "Desktop (1080p / 60 FPS)": {"resolution": "1920x1080", "fps": 60, "bitrate": 15000,
                                  "frame_pacing": True, "overlay": True},
}


def moonlight_options(settings):
    args = []
    if not isinstance(settings, dict):
        raise ValueError("Invalid streaming settings")
    resolution = settings.get("resolution")
    if resolution:
        if not re.fullmatch(r"[0-9]{3,5}x[0-9]{3,5}", str(resolution)):
            raise ValueError("Invalid streaming resolution")
        width, height = map(int, resolution.split("x"))
        if not (320 <= width <= 8192 and 240 <= height <= 8192):
            raise ValueError("Streaming resolution is out of range")
        args += ["--resolution", resolution]
    for key, option, minimum, maximum in (
        ("fps", "fps", 20, 240), ("bitrate", "bitrate", 500, 150000),
        ("packet_size", "packet-size", 512, 9000),
    ):
        value = settings.get(key)
        if value is not None:
            if type(value) is not int or not minimum <= value <= maximum:
                raise ValueError(f"Invalid streaming {key}")
            args += [f"--{option}", str(value)]
    for key, option, allowed in (
        ("codec", "video-codec", ("auto", "H.264", "HEVC", "AV1")),
        ("decoder", "video-decoder", ("auto", "hardware", "software")),
    ):
        value = settings.get(key)
        if value:
            if value not in allowed:
                raise ValueError(f"Invalid streaming {key}")
            args += [f"--{option}", value]
    for key, option in (("frame_pacing", "frame-pacing"), ("overlay", "performance-overlay")):
        if key in settings:
            if type(settings[key]) is not bool:
                raise ValueError(f"Invalid streaming {key}")
            args.append(f"--{option}" if settings[key] else f"--no-{option}")
    return args


def audio_environment(settings):
    quantum = settings.get("audio_quantum", 0)
    if type(quantum) is not int or quantum not in (0, 128, 256, 512, 1024):
        raise ValueError("Invalid PipeWire audio quantum")
    if not quantum:
        return None
    return {**os.environ, "PIPEWIRE_LATENCY": f"{quantum}/48000"}


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * fraction) - 1)]


def telemetry_rows(stream):
    """Analyze guest-exported PresentMon/MangoHud CSV or numeric metrics.

    PresentMon captures may span several processes/swapchains. Analyze the
    longest series and identify it in the results. MangoHud rows can be
    interval samples, so describe percentiles as capture sample statistics.
    """
    reader = csv.reader(stream)
    columns = None
    for fields in reader:
        headers = [re.sub(r"[^a-z0-9]", "", value.lower()) for value in fields]
        if {"metric", "value", "unit"}.issubset(headers) or any(
            header in headers for header in ("msbetweenpresents", "frametime", "frametimems")
        ):
            columns = headers
            break
    if columns is None:
        raise ValueError("No supported frame-time or metric columns found")
    series = {}
    extra = {}
    generic = {"metric", "value", "unit"}.issubset(columns)
    frame_key = next((key for key in ("msbetweenpresents", "frametimems", "frametime") if key in columns), None)
    for fields in reader:
        if len(fields) != len(columns):
            continue
        row = dict(zip(columns, fields))
        try:
            if generic:
                value = float(row["value"])
                if math.isfinite(value) and row["metric"].strip():
                    extra.setdefault((row["metric"], row["unit"]), []).append(value)
                continue
            value = float(row[frame_key])
        except (ValueError, TypeError):
            continue
        if not math.isfinite(value) or value <= 0:
            continue
        identity = " / ".join(row[key] for key in ("application", "processid", "swapchainaddress") if row.get(key))
        series.setdefault(identity or "Frame capture", []).append(value)
        for key, unit in (("gpuload", "percent"), ("cpuload", "percent"), ("gputemp", "C"),
                          ("cpustats", "percent"), ("gpustats", "percent"),
                          ("msgpubusy", "ms"), ("msclicktophotonlatency", "ms")):
            if key in row:
                try:
                    number = float(row[key])
                    if math.isfinite(number) and number >= 0:
                        extra.setdefault((identity, key, unit), []).append(number)
                except ValueError:
                    continue
    report = []

    def metric(name, value, unit, source):
        report.append({"METRIC": name, "VALUE": f"{value:.3f}", "UNIT": unit, "SOURCE": source})

    if series:
        identity = max(series, key=lambda name: len(series[name]))
        frames = series[identity]
        source = f"{identity} ({len(frames)} samples)"
        metric("Average FPS (from frame times)", 1000 / mean(frames), "FPS", source)
        slowest = sorted(frames, reverse=True)[:max(1, math.ceil(len(frames) * 0.01))]
        metric("1% low (slowest sample mean)", 1000 / mean(slowest), "FPS", source)
        for fraction in (0.5, 0.95, 0.99):
            metric(f"Frame time p{int(fraction * 100)}", percentile(frames, fraction), "ms", source)
        metric("Maximum frame time", max(frames), "ms", source)
        for (name, key, unit), values in extra.items():
            if name == identity or (not name and identity == "Frame capture"):
                metric(f"{key} mean", mean(values), unit, source)
    else:
        for (name, unit), values in extra.items():
            metric(f"{name} mean", mean(values), unit, f"Guest export ({len(values)} samples)")
            metric(f"{name} p95", percentile(values, 0.95), unit, "Guest export")
            metric(f"{name} p99", percentile(values, 0.99), unit, "Guest export")
    if not report:
        raise ValueError("No valid numeric telemetry samples found")
    return report


def compare_metrics(before, after):
    previous = {(row["METRIC"], row["UNIT"]): float(row["VALUE"]) for row in before}
    rows = []
    for row in after:
        key = (row["METRIC"], row["UNIT"])
        if key not in previous:
            continue
        old, new = previous[key], float(row["VALUE"])
        rows.append({"METRIC": key[0], "BEFORE": f"{old:.3f}", "AFTER": f"{new:.3f}", "UNIT": key[1],
                     "DELTA_PERCENT": f"{100 * (new - old) / old:+.2f}" if old else "-"})
    return rows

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
                f"On FreeBSD: pkg install py{sys.version_info.major}{sys.version_info.minor}-pyside6\n"
                "The port is devel/pyside6. Use the package that matches\n"
                "the system Python.\n"
            )
            sys.exit(1)
        raise
