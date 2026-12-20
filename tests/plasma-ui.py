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

eq(mod.state_kind("Running"), "running", "running kind")
eq(mod.state_kind("Stopped"), "stopped", "stopped kind")
eq(mod.state_kind("Suspended"), "suspended", "suspended kind")
eq(mod.state_kind("Locked (other)"), "locked", "locked kind")
eq(mod.state_kind(""), "other", "empty kind")
eq(mod.row_visible(["cachyos", "Stopped"], ""), True, "empty filter")
eq(mod.row_visible(["cachyos", "Stopped"], "fed"), False, "miss filter")
eq(mod.row_visible(["cachyos", "Stopped"], "STOP"), True, "filter case")
eq(mod.valid_snap("before-game"), True, "snap ok")
eq(mod.valid_snap(""), False, "snap empty")
eq(mod.valid_snap("bad name"), False, "snap space")
stopped = mod.guest_actions("Stopped", True)
eq(stopped["start"], True, "stopped can start")
eq(stopped["stop"], False, "stopped cannot stop")
eq(stopped["poweroff"], True, "stopped can power off")
running = mod.guest_actions("Running", True)
eq(running["start"], False, "running stays up")
eq(running["stop"], True, "running can stop")
eq(running["reset"], True, "running can reset")
eq(mod.guest_actions("", False)["destroy"], False, "no selection")
eq(
    mod.columns_for([{"NAME": "a", "STATE": "Stopped", "EXTRA": "x"}], ["STATE", "NAME"]),
    ["STATE", "NAME", "EXTRA"],
    "column order",
)
eq(mod.columns_for([], ["NAME"]), ["NAME"], "empty columns")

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
fake = "/tmp/plasma-vm-fake.sh"
open(fake, "w", encoding="utf-8").write(
    "#!/bin/sh\n"
    "case \"$1\" in\n"
    "list)\n"
    "  printf '%s\\n' \\\n"
    "    'NAME     DATASTORE  LOADER  CPU  MEMORY  VNC  AUTO  STATE    TAGS' \\\n"
    "    'cachyos  default    uefi    4    8G      -    No    Stopped  games' \\\n"
    "    'myguest  default    uefi    2    2G      -    Yes   Running  dev'\n"
    "  ;;\n"
    "profile)\n"
    "  if [ \"$2\" = status ]; then echo desktop; exit 0; fi\n"
    "  printf '%s\\n' 'PROFILE          DESCRIPTION' \\\n"
    "    'desktop          Native desktop' \\\n"
    "    'gaming           Gaming and VR'\n"
    "  ;;\n"
    "os)\n"
    "  printf '%s\\n' \\\n"
    "    'NAME               TEMPLATE           DISK     DESCRIPTION' \\\n"
    "    'freebsd            freebsd            32G      FreeBSD RELEASE installer'\n"
    "  ;;\n"
    "esac\n"
    "exit 0\n"
)
os.chmod(fake, 0o755)
os.environ["VM_PLASMA_VM"] = fake
from PySide6.QtWidgets import QApplication, QPushButton
import plasma_window

app = QApplication([])
window = plasma_window.MainWindow()
eq(window.windowTitle(), "vm-bhyve", "title")
if window.tray is None:
    fail("tray icon")
eq(window.nav.count(), 5, "nav pages")
if window.search is None:
    fail("search")
if "sh4un" in plasma_window.ABOUT_HTML:
    fail("about names sh4un")

import time

deadline = time.time() + 5
while time.time() < deadline:
    app.processEvents()
    if (
        window.guests.rowCount() == 2
        and window.profiles.rowCount() == 2
        and window.catalog.rowCount() == 1
        and not window._busy
        and not window._queue
    ):
        break
    time.sleep(0.01)
else:
    fail(
        "window did not load lists: guests={0} profiles={1} catalog={2} status={3} log={4}".format(
            window.guests.rowCount(),
            window.profiles.rowCount(),
            window.catalog.rowCount(),
            window._status.text(),
            window.log.toPlainText()[-400:],
        )
    )

eq(window._summary.text(), "1 running · 2 guests", "summary")
eq(window.profile_label.text(), "desktop", "active profile")
labels = [button.text() for button in window.findChildren(QPushButton)]
if "Desktop" not in labels or "Gaming" not in labels:
    fail("quick profiles missing: " + " ".join(labels))
window.guests.selectRow(0)
app.processEvents()
eq(window._controls["start"]["button"].isEnabled(), True, "stopped start")
eq(window._controls["stop"]["button"].isEnabled(), False, "stopped stop")
window.guests.selectRow(1)
app.processEvents()
eq(window._controls["start"]["button"].isEnabled(), False, "running start")
eq(window._controls["stop"]["button"].isEnabled(), True, "running stop")
eq(window._controls["destroy"]["action"].isEnabled(), True, "destroy action")
window.search.setText("cachy")
eq(window.guests.isRowHidden(0), False, "filter keeps cachyos")
eq(window.guests.isRowHidden(1), True, "filter hides myguest")
os.remove(fake)
print("plasma-ui: ok")
