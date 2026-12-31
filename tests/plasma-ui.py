#!/usr/bin/env python3
"""Parsers and desktop files for the Plasma window. No display required
for the parser checks. The window is built offscreen when PySide6 imports.
"""

import importlib.util
import json
import os
import sys
import tempfile
from io import StringIO
from pathlib import Path
from unittest.mock import patch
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
eq(stopped["tor"], True, "stopped guest can change Tor routing")
running = mod.guest_actions("Running", True)
eq(running["start"], False, "running stays up")
eq(running["stop"], True, "running can stop")
eq(running["balloon_control"], True, "running balloon action")
eq(stopped["balloon_control"], False, "stopped guest balloon disabled")
eq(mod.read_command(["desktop", "balloon", "myguest"]), True, "balloon read command")
eq(mod.read_command(["desktop", "balloon", "myguest", "512M"]), False, "balloon write command")
sample = dict(balloon_sample="123", balloon_age_ms="230", balloon_capacity_bytes="1073741824",
              balloon_guest_total="1006632960", balloon_guest_available="536870912",
              balloon_guest_oom_kills="1", balloon_guest_alloc_stalls="4", balloon_guest_swap_out="2097152")
eq(mod.balloon_pressure({}), "", "legacy balloon status")
eq(mod.balloon_pressure(sample), "Guest has 512 of 960 MiB available (sample age 0.2 s)\n"
   "1 OOM kill · 4 allocation stalls · 2 MiB swapped out\n", "driver memory report")
eq(mod.balloon_pressure(dict(sample, balloon_age_ms="5000")), "Guest memory report is stale.\n",
   "stale balloon report")
eq(mod.balloon_pressure(dict(sample, balloon_guest_available="2000000000")),
   "Guest memory report is inconsistent.\n", "invalid balloon totals")
eq(running["reset"], True, "running can reset")
eq(running["tor"], False, "running guest cannot change Tor routing")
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
with patch.object(mod.os, "access", return_value=True):
    eq(mod.native_view_argv("myguest", "/var/run/bhyve-view/myguest/console.sock"),
       [mod.NATIVE_VIEWER, "--view", "myguest"], "integrated local viewer")
    eq(mod.native_view_argv("myguest", "/var/run/bhyve-view/other/console.sock"), None,
       "viewer must match guest identity")
eq(mod.parse_table('[{"NAME":"myguest","IP":"192.0.2.10"}]'), [{"NAME": "myguest", "IP": "192.0.2.10"}], "JSON table")
eq(mod.guest_addresses("-,192.0.2.10,2001:db8::1,invalid"), ["192.0.2.10", "2001:db8::1"], "address list")
eq(mod.remote_url("rdp", "2001:db8::1"), "rdp://[2001:db8::1]", "IPv6 RDP")
eq(mod.forwarded_endpoint({"SSH_HOST": "127.0.0.1", "SSH_PORT": "2222"}, "ssh"), ("127.0.0.1", 2222), "SLIRP SSH endpoint")
eq(mod.forwarded_endpoint({"SSH_HOST": "127.0.0.1", "SSH_PORT": "65536"}, "ssh"), None, "invalid forwarded port")
eq(mod.guest_actions("Running", forwards=("rdp",))["rdp"], True, "forwarded desktop action")
eq(mod.guest_actions("Running", forwards=("ssh",))["stream"], False, "SLIRP SSH forward does not enable Moonlight")
eq(mod.moonlight_options({"resolution": "1920x1080", "fps": 120, "bitrate": 25000,
                         "codec": "HEVC", "decoder": "hardware", "frame_pacing": False, "overlay": True}),
   ["--resolution", "1920x1080", "--fps", "120", "--bitrate", "25000", "--video-codec", "HEVC",
    "--video-decoder", "hardware", "--no-frame-pacing", "--performance-overlay"], "Moonlight preset arguments")
eq(mod.audio_environment({"audio_quantum": 128})["PIPEWIRE_LATENCY"], "128/48000", "per-client audio latency")
try:
    mod.moonlight_options({"fps": 99999})
except ValueError:
    pass
else:
    fail("invalid Moonlight FPS accepted")
capture = mod.telemetry_rows(StringIO("Application,ProcessID,SwapChainAddress,MsBetweenPresents\n"
                                      "game,1,A,5\ngame,1,A,10\ngame,1,A,20\nother,2,B,1000\n"))
