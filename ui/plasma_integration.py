# SPDX-License-Identifier: BSD-2-Clause
"""Session-bus workspace integration and Plasma power inhibition."""

import json
import os

from PySide6.QtCore import ClassInfo, QObject, QTimer, Signal, Slot
from PySide6.QtDBus import (QDBus, QDBusAbstractAdaptor, QDBusConnection, QDBusMessage,
                          QDBusPendingCallWatcher, QDBusServiceWatcher)

from vm_bhyve_plasma import state_kind, valid_identifier, valid_name, vnc_target

SERVICE = "org.vm_bhyve.Plasma"
OBJECT = "/org/vm_bhyve/Plasma"
POWER = "org.freedesktop.PowerManagement.Inhibit"
POWER_PATH = "/org/freedesktop/PowerManagement/Inhibit"
ACTIVE_GUESTS = {"running", "starting", "bootloader", "rebooting", "stopping", "orphaned", "locked"}
HOST_SETTINGS = "/usr/local/bin/desktop-settings"


def message(service, path, interface, method, *args):
    result = QDBusMessage.createMethodCall(service, path, interface, method)
    result.setArguments(list(args))
    return result


class PowerInhibitor(QObject):
    """Hold an idle-suspend inhibitor without interrupting screen locking."""

    changed = Signal()

    def __init__(self, bus, parent=None):
        super().__init__(parent)
        self.bus = bus
        self.desired = False
        self.cookie = None
        self.pending = None
        self.generation = 0
        self.owner = ""
        self.failed = False
        self.watcher = None
        if bus.isConnected():
            self.watcher = QDBusServiceWatcher(POWER, bus, parent=self)
            self.watcher.serviceOwnerChanged.connect(self.owner_changed)
            reply = bus.interface().serviceOwner(POWER)
            if reply.isValid():
                self.owner = reply.value()

    def owner_changed(self, _service, _old, owner):
        self.owner = owner
        self.generation += 1
        self.cookie = None
        self.pending = None
        self.failed = False
        self.changed.emit()
        self.reconcile()

    def set_desired(self, desired):
        if self.desired != desired:
            self.desired = desired
            self.failed = False
        self.reconcile()

    def reconcile(self):
        if not self.owner or self.pending is not None or self.failed:
            return
        if self.desired == (self.cookie is not None):
            return
        acquiring = self.desired
        owner, generation = self.owner, self.generation
        request = (message(owner, POWER_PATH, POWER, "Inhibit", "vm-bhyve",
                           "Virtual machines or workspace operations are active")
                   if acquiring else message(owner, POWER_PATH, POWER, "UnInhibit", self.cookie))
        pending = QDBusPendingCallWatcher(self.bus.asyncCall(request, 2500), self)
        self.pending = pending
        pending.finished.connect(lambda *_: self.finished(pending, generation, acquiring))

    def finished(self, pending, generation, acquiring):
        if generation == self.generation and pending == self.pending:
            self.pending = None
            if pending.isError():
                self.failed = True
            elif acquiring:
                args = pending.reply().arguments()
                if len(args) == 1 and isinstance(args[0], int) and args[0] >= 0:
                    self.cookie = args[0]
                else:
                    self.failed = True
            else:
                self.cookie = None
            self.changed.emit()
            self.reconcile()
        pending.deleteLater()

    def close(self):
        # PowerDevil watches the connection owner and removes its inhibitors
        # on disconnect, including if the frontend is terminated mid-request.
        self.set_desired(False)


def workspace_state(window, inhibitor):
    guests = []
    for row in window._guest_rows:
        name = row.get("NAME", "")
        if not valid_name(name):
            continue
        state = state_kind(row.get("STATE"))
        guests.append({"name": name, "state": state,
                       "display": bool(vnc_target(row.get("VNC", "")))})
    profiles = [row["PROFILE"] for row in window._profile_rows
                if valid_identifier(row.get("PROFILE", ""))]
    return {
        "version": 1, "ready": window._inventory_ready,
        "busy": window._mutation_pending(), "guests": guests, "profiles": profiles,
        "profile": window.profile_label.text(),
        "running": sum(guest["state"] == "running" for guest in guests),
        "inhibited": inhibitor.cookie is not None, "host_settings": os.access(HOST_SETTINGS, os.X_OK),
    }


@ClassInfo(**{"D-Bus Interface": SERVICE})
class WorkspaceAdaptor(QDBusAbstractAdaptor):
    StateChanged = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.bridge = parent

    @Slot(result=str)
    def GetState(self):
        return self.bridge.snapshot

    @Slot(str, str, result=bool)
    def Activate(self, action, value):
        return self.bridge.activate(action, value)


class SessionBridge(QObject):
    def __init__(self, window, bus):
        super().__init__(window)
        self.window = window
        self.bus = bus
        self.inhibitor = PowerInhibitor(bus, self)
        self.adaptor = WorkspaceAdaptor(self)
        self.snapshot = ""
        self.previous = None
        self.revision = 0
        self.inhibitor.changed.connect(self.publish)
        self.publish()

    def register(self):
        if not self.bus.registerObject(OBJECT, self, QDBusConnection.RegisterOption.ExportAdaptors):
            return False
        if not self.bus.registerService(SERVICE):
            self.bus.unregisterObject(OBJECT)
            return False
        return True

    def activate(self, action, value):
        if action == "tray" and not value:
            return True
        if action == "show" and value in ("", "guests", "profiles", "devices", "diagnostics", "performance"):
            QTimer.singleShot(0, lambda: self.window.show_page(value or "guests"))
        elif action == "host" and value in ("", "system", "network", "sound", "power") and os.access(HOST_SETTINGS, os.X_OK):
            QTimer.singleShot(0, lambda: self.window.open_host_settings(value or "system"))
        elif action == "profile" and valid_identifier(value):
            QTimer.singleShot(0, lambda: self.window.request_profile(value))
        elif action in ("open", "start", "stop", "restart") and valid_name(value):
            QTimer.singleShot(0, lambda: self.window.request_guest(value, action))
        else:
            return False
        return True

    def publish(self):
        state = workspace_state(self.window, self.inhibitor)
        active = any(guest["state"] in ACTIVE_GUESTS for guest in state["guests"])
        if state["ready"] or active or state["busy"]:
            self.inhibitor.set_desired(active or state["busy"])
        if state == self.previous:
            return
        self.previous = state
        self.revision += 1
        self.snapshot = json.dumps({"revision": self.revision, **state}, ensure_ascii=True)
        self.adaptor.StateChanged.emit(self.snapshot)

    def close(self):
        self.inhibitor.close()
        self.bus.unregisterService(SERVICE)
        self.bus.unregisterObject(OBJECT)


def send_activation(bus, action, value):
    response = bus.call(message(SERVICE, OBJECT, SERVICE, "Activate", action, value), QDBus.CallMode.Block, 2000)
    return response.type() == QDBusMessage.MessageType.ReplyMessage and response.arguments() == [True]
