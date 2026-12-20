#!/usr/bin/env python3
"""Render the documented Plasma views with synthetic JSON fixtures and no VM commands."""

import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "images"
sys.path.insert(0, str(ROOT / "ui"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["TZ"] = "UTC"
time.tzset()

from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QDialog, QLineEdit, QListWidget

from plasma_window import MainWindow


class CaptureWindow(MainWindow):
    """Use the production widgets and result callbacks without a live backend."""

    def _run(self, *_args, **_kwargs):
        pass

    def _poll(self):
        pass

    def _poll_metrics(self):
        pass


def receive(callback, rows):
    callback(json.dumps(rows))


def save(widget, name, app):
    app.processEvents()
    if not widget.grab().save(str(OUTPUT / name)):
        raise RuntimeError(f"Unable to save {name}")


def guest(name, state, cpu, memory, datastore, ip, vnc="-", tags="-", **extra):
    return {
        "NAME": name, "STATE": state, "CPU": str(cpu), "MEMORY": memory,
        "DATASTORE": datastore, "LOADER": "uefi", "IP": ip,
        "IP_SOURCE": "neighbor cache" if ip != "-" else "-", "VNC": vnc,
        "AUTO": "No", "TAGS": tags, "ZFS": "Yes", "SUSPEND": "No",
        "SSH_USER": "-", "MOONLIGHT_APP": "Desktop", "SSH_HOST": "-", "SSH_PORT": "-",
        "RDP_HOST": "-", "RDP_PORT": "-", "VNC_HOST": "-", "VNC_PORT": "-",
        **extra,
    }


def main():
    with tempfile.TemporaryDirectory(prefix="vm-bhyve-doc-ui-") as config:
        os.environ["XDG_CONFIG_HOME"] = config
        app = QApplication([])
        app.setStyle("Fusion")
        window = CaptureWindow(initial_refresh=False)
        window.resize(1500, 780)
        window.show()
        window._poll_timer.stop()
        window._metrics_timer.stop()
        guests = [
            guest("gamebox", "Running (4242)", 16, "32G", "fast", "192.0.2.24", tags="gaming,gpu"),
            guest("devbox", "Running (4310)", 4, "8G", "fast", "-", tags="development",
                  IP_SOURCE="SLIRP forwarding", SSH_HOST="127.0.0.1", SSH_PORT="2222", SSH_USER="debian"),
            guest("bsdbox", "Running (4360)", 2, "2G", "default", "192.0.2.30",
                  LOADER="bhyveload", SSH_USER="freebsd"),
            guest("winbox", "Stopped", 16, "32G", "fast", "-", tags="windows"),
            guest("installbox", "Running (4401)", 4, "8G", "default", "-",
                  vnc="127.0.0.1:5900"),
        ]
        receive(window._got_guests, guests)
        receive(window._got_profile_status, [{"PROFILE": "gaming", "STATE": "Active"}])
        receive(window._got_profiles, [
            {"PROFILE": "desktop", "DESCRIPTION": "Native FreeBSD desktop and services"},
            {"PROFILE": "gaming", "DESCRIPTION": "Gaming guest with dedicated GPU and USB"},
            {"PROFILE": "dev", "DESCRIPTION": "Development guest with a dedicated GPU"},
        ])
        window.guests.selectRow(1)
        window._show_detail("devbox", "Datastore: fast\nCPU: 4 vCPU\nMemory: 8G\n"
                            "Network: SLIRP, DHCP\nSSH: debian@127.0.0.1 port 2222")
        window.log.setPlainText("Example guest state snapshot received.")
        save(window, "plasma-guests.png", app)

        window.nav.setCurrentRow(2)
        entry = {"NAME": "debian-cloud", "TEMPLATE": "linux", "CPU": "2", "MEMORY": "2G",
                 "DISK": "32G", "KIND": "disk", "ARCH": "amd64", "CONSOLE": "Serial",
                 "DESCRIPTION": "Debian 13 generic cloud disk"}
        receive(window._got_catalog, [entry])
        receive(window._got_limits, [{
            "ARCH": "amd64", "VCPUS": "32", "MAX_VCPUS": "32",
            "MEMORY_BYTES": str(128 * 1024 ** 3), "SLIRP": "Yes", "SLIRP_DETAILS": "available",
        }])
        receive(window._got_datastores, [
            {"NAME": "default", "TYPE": "zfs", "PATH": "/vm"},
            {"NAME": "fast", "TYPE": "zfs", "PATH": "/fast/vm"},
        ])

        def capture_dialog(dialog):
            for combo in dialog.findChildren(QComboBox):
                for index in range(combo.count()):
                    if combo.itemText(index).startswith("High capacity"):
                        combo.setCurrentIndex(index)
                    elif combo.itemText(index).startswith("SLIRP —"):
                        combo.setCurrentIndex(index)
                if combo.findText("fast") >= 0:
                    combo.setCurrentText("fast")
                if combo.findText("latency") >= 0:
                    combo.setCurrentText("latency")
            for field in dialog.findChildren(QLineEdit):
                if field.placeholderText() == "Select an OpenSSH public key":
                    field.setText("/home/alex/.ssh/id_ed25519.pub")
                if field.text() == "tcp:127.0.0.1:2222-:22":
                    field.setText("tcp:127.0.0.1:2224-:22")
            for checkbox in dialog.findChildren(QCheckBox):
                if checkbox.text().startswith("Reuse verified ZFS"):
                    checkbox.setChecked(True)
            dialog.show()
            save(dialog, "plasma-cloud-deploy.png", app)
            dialog.hide()
            return QDialog.DialogCode.Rejected

        with patch.object(QDialog, "exec", capture_dialog):
            window._provision_dialog(entry, "buildbox", cloud=True)

        window.nav.setCurrentRow(3)
        candidates = [
            {"TYPE": "GPU", "BSF": "1/0/0", "GROUP": "br:0/1/0", "MEMBERS": "1/0/0 1/0/1",
             "OWNERS": "gamebox", "CONFLICTS": "-", "DESCRIPTION": "ppt0: dedicated graphics adapter"},
            {"TYPE": "USB", "BSF": "2/0/0", "GROUP": "slot:2/0", "MEMBERS": "2/0/0",
             "OWNERS": "gamebox", "CONFLICTS": "-", "DESCRIPTION": "ppt2: guest USB controller"},
            {"TYPE": "USB", "BSF": "3/0/0", "GROUP": "slot:3/0", "MEMBERS": "3/0/0",
             "OWNERS": "-", "CONFLICTS": "-", "DESCRIPTION": "xhci1: dedicated USB controller"},
            {"TYPE": "GPU", "BSF": "0/2/0", "GROUP": "slot:0/2", "MEMBERS": "0/2/0",
             "OWNERS": "-", "CONFLICTS": "host console GPU", "DESCRIPTION": "vgapci0: host display"},
        ]

        def capture_wizard(dialog):
            dialog.resize(740, 470)
            controllers = dialog.findChild(QListWidget)
            for index in range(controllers.count()):
                controllers.item(index).setSelected(True)
            dialog.show()
            save(dialog, "plasma-gpu-wizard.png", app)
            dialog.hide()
            return QDialog.DialogCode.Rejected

        with patch.object(QDialog, "exec", capture_wizard):
            window._wizard_dialog(json.dumps(candidates))

        window.nav.setCurrentRow(1)
        plan = [
            {"ACTION": "Stop", "TARGET": "gamebox", "STATE": "Running", "DETAILS": "16 vCPU, 32G memory (fast)"},
            {"ACTION": "Snapshot", "TARGET": "gamebox", "STATE": "Running",
             "DETAILS": "recursive snapshot before switching"},
            {"ACTION": "Resources", "TARGET": "desktop", "STATE": "Estimate",
             "DETAILS": "6 vCPU, 10240 MiB memory including guests that will remain running"},
            {"ACTION": "Restore", "TARGET": "1/0/0", "STATE": "Pending", "DETAILS": "return to vgapci1"},
            {"ACTION": "Restore", "TARGET": "1/0/1", "STATE": "Pending", "DETAILS": "return to hdac1"},
            {"ACTION": "Restore", "TARGET": "2/0/0", "STATE": "Pending", "DETAILS": "return to xhci0"},
            {"ACTION": "Start jail", "TARGET": "web", "STATE": "Stopped", "DETAILS": "service jail lifecycle"},
            {"ACTION": "Validation", "TARGET": "desktop", "STATE": "Ready", "DETAILS": "profile checks passed"},
        ]

        def capture_plan(dialog):
            dialog.resize(780, 540)
            dialog.show()
            save(dialog, "plasma-profile-plan.png", app)
            dialog.hide()
            return QDialog.DialogCode.Rejected

        with patch.object(window, "_run", side_effect=lambda _argv, callback, **_: receive(callback, plan)):
            with patch.object(QDialog, "exec", capture_plan):
                window._profile_plan("desktop", apply=True)

        window.nav.setCurrentRow(4)
        receive(window._got_snapshots, [
            {"SNAPSHOT": "devbox@before-upgrade", "CREATED": "1797753600",
             "USED": "536870912", "REFERENCED": "8589934592", "CLONES": "fast/vm/devtest",
             "HOLDS": "0", "KEEP": "7"},
            {"SNAPSHOT": "devbox@auto-20261220-090000", "CREATED": "1797757200",
             "USED": "104857600", "REFERENCED": "9126805504", "CLONES": "-",
             "HOLDS": "0", "KEEP": "7"},
            {"SNAPSHOT": "gamebox@profile-gaming-20261220-120000", "CREATED": "1797768000",
             "USED": "1073741824", "REFERENCED": "34359738368", "CLONES": "-",
             "HOLDS": "0", "KEEP": "7"},
        ])
        window.snapshots.selectRow(0)
        window._show_detail("devbox@before-upgrade", "Illustrative ZFS restore point\n"
                            "Linked clone: devtest\nAutomatic retention: 7")
        window.log.clear()
        save(window, "plasma-snapshots.png", app)

        window.nav.setCurrentRow(7)
        window.perf_guest.setCurrentText("gamebox")
        window.perf_profile.setCurrentText("gaming")
        receive(window._performance_result, [
            {"METRIC": "Host_CPU", "VALUE": "24.8", "UNIT": "percent", "SOURCE": "kern.cp_time interval"},
            {"METRIC": "Guest_CPU", "VALUE": "208.6", "UNIT": "percent", "SOURCE": "bhyve process (100% = one CPU)"},
            {"METRIC": "Pool_read_IOPS", "VALUE": "240", "UNIT": "ops/s", "SOURCE": "pool-wide interval"},
            {"METRIC": "Pool_write_IOPS", "VALUE": "108", "UNIT": "ops/s", "SOURCE": "pool-wide interval"},
            {"METRIC": "Pool_read_wait", "VALUE": "180000", "UNIT": "ns", "SOURCE": "pool-wide average total wait"},
            {"METRIC": "Pool_write_wait", "VALUE": "260000", "UNIT": "ns", "SOURCE": "pool-wide average total wait"},
            {"METRIC": "Pool_pending_IO", "VALUE": "2", "UNIT": "count", "SOURCE": "pool-wide queue snapshot"},
        ])
        window._show_detail("Sample", "Illustrative host and guest metrics.\n"
                            "Use Benchmark to capture a baseline during the workload\n"
                            "and Compare to inspect changes after tuning.")
        save(window, "plasma-performance.png", app)
        window.hide()
        app.quit()
    print("Rendered six Plasma documentation screenshots in docs/images")


if __name__ == "__main__":
    main()