eq(next(row["VALUE"] for row in capture if row["METRIC"] == "Frame time p99"), "20.000", "PresentMon capture percentile")
eq(next(row["VALUE"] for row in capture if row["METRIC"].startswith("1% low")), "50.000", "slowest frame samples")
guest_metrics = mod.telemetry_rows(StringIO("metric,value,unit\nGPU usage,50,percent\nGPU usage,70,percent\n"))
eq(guest_metrics[0]["VALUE"], "60.000", "guest telemetry import")
eq(mod.compare_metrics(guest_metrics, guest_metrics)[0]["DELTA_PERCENT"], "+0.00", "capture comparison")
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
eq(mod.command_argv(["tor-vm", "cachyos", "enable"]),
   ["pkexec", "--disable-internal-agent", mod.HELPER_PATH, "control", "tor-vm", "cachyos", "enable"], "Polkit per-VM Tor")
loader = SourceFileLoader("plasma_helper", os.path.join(UI, "vm-bhyve-plasma-helper"))
helper_spec = importlib.util.spec_from_loader(loader.name, loader)
helper = importlib.util.module_from_spec(helper_spec)
loader.exec_module(helper)
eq(helper.validate("read", ["list", "-T"]), True, "helper read list")
eq(helper.validate("read", ["limits", "-J"]), True, "host resource limits")
eq(helper.validate("read", ["switch", "list", "-J"]), True, "structured switch listing")
eq(helper.validate("read", ["datastore", "list", "-J"]), True, "structured datastore listing")
eq(helper.validate("control", ["os", "install", "-c", "384", "-m", "32G", "-s", "128G", "-b", "slirp", "-H", "tcp:127.0.0.1:2222-:22", "debian", "largeguest"]), True, "large ISO guest with SLIRP")
eq(helper.validate("control", ["os", "deploy", "-c", "65536", "-k", "/tmp/key.pub", "debian", "largeguest"]), False, "native CPU range")
eq(helper.validate("control", ["os", "install", "-H", "tcp:127.0.0.1:2222-:22", "debian", "natbox"]), False, "forward requires SLIRP")
eq(helper.validate("control", ["os", "install", "-b", "slirp", "-H", "tcp::2222-:22;tcp:127.0.0.1:2222-:22", "debian", "natbox"]), False, "overlapping forward rejected")
eq(helper.validate("control", ["perf", "nic", "-b", "slirp", "-H", "tcp:127.0.0.1:2222-:22", "natbox", "0", "virtio-net", "1500"]), True, "SLIRP NIC editor")
eq(helper.validate("control", ["device", "wizard", "create", "gaming", "gamebox", "1/0/0", "2/0/0", "4/0/0"]), True, "multi-controller GPU wizard")
eq(helper.validate("read", ["destroy", "-f", "myguest"]), False, "read permission cannot destroy")
eq(helper.validate("control", ["configure", "myguest"]), False, "helper rejects arbitrary editor")
eq(helper.validate("control", ["os", "install", "-k", "/tmp/key.pub", "debian-arm64", "armbox"]), True, "cloud deploy")
eq(helper.validate("control", ["profile", "apply", "../escape"]), False, "profile path escape")
eq(helper.validate("control", ["rollback", "-r", "myguest@2026-12-20-12:30:00"]), True, "snapshot timestamp")
eq(helper.validate("read", ["profile", "plan", "-J", "gaming"]), True, "profile preview")
edit = ["profile", "configure", "work", "321-10", "-", "web,dev", "cache", "-", "yes", "no"]
eq(helper.validate("control", edit), True, "authorized workspace edit")
eq(helper.validate("read", edit), False, "workspace edits require authorization")
for position, value in ((2, "../work"), (3, "old"), (4, "a,,b"), (5, "web;other"), (6, "bad name"), (8, "maybe")):
    invalid = edit.copy()
    invalid[position] = value
    eq(helper.validate("control", invalid), False, "reject malformed workspace edit")
