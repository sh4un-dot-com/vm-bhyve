#!/usr/bin/env python3
"""Parsers and desktop files for the Plasma window. No display required
for the parser checks. The window is built offscreen when PySide6 imports.
"""

import importlib.util
import os
import sys
import tempfile
from pathlib import Path
from importlib.machinery import SourceFileLoader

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
eq(mod.valid_name("Bad"), True, "CLI supports capitals")
eq(mod.valid_name("a"), False, "CLI minimum name length")
eq(mod.valid_name("bad-"), False, "CLI name ending")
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
eq(stopped["poweroff"], False, "stopped cannot power off")
running = mod.guest_actions("Running", True)
eq(running["start"], False, "running stays up")
eq(running["stop"], True, "running can stop")
eq(running["reset"], True, "running can reset")
eq(running["destroy"], False, "running cannot destroy")
eq(running["rollback"], False, "running cannot roll back")
eq(mod.guest_actions("Bootloader (42)")["poweroff"], True, "bootloader poweroff")
eq(mod.guest_actions("Locked (remote)")["destroy"], False, "remote lock protected")
eq(mod.guest_actions("Stopped", zfs=False)["snapshot"], False, "non-ZFS snapshot")
eq(mod.guest_actions("Running", suspend=False)["suspend"], False, "unsupported suspend")
eq(mod.valid_snap("2026-12-20-12:30:00"), True, "generated snapshot name")
eq(mod.vnc_target("0.0.0.0:5901"), "vnc://127.0.0.1:5901", "local display")
eq(mod.vnc_target("[::1]:5902"), "vnc://[::1]:5902", "IPv6 display")
eq(mod.vnc_target("host:70000"), "", "invalid port")
long_name = "a-profile-whose-name-exceeds-the-human-column-width"
eq(mod.parse_table(f"PROFILE\tDESCRIPTION\n{long_name}\tA\\tB\\\\C\\nD\n"),
   [{"PROFILE": long_name, "DESCRIPTION": "A\tB\\C\nD"}], "escaped long profile")
try:
    mod.parse_table("GROUP\tMEMBERS\ninvalid\n")
except ValueError:
    pass
else:
    fail("malformed TSV table was accepted")
eq(mod.parse_table("GROUP            MEMBERS\nbr:0/1/0         1/0/0\n\nPCI topology estimates:\n"),
   [{"GROUP": "br:0/1/0", "MEMBERS": "1/0/0"}], "legacy footer")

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

os.environ["VM_PLASMA_ELEVATE"] = "polkit"
eq(mod.command_argv(["list", "-T"]),
   ["pkexec", "--disable-internal-agent", mod.HELPER_PATH, "read", "list", "-T"], "Polkit read")
eq(mod.command_argv(["destroy", "-f", "myguest"]),
   ["pkexec", "--disable-internal-agent", mod.HELPER_PATH, "control", "destroy", "-f", "myguest"], "Polkit control")
loader = SourceFileLoader("plasma_helper", os.path.join(UI, "vm-bhyve-plasma-helper"))
helper_spec = importlib.util.spec_from_loader(loader.name, loader)
helper = importlib.util.module_from_spec(helper_spec)
loader.exec_module(helper)
eq(helper.validate("read", ["list", "-T"]), True, "helper read list")
eq(helper.validate("read", ["destroy", "-f", "myguest"]), False, "read permission cannot destroy")
eq(helper.validate("control", ["configure", "myguest"]), False, "helper rejects arbitrary editor")
eq(helper.validate("control", ["os", "install", "-k", "/tmp/key.pub", "debian-arm64", "armbox"]), True, "cloud deploy")
eq(helper.validate("control", ["profile", "apply", "../escape"]), False, "profile path escape")
eq(helper.validate("control", ["rollback", "-r", "myguest@2026-12-20-12:30:00"]), True, "snapshot timestamp")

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
fixture = tempfile.TemporaryDirectory(prefix="plasma-vm-test-")
fake = os.path.join(fixture.name, "vm")
calls = Path(fixture.name) / "calls"
os.environ["VM_FAKE_CALLS"] = str(calls)
Path(fake).write_text(
    "#!/bin/sh\n"
    "printf '%s\\n' \"$*\" >> \"$VM_FAKE_CALLS\"\n"
    "case \"$1\" in\n"
    "list)\n"
    "  printf '%s\\n' "
    "'NAME\tDATASTORE\tLOADER\tCPU\tMEMORY\tVNC\tAUTO\tSTATE\tTAGS\tZFS\tSUSPEND' "
    "'cachyos\tdefault\tuefi\t4\t8G\t-\tNo\tStopped\tgames\tYes\tYes' "
    "'myguest\tdefault\tuefi\t2\t2G\t127.0.0.1:5901\tYes\tRunning\tdev\tYes\tYes'\n"
    "  ;;\n"
    "profile)\n"
    "  if [ \"$2\" = status ]; then echo desktop; exit 0; fi\n"
    "  printf '%s\\n' 'PROFILE\tDESCRIPTION' 'desktop\tNative desktop' 'gaming\tGaming and VR'\n"
    "  ;;\n"
    "os)\n"
    "  printf '%s\\n' 'NAME\tTEMPLATE\tDISK\tKIND\tDESCRIPTION' 'freebsd\tfreebsd\t32G\tiso\tFreeBSD RELEASE installer'\n"
    "  ;;\n"
    "fail) printf 'simulated failure\\n' >&2; exit 1 ;;\n"
    "esac\n"
    "exit 0\n",
    encoding="utf-8",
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
eq(window._controls["destroy"]["action"].isEnabled(), False, "running guest protected")
eq(window._controls["display"]["action"].isEnabled(), True, "running guest display")
window.search.setText("cachy")
eq(window.guests.isRowHidden(0), False, "filter keeps cachyos")
eq(window.guests.isRowHidden(1), True, "filter hides myguest")
eq(plasma_window.selected_text(window.guests, "NAME"), "", "hidden selection cleared")
eq(window._controls["destroy"]["action"].isEnabled(), False, "hidden guest protected")
window.search.clear()
window.guests.selectRow(0)
app.processEvents()
eq(window._controls["destroy"]["action"].isEnabled(), True, "stopped guest can be destroyed")

# Keep explicitly requested operations while coalescing a burst of reads.
window._run(mod.command_argv(["start", "cachyos"]), mutation=True)
for _ in range(20):
    window.refresh_guests(quiet=True)
eq(sum(job.key == "guests" for job in window._queue), 1, "refresh coalesced")
deadline = time.monotonic() + 5
while time.monotonic() < deadline and (window._busy or window._queue):
    app.processEvents()
    time.sleep(0.01)
eq(calls.read_text().splitlines().count("start cachyos"), 1, "mutation executed once")

window._run(mod.command_argv(["fail"]))
deadline = time.monotonic() + 5
while time.monotonic() < deadline and (window._busy or window._queue):
    app.processEvents()
    time.sleep(0.01)
eq(window._status.text(), "simulated failure", "failed command status retained")

window._poll_timer.stop()
window._detail_timer.stop()
fixture.cleanup()
print("plasma-ui: ok")
