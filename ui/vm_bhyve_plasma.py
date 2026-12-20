#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause
# SPDX-FileCopyrightText: 2026 vm-bhyve contributors
"""KDE Plasma window and tray icon for vm-bhyve.

The shell tool stays the source of truth. This program lists guests,
applies a workspace profile, and shows the install catalog by running vm.
make install places a menu entry and a tray autostart file for KDE.
"""

import os
import re
import sys

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,62}$")


def parse_table(text):
    """Parse column-aligned vm output. The header row names the fields."""
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    if not lines:
        return []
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
    return bool(value) and NAME_RE.match(value) is not None


def state_kind(state):
    """Group a vm list STATE cell for button rules and row color."""
    text = (state or "").strip().lower()
    if text.startswith("running"):
        return "running"
    if text.startswith("stopped"):
        return "stopped"
    if text.startswith("suspended"):
        return "suspended"
    if text.startswith("locked"):
        return "locked"
    return "other"


def row_visible(values, query):
    """True when a table row matches the filter. An empty filter matches all."""
    needle = (query or "").strip().lower()
    if not needle:
        return True
    return needle in " ".join(values).lower()


SNAP_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,40}$")


def valid_snap(value):
    return bool(value) and SNAP_RE.match(value) is not None


_GUEST_ACTIONS = (
    "start",
    "stop",
    "restart",
    "suspend",
    "reset",
    "poweroff",
    "console",
    "info",
    "snapshot",
    "rollback",
    "destroy",
)


def guest_actions(state, selected=True):
    """Which guest buttons apply. Power off stays available so a bootloader can be cleared."""
    flags = {name: False for name in _GUEST_ACTIONS}
    if not selected:
        return flags
    kind = state_kind(state)
    running = kind == "running"
    flags.update(
        {
            "start": kind in ("stopped", "suspended"),
            "stop": running,
            "restart": running,
            "suspend": running,
            "reset": running,
            "poweroff": True,
            "console": True,
            "info": True,
            "snapshot": True,
            "rollback": True,
            "destroy": True,
        }
    )
    return flags


def columns_for(rows, preferred):
    """Header order. Known columns stay in front. Unexpected columns follow."""
    if not rows:
        return list(preferred)
    present = [key for key in preferred if key in rows[0]]
    extra = [key for key in rows[0] if key not in present]
    return present + extra


def command_argv(args):
    """Build a vm command. Root runs vm. Everyone else uses doas -n."""
    vm = os.environ.get("VM_PLASMA_VM", "vm")
    mode = os.environ.get("VM_PLASMA_ELEVATE", "auto")
    if mode == "none":
        return [vm, *args]
    try:
        root = os.geteuid() == 0
    except AttributeError:
        root = False
    if mode == "auto" and root:
        return [vm, *args]
    return ["doas", "-n", vm, *args]


def interactive_argv(args):
    """A vm command that may ask for a doas password. No -n flag."""
    vm = os.environ.get("VM_PLASMA_VM", "vm")
    mode = os.environ.get("VM_PLASMA_ELEVATE", "auto")
    if mode == "none":
        return [vm, *args]
    try:
        root = os.geteuid() == 0
    except AttributeError:
        root = False
    if mode == "auto" and root:
        return [vm, *args]
    return ["doas", vm, *args]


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