eq(helper.validate("control", ["profile", "apply", "work", "321-10"]), True, "revision check")
eq(helper.validate("read", ["device", "wizard", "create", "gaming", "myguest", "1/0/0"]), False, "wizard mutation protected")
eq(helper.validate("control", ["device", "wizard", "create", "gaming", "myguest", "1/0/0", "2/0/0"]), True, "wizard apply")
eq(helper.validate("control", ["os", "deploy", "-c", "4", "-m", "8G", "-k", "/tmp/key.pub", "-n", "ip=192.0.2.10/24", "debian", "devbox"]), True, "cloud deploy options")
eq(helper.validate("control", ["os", "deploy", "-k", "/tmp/key.pub", "-u", "/etc/master.passwd", "debian", "devbox"]), False, "unsafe arbitrary file rejected")
eq(helper.validate("read", ["snapshot", "retain", "myguest", "7"]), True, "retention preview")
eq(helper.validate("read", ["snapshot", "retain", "-f", "myguest", "7"]), False, "retention mutation protected")
eq(helper.validate("control", ["backup", "send", "-i", "base", "myguest@next", "backup@nas", "tank/guests/myguest"]), True, "incremental backup")
eq(helper.validate("control", ["backup", "send", "myguest@next", "-F", "tank/guests"]), False, "SSH option injection rejected")
eq(helper.validate("read", ["jail", "console", "web"]), False, "jail console protected")
eq(helper.validate("control", ["jail", "start", "web"]), True, "jail lifecycle")

eq(helper.validate("read", ["watch", "-q", "-i", "5", "-v", "-j"]), True, "batched watcher")
eq(helper.validate("read", ["watch", "-i", "5000"]), False, "watch interval bounds")
eq(helper.validate("read", ["desktop", "features", "-J"]), True, "native capabilities")
eq(helper.validate("read", ["desktop", "balloon", "myguest"]), True, "balloon status")
eq(helper.validate("read", ["desktop", "balloon", "myguest", "512M"]), False, "balloon mutation protected")
eq(helper.validate("control", ["desktop", "balloon", "myguest", "512M"]), True, "live balloon target")
eq(helper.validate("control", ["desktop", "balloon", "myguest", "-1"]), False, "invalid target")
eq(helper.validate("read", ["desktop", "configure", "myguest", "venus", "yes"]), False, "native configuration protected")
eq(helper.validate("control", ["desktop", "configure", "myguest", "venus", "yes",
                             "1920x1080", "120", "64M", "2G", "4294967296", "/dev/dri/renderD128"]), True, "Venus settings")
eq(helper.validate("control", ["desktop", "configure", "myguest", "ivshmem", "yes",
                             "3840x2160", "120", "128M", "2G", "4G", "/dev/dri/renderD128", "auto"]), True, "native capture and balloon settings")
eq(helper.validate("control", ["desktop", "configure", "myguest", "2d", "yes",
                             "1920x1080", "120", "64M", "256M", "4G", "/dev/dri/renderD128", "-1"]), False, "invalid balloon size")
eq(helper.validate("control", ["desktop", "configure", "myguest", "venus", "yes",
                             "1920x1080", "120", "64M", "2G", "4G", "/dev/mem"]), False, "invalid render node")
