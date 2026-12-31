#!/usr/bin/env python3
"""Test workspace actions, quiet notifications and suspend on a private D-Bus."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ui"))

from PySide6.QtCore import ClassInfo, QObject, Slot
from PySide6.QtDBus import QDBusAbstractAdaptor, QDBusConnection
from PySide6.QtWidgets import QApplication, QLabel
from plasma_integration import (NOTIFICATIONS, NOTIFICATIONS_PATH, OBJECT, POWER,
                                POWER_PATH, SERVICE, SessionBridge, message)


class Window(QObject):
    def __init__(self):
        super().__init__()
        self._inventory_ready = True
        self._guest_rows = [{"NAME": "cachyos", "STATE": "Running",
                             "VNC": "127.0.0.1:5900", "IP": "192.0.2.1"}]
        self._profile_rows = [{"PROFILE": "gaming"}, {"PROFILE": "work"}]
        self.profile_label = QLabel("gaming")
        self.commands = []
        self.busy = False

    def _mutation_pending(self):
        return self.busy

    def request_guest(self, name, action):
        self.commands.append((action, name))

    def request_profile(self, name):
        self.commands.append(("profile", name))

    def show_page(self, page):
        self.commands.append(("show", page))


@ClassInfo(**{"D-Bus Interface": POWER})
class PowerAdaptor(QDBusAbstractAdaptor):
    def __init__(self, parent):
        super().__init__(parent)
        self.cookies = set()
        self.serial = 9

    @Slot(str, str, result=int)
    def Inhibit(self, app, reason):
        assert app == "vm-bhyve" and reason
        self.serial += 1
        self.cookies.add(self.serial)
        return self.serial

    @Slot(int)
    def UnInhibit(self, cookie):
        self.cookies.discard(cookie)


@ClassInfo(**{"D-Bus Interface": NOTIFICATIONS})
class NotificationAdaptor(QDBusAbstractAdaptor):
    """Match Plasma's unsigned cookie and leave an unrelated hold alone."""
    def __init__(self, parent):
        super().__init__(parent)
        self.cookies = {8}

    @Slot(str, str, "QVariantMap", result="uint")
    def Inhibit(self, app, reason, hints):
        assert app == "vm-bhyve" and reason and not hints
        self.cookies.add(12)
        return 12

    @Slot("uint")
    def UnInhibit(self, cookie):
        self.cookies.remove(cookie)

    @Slot(result=str)
    def Holds(self):
        return json.dumps(sorted(self.cookies))


app = QApplication([])
bus = QDBusConnection.sessionBus()
assert bus.isConnected(), "Run this test in a private session bus"
if sys.argv[1:] == ["--notification-service"]:
    obj = QObject()
    adaptor = NotificationAdaptor(obj)
    assert bus.registerObject(NOTIFICATIONS_PATH, obj, QDBusConnection.RegisterOption.ExportAdaptors)
    assert bus.registerService(NOTIFICATIONS)
    sys.exit(app.exec())
assert not bus.interface().isServiceRegistered(SERVICE).value()
assert not bus.interface().isServiceRegistered(POWER).value()
assert not bus.interface().isServiceRegistered(NOTIFICATIONS).value()


def until(condition):
    deadline = time.monotonic() + 5
    while not condition() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    assert condition(), "D-Bus operation timed out"


def power_service(name):
    connection = QDBusConnection.connectToBus(os.environ["DBUS_SESSION_BUS_ADDRESS"], name)
    obj = QObject()
    adaptor = PowerAdaptor(obj)
    assert connection.registerObject(POWER_PATH, obj, QDBusConnection.RegisterOption.ExportAdaptors)
    assert connection.registerService(POWER)
    return connection, obj, adaptor


first, obj, power = power_service("vm-test-power")
window = Window()
bridge = SessionBridge(window, bus)
assert bridge.register()
until(lambda: bridge.inhibitor.cookie in power.cookies)
assert json.loads(bridge.snapshot)["inhibited"]


def call(method, *args):
    # Make the call from a different client, including Qt's real marshalling.
    code = """
import json, sys
from PySide6.QtCore import QCoreApplication
from PySide6.QtDBus import QDBusConnection, QDBusMessage
from plasma_integration import OBJECT, SERVICE
app = QCoreApplication([])
msg = QDBusMessage.createMethodCall(SERVICE, OBJECT, SERVICE, sys.argv[1])
msg.setArguments(sys.argv[2:])
reply = QDBusConnection.sessionBus().call(msg)
assert not reply.errorName(), reply.errorMessage()
print(json.dumps(reply.arguments()))
"""
    child = subprocess.Popen([sys.executable, "-c", code, method, *args],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             env={**os.environ, "PYTHONPATH": sys.path[0]})
    until(lambda: child.poll() is not None)
    out, err = child.communicate()
    assert child.returncode == 0, err.decode()
    return json.loads(out)[0]


state = json.loads(call("GetState"))
assert state["running"] == 1 and state["guests"][0]["display"]
assert "IP" not in state["guests"][0]
assert call("Activate", "open", "cachyos") is True
assert call("Activate", "stop", "-cachyos") is False
assert call("Activate", "destroy", "cachyos") is False
assert call("Activate", "profile", "gaming") is True
assert call("Activate", "profile", "unknown") is False
until(lambda: window.commands == [("open", "cachyos"), ("profile", "gaming")])
revision = state["revision"]
window._inventory_ready = False
window._guest_rows = []
bridge.publish()
assert bridge.inhibitor.cookie in power.cookies
window._inventory_ready = True
bridge.publish()
until(lambda: bridge.inhibitor.cookie is None and not power.cookies)
assert json.loads(call("GetState"))["revision"] > revision
window.busy = True
bridge.publish()
assert call("Activate", "profile", "gaming") is False
until(lambda: bridge.inhibitor.cookie in power.cookies)
first.unregisterService(POWER)
first.unregisterObject(POWER_PATH)
second, obj2, power2 = power_service("vm-test-power-restart")
until(lambda: bridge.inhibitor.cookie in power2.cookies)
window.busy = False
bridge.publish()
until(lambda: not power2.cookies and bridge.inhibitor.cookie is None)
window._profile_rows[1]["QUIET"] = "yes"
window._active_profile = "work"
bridge.publish()
assert json.loads(bridge.snapshot)["quiet_unavailable"]
service = subprocess.Popen([sys.executable, "-B", __file__, "--notification-service"])
try:
    until(lambda: bridge.notifications.cookie == 12)
    def holds():
        reply = bus.call(message(NOTIFICATIONS, NOTIFICATIONS_PATH, NOTIFICATIONS, "Holds"))
        return json.loads(reply.arguments()[0])
    assert holds() == [8, 12]
    assert json.loads(bridge.snapshot)["quiet"] and not power2.cookies
    window._active_profile = ""
    bridge.publish()
    until(lambda: bridge.notifications.cookie is None)
    assert not json.loads(bridge.snapshot)["quiet"]
    assert holds() == [8]
finally:
    service.terminate()
    service.wait(timeout=5)
bridge.close()
second.unregisterService(POWER)
second.unregisterObject(POWER_PATH)
print("plasma-session: ok")
