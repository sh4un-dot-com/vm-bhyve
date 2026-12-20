#!/usr/bin/env python3
"""Parsers and desktop files for the Plasma window. No display required
for the parser checks. The window is built offscreen when PySide6 imports.
"""

import importlib.util
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
UI = os.path.join(ROOT, "ui")
sys.path.insert(0, UI)

spec = importlib.util.spec_from_file_location(
    "vm_bhyve_plasma", os.path.join(UI, "vm_bhyve_plasma.py")
)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def fail(msg):
    print("FAIL: " + msg, file=sys.stderr)
    sys.exit(1)


def eq(got, want, msg):
    if got != want:
        fail(f"{msg}: got {got!r}, want {want!r}")


rows = mod.parse_table(
    "NAME               TEMPLATE           DISK     DESCRIPTION\n"
    "freebsd            freebsd            32G      FreeBSD RELEASE installer\n"
    "midnightbsd        midnightbsd        32G      MidnightBSD release installer\n"
    "tails              tails              16G      Privacy live system. A VM is visible to the host\n"
)
eq(len(rows), 3, "row count")
eq(rows[1]["NAME"], "midnightbsd", "midnightbsd name")
eq(rows[1]["DISK"], "32G", "midnightbsd disk")
eq(rows[1]["DESCRIPTION"], "MidnightBSD release installer", "midnightbsd description")
eq(rows[2]["DESCRIPTION"], "Privacy live system. A VM is visible to the host", "wrapped description")

guests = mod.parse_table(
    "NAME     DATASTORE  LOADER  CPU  MEMORY  VNC  AUTO  STATE    TAGS\n"
    "cachyos  default    uefi    4    8G      -    No    Stopped  -\n"
    "myguest  default    uefi    2    2G      -    Yes   Running  games\n"
)
eq(guests[0]["STATE"], "Stopped", "stopped")
eq(guests[1]["NAME"], "myguest", "running name")
eq(guests[1]["STATE"], "Running", "running state")
eq(mod.parse_table(""), [], "empty")
eq(mod.parse_table("NAME\n"), [], "header only")

eq(mod.valid_name("myguest"), True, "guest ok")
eq(mod.valid_name("bazzite-nvidia"), True, "hyphen ok")
eq(mod.valid_name("Bad"), False, "capitals")
eq(mod.valid_name(""), False, "empty")
eq(mod.valid_name("-bad"), False, "leading hyphen")
eq(mod.valid_name("has space"), False, "space")

os.environ["VM_PLASMA_VM"] = "/usr/local/sbin/vm"
os.environ["VM_PLASMA_ELEVATE"] = "none"
eq(mod.command_argv(["list"]), ["/usr/local/sbin/vm", "list"], "direct")
os.environ["VM_PLASMA_ELEVATE"] = "doas"
eq(
    mod.command_argv(["profile", "apply", "gaming"]),
    ["doas", "-n", "/usr/local/sbin/vm", "profile", "apply", "gaming"],
    "doas",
)
eq(
    mod.interactive_argv(["console", "myguest"]),
    ["doas", "/usr/local/sbin/vm", "console", "myguest"],
    "interactive doas",
)

menu = open(os.path.join(UI, "vm-bhyve.desktop"), encoding="utf-8").read()
tray = open(os.path.join(UI, "vm-bhyve-tray.desktop"), encoding="utf-8").read()
for key in ("OnlyShowIn=KDE", "Icon=vm-bhyve", "Type=Application"):
    if key not in menu:
        fail("menu missing " + key)
    if key not in tray:
        fail("tray missing " + key)
if "Exec=vm-bhyve-plasma\n" not in menu and "Exec=vm-bhyve-plasma\r\n" not in menu:
    if not menu.split("Exec=", 1)[1].startswith("vm-bhyve-plasma"):
        fail("menu exec")
if "--tray" not in tray:
    fail("tray exec")
make = open(os.path.join(ROOT, "Makefile"), encoding="utf-8").read()
for path in (
    "share/applications",
    "etc/xdg/autostart",
    "vm-bhyve.desktop",
    "vm-bhyve-tray.desktop",
    "vm-bhyve.svg",
):
    if path not in make:
        fail("makefile missing " + path)

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["VM_PLASMA_ELEVATE"] = "none"
os.environ["VM_PLASMA_VM"] = "/bin/true"
from PySide6.QtWidgets import QApplication
import plasma_window

app = QApplication([])
window = plasma_window.MainWindow()
eq(window.windowTitle(), "vm-bhyve", "title")
if window.tray is None:
    fail("tray icon")
app.processEvents()
print("plasma-ui: ok")