eq(helper.validate("control", ["desktop", "agent", "myguest", "shutdown"]), True, "guest agent shutdown")
eq(helper.validate("control", ["desktop", "power", "hibernate"]), True, "workspace hibernate")
eq(helper.validate("read", ["perf", "plan", "-J", "gaming"]), True, "performance preview")
eq(helper.validate("read", ["perf", "apply", "gaming"]), False, "performance mutation protected")
eq(helper.validate("control", ["perf", "benchmark", "-J", "-n", "10", "-s", "baseline", "myguest"]), True, "saved benchmark")
eq(helper.validate("control", ["perf", "benchmark", "-J", "-n", "10", "-s", "../escape", "myguest"]), False, "benchmark path escape")
eq(bool(helper.validate("control", ["perf", "nic", "myguest", "add", "virtio-net", "fastnet", "1500"])), True, "virtio staging")
eq(bool(helper.validate("control", ["perf", "nic", "myguest", "0", "virtio-net", "fastnet", "9999"])), False, "MTU bounds")
eq(helper.validate("control", ["switch", "create", "-t", "vale", "fastnet"]), True, "VALE switch")
eq(helper.validate("control", ["os", "deploy", "-F", "-L", "-P", "latency", "-k", "/tmp/key.pub", "debian", "devbox"]), True, "optimized deployment")
eq(helper.validate("control", ["os", "deploy", "-F", "-d", "default", "-k", "/tmp/key.pub", "debian", "devbox"]), False, "conflicting placement")
eq(helper.validate("control", ["backup", "send", "-c", "-l", "40M", "-i", "base", "myguest@next", "backup@nas", "tank/guests/myguest"]), True, "throttled backup")
eq(helper.validate("read", ["perf", "jail-limits", "-J", "web"]), True, "jail RCTL read")
eq(helper.validate("read", ["perf", "jail-limit", "web", "cpu", "100"]), False, "jail RCTL mutation protected")
eq(helper.validate("control", ["perf", "jail-limit", "web", "writebps", "40M"]), True, "jail I/O cap")
eq(helper.validate("control", ["tor-vm", "cachyos", "enable"]), True, "per-VM Tor enable")
eq(helper.validate("control", ["tor-vm", "cachyos", "disable"]), True, "per-VM Tor disable")
eq(helper.validate("read", ["tor-vm", "cachyos", "enable"]), False, "per-VM Tor requires control")
eq(helper.validate("control", ["tor-vm", "cachyos", "toggle"]), False, "per-VM Tor action allowlist")
eq(helper.validate("control", ["tor-vm", "../escape", "enable"]), False, "per-VM Tor guest validation")
eq(helper.validate("control", ["tor-vm", "cachyos", "enable", "extra"]), False, "per-VM Tor exact arguments")
with patch.object(helper.os, "geteuid", return_value=0), \
        patch.object(helper.os, "chdir"), \
        patch.object(helper.os, "execve") as execute:
    helper.main(["control", "tor-vm", "cachyos", "enable"])
    eq(execute.call_args.args[0], helper.TOR_PYTHON, "Tor helper interpreter")
    eq(execute.call_args.args[1],
       [helper.TOR_PYTHON, "-I", helper.TOR_SETTINGS, "vm", "cachyos", "enable"], "Tor helper command")
    env = execute.call_args.args[2]
    eq(set(env), {"PATH", "HOME", "USER", "LOGNAME", "TERM", "LC_ALL"}, "Tor helper fixed environment")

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
    "'NAME\tDATASTORE\tLOADER\tCPU\tMEMORY\tVNC\tAUTO\tSTATE\tTAGS\tZFS\tSUSPEND\tIP\tIP_SOURCE\tSSH_USER\tMOONLIGHT_APP' "
    "'cachyos\tdefault\tuefi\t4\t8G\t-\tNo\tStopped\tgames\tYes\tYes\t-\t-\t-\tDesktop' "
    "'myguest\tdefault\tuefi\t2\t2G\t127.0.0.1:5901\tYes\tRunning\tdev\tYes\tYes\t192.0.2.10\tconfigured\tdebian\tSteam'\n"
    "  ;;\n"
    "profile)\n"
    "  if [ \"$2\" = status ]; then echo desktop; exit 0; fi\n"
    "  printf '%s\\n' 'PROFILE\tDESCRIPTION' 'desktop\tNative desktop' 'gaming\tGaming and VR'\n"
    "  ;;\n"
    "os)\n"
    "  printf '%s\\n' 'NAME\tTEMPLATE\tDISK\tKIND\tDESCRIPTION' 'freebsd\tfreebsd\t32G\tiso\tFreeBSD RELEASE installer'\n"
    "  ;;\n"
    "snapshot) printf '%s\\n' '[{\"SNAPSHOT\":\"cachyos@base\",\"CREATED\":\"1797770000\",\"USED\":\"1024\",\"REFERENCED\":\"2048\",\"CLONES\":\"-\",\"HOLDS\":\"0\",\"KEEP\":\"7\"}]' ;;\n"
    "jail) printf '%s\\n' '[{\"NAME\":\"web\",\"STATE\":\"Running\",\"BACKEND\":\"Bastille\",\"JID\":\"1\"}]' ;;\n"
    "doctor) printf '%s\\n' '[{\"CHECK\":\"Firmware\",\"STATUS\":\"OK\",\"DETAILS\":\"available\"}]' ;;\n"
    "limits) printf '%s\\n' '[{\"ARCH\":\"amd64\",\"VCPUS\":\"64\",\"MAX_VCPUS\":\"512\",\"MEMORY_BYTES\":\"68719476736\",\"SLIRP\":\"Yes\",\"SLIRP_DETAILS\":\"available\"}]' ;;\n"
    "datastore) printf '%s\\n' '[{\"NAME\":\"default\",\"TYPE\":\"directory\",\"PATH\":\"/vms\"},{\"NAME\":\"fast\",\"TYPE\":\"zfs\",\"PATH\":\"/fast\"}]' ;;\n"
    "switch) printf '%s\\n' '[{\"NAME\":\"public\",\"TYPE\":\"standard\"}]' ;;\n"
    "watch) printf '%s\\n' '{\"guests\":[{\"NAME\":\"cachyos\",\"DATASTORE\":\"default\",\"LOADER\":\"uefi\",\"CPU\":\"4\",\"MEMORY\":\"8G\",\"VNC\":\"-\",\"AUTO\":\"No\",\"STATE\":\"Stopped\",\"TAGS\":\"games\",\"ZFS\":\"Yes\",\"SUSPEND\":\"Yes\",\"IP\":\"-\",\"IP_SOURCE\":\"-\",\"SSH_USER\":\"-\",\"MOONLIGHT_APP\":\"Desktop\"},{\"NAME\":\"myguest\",\"DATASTORE\":\"default\",\"LOADER\":\"uefi\",\"CPU\":\"2\",\"MEMORY\":\"2G\",\"VNC\":\"127.0.0.1:5901\",\"AUTO\":\"Yes\",\"STATE\":\"Running\",\"TAGS\":\"dev\",\"ZFS\":\"Yes\",\"SUSPEND\":\"Yes\",\"IP\":\"192.0.2.10\",\"IP_SOURCE\":\"configured\",\"SSH_USER\":\"debian\",\"MOONLIGHT_APP\":\"Steam\"}],\"profile\":[{\"PROFILE\":\"desktop\",\"STATE\":\"Active\"}],\"jails\":[{\"NAME\":\"web\",\"STATE\":\"Running\",\"BACKEND\":\"Bastille\",\"JID\":\"1\"}]}'; cat >/dev/null ;;\n"
    "perf) printf '%s\n' '[{\"METRIC\":\"Host_CPU\",\"VALUE\":\"15.0\",\"UNIT\":\"percent\",\"SOURCE\":\"fixture\"}]' ;;\n"
    "fail) printf 'simulated failure\\n' >&2; exit 1 ;;\n"
    "esac\n"
    "exit 0\n",
    encoding="utf-8",
)
os.chmod(fake, 0o755)
os.environ["VM_PLASMA_VM"] = fake
os.environ["XDG_CONFIG_HOME"] = fixture.name
from PySide6.QtWidgets import QApplication, QPushButton, QComboBox, QDialog, QLineEdit, QSpinBox
import plasma_window

