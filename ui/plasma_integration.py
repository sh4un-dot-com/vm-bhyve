# SPDX-License-Identifier: BSD-2-Clause
"""Session-bus workspace integration and Plasma power inhibition."""

import json
import os

from PySide6.QtCore import ClassInfo, QObject, QTimer, Signal, Slot, QMetaObject, Qt, Q_ARG
from PySide6.QtDBus import (QDBus, QDBusAbstractAdaptor, QDBusConnection, QDBusMessage,
                          QDBusInterface, QDBusPendingCallWatcher, QDBusServiceWatcher)

from vm_bhyve_plasma import state_kind, valid_identifier, valid_name, vnc_target

SERVICE = "org.vm_bhyve.Plasma"
OBJECT = "/org/vm_bhyve/Plasma"
POWER = "org.freedesktop.PowerManagement.Inhibit"
POWER_PATH = "/org/freedesktop/PowerManagement/Inhibit"
NOTIFICATIONS = "org.freedesktop.Notifications"
NOTIFICATIONS_PATH = "/org/freedesktop/Notifications"
ACTIVE_GUESTS = {"running", "starting", "bootloader", "rebooting", "stopping", "orphaned", "locked"}
HOST_SETTINGS = "/usr/local/bin/desktop-settings"


def message(service, path, interface, method, *args):
    result = QDBusMessage.createMethodCall(service, path, interface, method)
    result.setArguments(list(args))
    return result


class PowerInhibitor(QObject):
    """Hold an idle-suspend inhibitor without interrupting screen locking."""

    changed = Signal()

    def __init__(self, bus, parent=None, *, notifications=False):
        super().__init__(parent)
        self.bus = bus
        self.service = NOTIFICATIONS if notifications else POWER
        self.path = NOTIFICATIONS_PATH if notifications else POWER_PATH
        self.unsigned = False
        self.desired = False
        self.cookie = None
        self.pending = None
        self.generation = 0
        self.owner = ""
        self.failed = False
        self.watcher = None
        if bus.isConnected():
            self.watcher = QDBusServiceWatcher(self.service, bus, parent=self)
            self.watcher.serviceOwnerChanged.connect(self.owner_changed)
            reply = bus.interface().serviceOwner(self.service)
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
        if not acquiring and self.unsigned:
            # Python int marshals as signed. Plasma requires a uint cookie.
            # Use the service's typed method and only release our own hold.
            proxy = QDBusInterface(owner, self.path, self.service, self.bus)
            proxy.setTimeout(1500)
            sent = proxy.isValid() and QMetaObject.invokeMethod(
                proxy, "UnInhibit", Qt.ConnectionType.DirectConnection, Q_ARG("uint", self.cookie))
            if generation == self.generation:
                self.failed = not sent or proxy.lastError().isValid()
                if not self.failed:
                    self.cookie = None
                self.changed.emit()
            return
        if not acquiring:
            request = message(owner, self.path, self.service, "UnInhibit", self.cookie)
        elif self.service == NOTIFICATIONS:
            request = message(owner, self.path, self.service, "Inhibit",
                              "vm-bhyve", "Quiet workspace notifications", {})
        else:
            request = message(owner, self.path, self.service, "Inhibit", "vm-bhyve",
                              "Virtual machines or workspace operations are active")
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
                    self.unsigned = pending.reply().signature() == "u"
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
        self.notifications = PowerInhibitor(bus, self, notifications=True)
        self.adaptor = WorkspaceAdaptor(self)
        self.snapshot = ""
        self.previous = None
        self.revision = 0
        self.closed = False
        self.inhibitor.changed.connect(self.publish)
        self.notifications.changed.connect(self.publish)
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
        elif (action == "profile" and valid_identifier(value) and self.window._inventory_ready
              and not self.window._mutation_pending()
              and any(row.get("PROFILE") == value for row in self.window._profile_rows)):
            QTimer.singleShot(0, lambda: self.window.request_profile(value))
        elif action in ("open", "start", "stop", "restart") and valid_name(value):
            QTimer.singleShot(0, lambda: self.window.request_guest(value, action))
        else:
            return False
        return True

    def publish(self):
        if self.closed:
            return
        state = workspace_state(self.window, self.inhibitor)
        active_name = getattr(self.window, "_active_profile", "")
        quiet = any(row.get("PROFILE") == active_name and row.get("QUIET") == "yes"
                    for row in self.window._profile_rows)
        self.notifications.set_desired(quiet)
        state["active_profile"] = active_name
        state["quiet"] = self.notifications.cookie is not None
        state["quiet_unavailable"] = quiet and (not self.notifications.owner or self.notifications.failed)
        if hasattr(self.window, "profile_effect"):
            self.window.profile_effect.setText(
                "Quiet mode unavailable. Check Plasma notifications." if state["quiet_unavailable"] else
                "Noncritical notifications are quiet." if state["quiet"] else
                "Requesting quiet notifications…" if quiet else "")
            self.window.profile_effect.setVisible(quiet or state["quiet"])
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
        self.closed = True
        self.notifications.close()
        self.inhibitor.close()
        self.bus.unregisterService(SERVICE)
        self.bus.unregisterObject(OBJECT)


def send_activation(bus, action, value):
    response = bus.call(message(SERVICE, OBJECT, SERVICE, "Activate", action, value), QDBus.CallMode.Block, 2000)
    return response.type() == QDBusMessage.MessageType.ReplyMessage and response.arguments() == [True]