app = QApplication([])
window = plasma_window.MainWindow()
eq(window.windowTitle(), "vm-bhyve", "title")
if window.tray is None:
    fail("tray icon")
eq(window.nav.count(), 9, "nav pages")
if window.search is None:
    fail("search")
if "sh4un" in plasma_window.ABOUT_HTML:
    fail("about names sh4un")
with patch.object(plasma_window.platform, "freedesktop_os_release",
                  return_value={"NAME": "Test OS"}):
    eq(plasma_window.host_name(), "Test OS", "host name")

watch_rows = [{"NAME": "direct", "STATE": "Stopped"}]
window._watch_buffer = bytearray(json.dumps({
    "guests": watch_rows,
    "profile": [],
}) + "\n", "utf-8")
window._watch_args = ["watch", "-q", "-i", "5"]
with patch.object(plasma_window, "parse_table",
                  side_effect=AssertionError("watch parsed JSON")):
    window._read_watch()
eq(window._guest_rows, watch_rows, "watch uses parsed guest rows")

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
profile_menu = window.profile_label.menu()
profile_menu.aboutToShow.emit()
items = {action.text(): action for action in profile_menu.actions()}
eq(items["desktop"].isChecked(), True, "current workspace marked")
with patch.object(window, "request_profile") as request:
    items["gaming"].trigger()
    request.assert_called_once_with("gaming")
window._got_profile_status('[{"PROFILE":"-","STATE":"Inactive"}]')
eq(window.profile_label.text(), "Choose profile…", "idle workspace chooser")
with patch.object(plasma_window, "parse_table", side_effect=AssertionError("watch reparsed JSON")):
    window._got_profile_status([{"PROFILE": "work", "STATE": "Degraded"}])
    eq(window.profile_label.text(), "work (degraded)", "degraded workspace")
    window._got_profile_status([{"PROFILE": "desktop", "STATE": "Active"}])
eq(window.profile_label.text(), "desktop", "watch and refresh use the same label")
with patch.object(window, "_run") as run, patch.object(window, "_review") as review:
    window._profile_plan("gaming", apply=True)
    preview = run.call_args.args[1]
    result = {"ACTION": "Validation", "TARGET": "gaming", "STATE": "Blocked",
              "DETAILS": "  ! guest cachyos does not exist"}
    preview(json.dumps([result]))
    eq("cachyos" in window.profile_feedback.text(), True, "blocked guest explained")
    review.assert_not_called()
    eq(run.call_count, 1, "blocked workspace cannot apply")
    result.update(STATE="Ready", DETAILS="profile checks passed")
    review.return_value = False
    preview(json.dumps([result]))
    eq(run.call_count, 1, "cancelled switch")
    review.return_value = True
    preview(json.dumps([result]))
    eq(run.call_args.args[0][-3:], ["profile", "apply", "gaming"], "confirmed switch")
    eq(run.call_args.kwargs.get("mutation"), True, "switch uses mutation queue")
    eq(window.profile_label.text(), "desktop", "preview does not claim success")
    window.profile_feedback.hide()
policy = {"PROFILE": "work", "REVISION": "42-123", "START": "", "STOP": "absent",
          "JAIL_START": "", "JAIL_STOP": "", "SNAPSHOT": "yes", "QUIET": "yes"}
old_rows = window._profile_rows
window._watch_buffer = bytearray(json.dumps({
    "guests": window._guest_rows, "profiles": [*old_rows, policy],
    "profile": [{"PROFILE": "work", "STATE": "Active"}],
}) + "\n", "utf-8")
window._read_watch()
window.populate_tray_profiles()
eq([a.text() for a in window.tray_profiles.actions() if a.isChecked()], ["work"], "live tray selection")
eq(window.perf_profile.currentText(), "work", "tuning follows the current workspace")
def edit_workspace(dialog):
    table = dialog.findChild(plasma_window.QTableWidget)
    eq(table.item(0, 2).text(), "Not configured", "unavailable guest rule retained")
    eq(table.cellWidget(0, 3).currentText(), "Stop", "unavailable guest retained its action")
    eq(table.item(1, 2).text(), "Running", "editor reads live jail state")
    table.cellWidget(1, 3).setCurrentIndex(2)
    return QDialog.DialogCode.Accepted
with patch.object(window, "_run") as run, patch.object(QDialog, "exec", edit_workspace):
    window._edit_policy(policy, [], [{"NAME": "web", "STATE": "Running"}])
    eq(run.call_args.args[0][-10:], ["profile", "configure", "work", "42-123", "-", "absent",
                                     "-", "web", "yes", "yes"], "save only the selected settings")
    eq(run.call_args.kwargs.get("mutation"), True, "save uses mutation queue")
with patch.object(window, "_run") as run, patch.object(QDialog, "exec", return_value=QDialog.DialogCode.Rejected):
    window._edit_policy(policy, [], [])
    run.assert_not_called()
window._got_profile_status("desktop")
window._got_profiles(old_rows)
window.populate_tray_profiles()
eq(any(a.text() == "work" for a in window.tray_profiles.actions()), False, "removed profiles disappear")
labels = [button.text() for button in window.findChildren(QPushButton)]
if "Desktop" not in labels or "Gaming" not in labels:
    fail("quick profiles missing: " + " ".join(labels))
window.guests.selectRow(0)
app.processEvents()
eq(window._controls["start"]["button"].isEnabled(), True, "stopped start")
eq(window._controls["stop"]["button"].isEnabled(), False, "stopped stop")
eq(window._controls["tor"]["action"].isEnabled(), True, "stopped guest Tor routing available")
window.guests.selectRow(1)
app.processEvents()
eq(window._controls["start"]["button"].isEnabled(), False, "running start")
eq(window._controls["stop"]["button"].isEnabled(), True, "running stop")
eq(window._controls["tor"]["action"].isEnabled(), False, "running guest Tor routing protected")
eq(window._controls["destroy"]["action"].isEnabled(), False, "running guest protected")
eq(window._controls["display"]["action"].isEnabled(), True, "running guest display")
eq(window._controls["ssh"]["action"].isEnabled(), True, "guest SSH available")
from unittest.mock import patch
with patch.object(plasma_window.shutil, "which", return_value="/usr/local/bin/moonlight"), patch.object(plasma_window.subprocess, "Popen") as launch:
    window.connect_guest("stream")
    launch.assert_called_once_with(["/usr/local/bin/moonlight", "stream", "192.0.2.10", "Steam"])
with patch.object(window, "_terminal") as terminal:
    window.connect_guest("ssh")
    terminal.assert_called_once_with(["ssh", "-l", "debian", "--", "192.0.2.10"])

# Forwarded service endpoints enable their corresponding actions even when
# a NAT guest has no host-routable address. A ready installer opens once.
original_rows = [dict(row) for row in window._guest_rows]
nat_rows = [dict(row) for row in original_rows]
nat_rows[1].update(IP="-", IP_SOURCE="SLIRP forwarding", SSH_HOST="127.0.0.1", SSH_PORT="2222",
                   RDP_HOST="127.0.0.1", RDP_PORT="33890")
window._got_guests(json.dumps(nat_rows))
window.guests.selectRow(1)
eq(window._controls["ssh"]["action"].isEnabled(), True, "SLIRP SSH action")
eq(window._controls["stream"]["action"].isEnabled(), False, "SLIRP stream requires a routed address")
with patch.object(window, "_terminal") as terminal:
    window.connect_guest("ssh")
    terminal.assert_called_once_with(["ssh", "-p", "2222", "-l", "debian", "--", "127.0.0.1"])
with patch.object(plasma_window.shutil, "which", return_value="/usr/local/bin/krdc"), patch.object(plasma_window.subprocess, "Popen") as launch:
    window.connect_guest("rdp")
    launch.assert_called_once_with(["krdc", "rdp://127.0.0.1:33890"])
with patch.object(plasma_window.shutil, "which", return_value="/usr/local/bin/krdc"), patch.object(plasma_window.subprocess, "Popen") as launch:
    window._pending_consoles["myguest"] = time.monotonic() + 10
    window._await_consoles(refresh=False)
    window._await_consoles(refresh=False)
    launch.assert_called_once_with(["krdc", "vnc://127.0.0.1:5901"])
window._got_guests(json.dumps(original_rows))
window.guests.selectRow(1)

window.guests.selectRow(0)
with patch.object(plasma_window.QInputDialog, "getItem", return_value=("Route through Tor", True)), \
        patch.object(window, "_confirm", return_value=True) as confirm, \
        patch.object(window, "_run") as run:
    window.configure_tor()
    eq(run.call_args.args[0][-3:], ["tor-vm", "cachyos", "enable"], "enable per-VM Tor command")
    eq(run.call_args.kwargs.get("mutation"), True, "per-VM Tor is a mutation")
    guidance = confirm.call_args.args[1]
    eq("172.31.253.0/24" in guidance and "172.31.253.1" in guidance, True, "Tor static addressing guidance")
    eq("no DHCP" in guidance, True, "Tor no-DHCP guidance")
with patch.object(plasma_window.QInputDialog, "getItem", return_value=("Remove Tor routing", True)), \
        patch.object(window, "_confirm", return_value=True), patch.object(window, "_run") as run:
    window.configure_tor()
    eq(run.call_args.args[0][-3:], ["tor-vm", "cachyos", "disable"], "disable per-VM Tor command")
with patch.object(plasma_window.QInputDialog, "getItem", return_value=("Route through Tor", True)), \
        patch.object(window, "_confirm", return_value=False), patch.object(window, "_run") as run:
    window.configure_tor()
    run.assert_not_called()
window.guests.selectRow(1)
with patch.object(window, "_run") as run:
    window.configure_tor()
    run.assert_not_called()
    eq("Power off" in window._status.text(), True, "running guest Tor routing guidance")
window.guests.selectRow(0)
with patch.object(window, "_performance_command") as perf:
    window.perf_guest.setCurrentText("cachyos")
    window.configure_nic()
    perf.call_args.args[1]('[{"INDEX":"0","MODEL":"virtio-net","BACKEND":"tap","SWITCH":"torvms","MTU":"1500","HOSTFWD":"-"}]')
eq("Remove Tor routing" in window._status.text(), True, "generic NIC editor protects torvms")
window.guests.selectRow(1)

def configure_large(dialog):
    cpu = dialog.findChild(QSpinBox)
    eq(cpu.maximum(), 512, "host-aware CPU maximum in ISO dialog")
    cpu.setValue(384)
    nat = next(combo for combo in dialog.findChildren(QComboBox) if combo.findData("slirp") >= 0)
    nat.setCurrentIndex(nat.findData("slirp"))
    forward = next(edit for edit in dialog.findChildren(QLineEdit) if edit.placeholderText().startswith("tcp:"))
    forward.setText("tcp:127.0.0.1:2222-:22")
    return QDialog.DialogCode.Accepted

with patch.object(QDialog, "exec", configure_large), patch.object(window, "_run") as run:
    window._provision_dialog({"NAME": "debian", "CPU": "4", "MEMORY": "8G", "DISK": "64G", "CONSOLE": "VNC"}, "largeguest", cloud=False)
    command = run.call_args.args[0][1:]
    eq(command, ["os", "install", "-c", "384", "-m", "8G", "-s", "64G", "-d", "default", "-b", "slirp", "-H", "tcp:127.0.0.1:2222-:22", "debian", "largeguest"], "configured ISO provisioning")

recovery = {"NAME": "steamos", "KIND": "recovery", "CPU": "4", "MEMORY": "8G", "DISK": "128G"}
with patch.object(window, "_need_os", return_value="steamos"), \
        patch.object(window, "_catalog_rows", [recovery]), \
        patch.object(window, "_provision_dialog") as dialog, patch.object(window, "_confirm") as confirm:
    with patch.object(window, "_run") as query:
        window.fetch_os()
        eq(query.call_args.args[0][1:], ["os", "show", "steamos"], "recovery instructions")
    window.guest_name.setText("myguest")
    window.install_os()
    confirm.assert_not_called()
    dialog.assert_not_called()
    window.guest_name.setText("newgame")
    window.install_os()
    dialog.assert_called_once_with(recovery, "newgame", cloud=False)
    window.guest_name.clear()

window.search.setText("cachy")
eq(window.guests.isRowHidden(0), False, "filter keeps cachyos")
eq(window.guests.isRowHidden(1), True, "filter hides myguest")
eq(plasma_window.selected_text(window.guests, "NAME"), "", "hidden selection cleared")
eq(window._controls["destroy"]["action"].isEnabled(), False, "hidden guest protected")
window.search.clear()
window.guests.selectRow(0)
app.processEvents()
eq(window._controls["destroy"]["action"].isEnabled(), True, "stopped guest can be destroyed")

window.nav.setCurrentRow(4)
deadline = time.monotonic() + 5
while time.monotonic() < deadline and (window._busy or window._queue or window.snapshots.rowCount() != 1):
    app.processEvents()
    time.sleep(0.01)
eq(window.snapshots.rowCount(), 1, "snapshot manager data")
window.snapshots.selectRow(0)
eq(window.snapshot_restore.isEnabled(), True, "stopped guest snapshot restore")
window.nav.setCurrentRow(5)
deadline = time.monotonic() + 5
while time.monotonic() < deadline and (window._busy or window._queue or window.jails.rowCount() != 1):
    app.processEvents()
    time.sleep(0.01)
eq(window.jails.rowCount(), 1, "jail manager data")
window.jails.selectRow(0)
eq(window.jail_buttons["stop"].isEnabled(), True, "running jail stop")
eq(window.jail_buttons["start"].isEnabled(), False, "running jail protected")
window.nav.setCurrentRow(6)
deadline = time.monotonic() + 5
while time.monotonic() < deadline and (window._busy or window._queue or window.diagnostics.rowCount() != 1):
    app.processEvents()
    time.sleep(0.01)
eq(window.diagnostics.rowCount(), 1, "doctor report data")
window.nav.setCurrentRow(7)
deadline = time.monotonic() + 5
while time.monotonic() < deadline and (window._busy or window._queue or window.performance.rowCount() != 1):
    app.processEvents()
    time.sleep(0.01)
eq(window.performance.rowCount(), 1, "performance report data")
eq(window._watch_received, True, "state watcher delivered snapshot")
eq(window.perf_guest.findText("myguest") >= 0, True, "performance guest selection")
window.nav.setCurrentRow(0)
window.guests.selectRow(0)
rows = list(window._guest_rows)
item = window.guests.item(0, 0)
window._got_guests(mod.json.dumps(rows))
eq(window.guests.item(0, 0) is item, True, "unchanged table retained")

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
window._metrics_timer.stop()
window._stop_watch()
window._detail_timer.stop()
fixture.cleanup()
print("plasma-ui: ok")
