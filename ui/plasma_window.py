# SPDX-License-Identifier: BSD-2-Clause
# SPDX-FileCopyrightText: 2026 vm-bhyve contributors
"""Plasma window, system menu target, and system tray icon."""

import argparse
import codecs
import grp
import html
import json
import os
import platform
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt, QProcess, QSettings, QTemporaryDir, QTimer
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QIcon,
    QKeySequence,
    QPainter,
    QPalette,
    QPixmap,
    QShortcut,
    QTextCursor,
)
from PySide6.QtDBus import QDBusConnection
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QSpinBox,
    QStackedWidget,
    QStatusBar,
    QStyle,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from vm_bhyve_plasma import (
    STREAM_PRESETS,
    audio_environment,
    balloon_pressure,
    compare_metrics,
    moonlight_options,
    telemetry_rows,
    columns_for,
    command_argv,
    guest_actions,
    guest_addresses,
    forwarded_endpoint,
    interactive_argv,
    parse_table,
    row_visible,
    remote_url,
    state_kind,
    valid_name,
    valid_identifier,
    valid_snap,
    vnc_target,
    native_view_argv,
)

from plasma_integration import HOST_SETTINGS, SERVICE, SessionBridge, send_activation

def host_name():
    try:
        return platform.freedesktop_os_release().get("NAME") or platform.system()
    except (AttributeError, OSError):
        return platform.system()


ABOUT_HTML = f"""
<h2>vm-bhyve on {html.escape(host_name())}</h2>
<p>Manage bhyve guests, workspace profiles, and
service jails from your KDE desktop.</p>
<p>Use <b>Diagnostics</b> to inspect host readiness and the
<b>Catalog</b> to install operating systems or deploy verified cloud
images with SSH keys. The catalog supports resource sizing, automatic
storage placement, and SLIRP NAT on compatible hosts.</p>
<p><b>Devices</b> discovers GPU and USB controller groups.
<b>Profiles</b> previews guest, jail, and PCI ownership changes before
applying a workspace. The gaming display uses the GPU's own outputs
or Sunshine and Moonlight. Validate passthrough, GPU resets, and guest
drivers on your hardware.</p>
<p><b>Snapshots</b> manages ZFS restore points, linked clones, retention,
and SSH backups. <b>Performance</b> provides hardware-aware CPU plans,
live metrics, benchmarks, network and storage tests, and streaming
preferences.</p>
<p>The Guests page opens serial consoles, graphical installers, and
guest-side connections, and exports Ansible inventory. The system tray
monitors guest state and reports operation results. Administrative
actions use the session's Polkit authentication helper.</p>
<p>For command usage and configuration, see <tt>man vm</tt> and
<tt>vm help</tt>. The source repository contains setup, networking,
provisioning, profile, storage, performance, and automation guides.</p>
<p>Based on the original vm-bhyve project by Matt Churchyard and
its FreeBSD contributors. BSD-2-Clause licensed.</p>
"""

# Light text, then dark text. Chosen so a Running row stays readable on
# Breeze and on Breeze Dark without painting the whole row.
STATE_COLORS = {
    "running": ("#1a7f37", "#3fb950"),
    "stopped": ("#57606a", "#8b949e"),
    "suspended": ("#9a6700", "#d4a72c"),
    "locked": ("#cf222e", "#ff7b72"),
    "stale": ("#cf222e", "#ff7b72"),
    "orphaned": ("#cf222e", "#ff7b72"),
    "starting": ("#9a6700", "#d4a72c"),
    "bootloader": ("#9a6700", "#d4a72c"),
    "rebooting": ("#9a6700", "#d4a72c"),
    "stopping": ("#9a6700", "#d4a72c"),
    "other": ("#57606a", "#8b949e"),
}

GUEST_COLUMNS = [
    "NAME",
    "STATE",
    "IP",
    "DATASTORE",
    "LOADER",
    "CPU",
    "MEMORY",
    "VNC",
    "AUTO",
    "%CPU",
    "RSZ",
    "UPTIME",
    "TAGS",
    "ZFS",
    "SUSPEND",
]
PROFILE_COLUMNS = ["PROFILE", "STATE", "NOTIFICATIONS", "GUESTS", "JAILS", "DESCRIPTION"]
CATALOG_COLUMNS = ["NAME", "TEMPLATE", "DISK", "CPU", "MEMORY", "KIND", "ARCH", "CONSOLE", "DESCRIPTION"]
DEVICE_COLUMNS = ["DEVICE", "BSF", "PPT", "GROUP", "OWNER", "DESCRIPTION"]
GROUP_COLUMNS = ["GROUP", "MEMBERS"]
SNAPSHOT_COLUMNS = ["SNAPSHOT", "CREATED", "USED", "REFERENCED", "CLONES", "HOLDS", "KEEP"]
JAIL_COLUMNS = ["NAME", "STATE", "BACKEND", "JID", "IPV4", "IPV6", "PATH"]
DOCTOR_COLUMNS = ["CHECK", "STATUS", "DETAILS"]
PERF_COLUMNS = ["METRIC", "VALUE", "UNIT", "SOURCE"]
PAGE_TITLES = ["Guests", "Profiles", "Catalog", "Devices", "Snapshots", "Jails", "Diagnostics", "Performance", "About"]
QUICK_PROFILES = ["desktop", "work", "dev", "gaming", "clean"]


def app_icon():
    themed = QIcon.fromTheme("vm-bhyve")
    if not themed.isNull():
        return themed
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#1b4f72"))
    painter.drawRoundedRect(4, 4, 56, 56, 12, 12)
    painter.setPen(QColor("#f0c674"))
    font = QFont()
    font.setBold(True)
    font.setPixelSize(22)
    painter.setFont(font)
    painter.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, "vm")
    painter.end()
    return QIcon(pix)


def themed_icon(widget, name, fallback):
    icon = QIcon.fromTheme(name)
    if icon.isNull():
        icon = widget.style().standardIcon(fallback)
    return icon


def fill_table(table, rows, columns, select_column=None, select_value=None):
    # Preserve row objects, selection and scroll position during polling.
    # QTableWidget can resort rows after changes, so address them by key.
    columns = list(columns)
    values = [tuple(row.get(key, "") for key in columns) for row in rows]
    fingerprint = (tuple(columns), tuple(values))
    if getattr(table, "_vm_fingerprint", None) == fingerprint:
        return False
    old_columns = [table.horizontalHeaderItem(i).text() if table.horizontalHeaderItem(i) else ""
                   for i in range(table.columnCount())]
    same_schema = old_columns == columns
    key = select_column or (columns[0] if columns else None)
    key_column = columns.index(key) if key in columns else None
    keyed = key_column is not None and len({row[key_column] for row in values}) == len(values)
    table.blockSignals(True)
    table.setUpdatesEnabled(False)
    table.setSortingEnabled(False)
    try:
        if not same_schema:
            table.clear()
            table.setColumnCount(len(columns))
            table.setHorizontalHeaderLabels(columns)
            table.setRowCount(0)
        if keyed:
            wanted = {row[key_column] for row in values}
            seen = set()
            for index in reversed(range(table.rowCount())):
                cell = table.item(index, key_column)
                if cell is None or cell.text() not in wanted or cell.text() in seen:
                    table.removeRow(index)
                else:
                    seen.add(cell.text())
            positions = {table.item(index, key_column).text(): index for index in range(table.rowCount())}
            for row in values:
                index = positions.get(row[key_column])
                if index is None:
                    index = table.rowCount()
                    table.insertRow(index)
                for col, value in enumerate(row):
                    _update_cell(table, index, col, value)
        else:
            table.setRowCount(len(values))
            for index, row in enumerate(values):
                for col, value in enumerate(row):
                    _update_cell(table, index, col, value)
        if not same_schema:
            header = table.horizontalHeader()
            header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
            if columns:
                header.setSectionResizeMode(len(columns) - 1, QHeaderView.ResizeMode.Stretch)
        table.setSortingEnabled(True)
        if select_column and select_value and select_column in columns:
            index = columns.index(select_column)
            for row in range(table.rowCount()):
                if table.item(row, index).text() == select_value:
                    table.selectRow(row)
                    break
    finally:
        table.setUpdatesEnabled(True)
        table.blockSignals(False)
    table._vm_fingerprint = fingerprint
    return True


def _update_cell(table, row, column, value):
    item = table.item(row, column)
    if item is None:
        item = QTableWidgetItem(value)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        table.setItem(row, column, item)
    elif item.text() != value:
        item.setText(value)

def selected_text(table, column):
    row = table.currentRow()
    if row < 0 or table.isRowHidden(row) or not any(index.row() == row for index in table.selectionModel().selectedRows()):
        return ""
    headers = []
    for index in range(table.columnCount()):
        item = table.horizontalHeaderItem(index)
        headers.append(item.text() if item else "")
    if column not in headers:
        return ""
    cell = table.item(row, headers.index(column))
    return cell.text().strip() if cell else ""


def _ignore_args(slot):
    """Qt clicked/triggered signals pass a bool. The slots do not take one."""

    def run(*_args, **_kwargs):
        return slot()

    return run


def filter_table(table, query):
    for row in range(table.rowCount()):
        values = []
        for column in range(table.columnCount()):
            item = table.item(row, column)
            values.append(item.text() if item else "")
        table.setRowHidden(row, not row_visible(values, query))
    if table.currentRow() >= 0 and table.isRowHidden(table.currentRow()):
        table.clearSelection()
        table.setCurrentCell(-1, -1)


@dataclass
class Command:
    argv: list
    after: object = None
    key: str = ""
    mutation: bool = False
    quiet: bool = False


def automatic_reads():
    mode = os.environ.get("VM_PLASMA_ELEVATE", "auto")
    if mode in ("none", "doas") or os.geteuid() == 0:
        return True
    try:
        return grp.getgrnam("wheel").gr_gid in {os.getgid(), *os.getgroups()}
    except KeyError:
        return False


class MainWindow(QMainWindow):
    def __init__(self, initial_refresh=True):
        super().__init__()
        self.setWindowTitle("vm-bhyve")
        self.setWindowIcon(app_icon())
        self.resize(1120, 740)
        self.setMinimumSize(860, 560)
        self._proc = QProcess(self)
        self._stdout = bytearray()
        self._stderr = bytearray()
        self._busy = False
        self._job = None
        self._queue = []
        self._completing = False
        self._current = ""
        self._last_status = "Ready"
        self._auto_poll = automatic_reads()
        self._poll_allowed = self._auto_poll
        self._needs_initial_refresh = not initial_refresh
        self._mutation_controls = []
        self._last_catalog_name = ""
        self._device_mode = "list"
        self._controls = {}
        self._guest_rows = []
        self._inventory_ready = False
        self.session_bridge = None
        self._profile_rows = []
        self._profile_needs_review = ""
        self._limits = {}
        self._catalog_rows = []
        self._datastore_rows = []
        self._switch_rows = []
        self._provision_selection = ""
        self._pending_consoles = {}
        self._console_timer = QTimer(self)
        self._console_timer.setInterval(1000)
        self._console_timer.timeout.connect(self._await_consoles)
        self._stream_settings = QSettings("vm-bhyve", "Plasma")
        self._moonlight_help = {}
        self._ssh_controls = None
        self._watch_proc = QProcess(self)
        self._watch_buffer = bytearray()
        self._watch_args = []
        self._watch_failed = False
        self._watch_replacing = False
        self._watch_received = False
        self._watch_proc.readyReadStandardOutput.connect(self._read_watch)
        self._watch_proc.readyReadStandardError.connect(lambda: self._watch_proc.readAllStandardError())
        self._watch_proc.finished.connect(self._watch_finished)
        self._watch_proc.errorOccurred.connect(self._watch_error)
        QApplication.instance().aboutToQuit.connect(self._stop_watch)
        self._metrics_proc = QProcess(self)
        self._metrics_proc.finished.connect(self._metrics_finished)
        self._metrics_proc.errorOccurred.connect(self._metrics_error)
        self._guest_states = None
        self._jail_states = None
        self._proc.readyReadStandardOutput.connect(self._read_out)
        self._proc.readyReadStandardError.connect(self._read_err)
        self._proc.finished.connect(self._finished)
        self._proc.errorOccurred.connect(self._failed)

        self._detail_timer = QTimer(self)
        self._detail_timer.setSingleShot(True)
        self._detail_timer.setInterval(250)
        self._detail_timer.timeout.connect(self._selection_detail)

        self.guests = self._table()
        self.profiles = self._table()
        self.catalog = self._table()
        self.devices = self._table()
        self.snapshots = self._table()
        self.jails = self._table()
        self.diagnostics = self._table()
        self.performance = self._table()
        self.guest_name = QLineEdit()
        self.guest_name.setPlaceholderText("guest name, or leave blank to use the catalog name")
        self._active_profile = ""
        self.profile_label = QPushButton("Choose profile…")
        self.profile_label.setToolTip("Preview and switch workspace profiles")
        self.profile_label.setAccessibleName("Choose workspace profile")
        self.profile_label.setMenu(QMenu(self.profile_label))
        self.profile_label.menu().aboutToShow.connect(
            lambda: self._populate_profiles(self.profile_label.menu()))
        self.page_title = QLabel("Guests")
        title_font = self.font()
        title_font.setPointSize(title_font.pointSize() + 6)
        title_font.setBold(True)
        self.page_title.setFont(title_font)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter this page")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_search)
        self.detail_title = QLabel("Details")
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("Select a guest or a profile.")
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(400)
        self.log.setPlaceholderText("vm output lands here.")
        mono = QFont("DejaVu Sans Mono")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSize(max(9, self.font().pointSize() - 1))
        self.detail.setFont(mono)
        self.log.setFont(mono)

        self._make_guest_actions()
        self.stack = QStackedWidget()
        self.stack.addWidget(self._guests_tab())
        self.stack.addWidget(self._profiles_tab())
        self.stack.addWidget(self._catalog_tab())
        self.stack.addWidget(self._devices_tab())
        self.stack.addWidget(self._snapshots_tab())
        self.stack.addWidget(self._jails_tab())
        self.stack.addWidget(self._diagnostics_tab())
        self.stack.addWidget(self._performance_tab())
        self.stack.addWidget(self._about_tab())

        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setFixedWidth(176)
        self.nav.setIconSize(QSize(22, 22))
        self.nav.setSpacing(4)
        self.nav.setFrameShape(QFrame.Shape.NoFrame)
        nav_items = (
            ("Guests", "computer", QStyle.StandardPixmap.SP_ComputerIcon),
            ("Profiles", "preferences-system", QStyle.StandardPixmap.SP_FileDialogListView),
            ("Catalog", "system-software-install", QStyle.StandardPixmap.SP_DriveCDIcon),
            ("Devices", "cpu", QStyle.StandardPixmap.SP_DriveHDIcon),
            ("Snapshots", "document-save", QStyle.StandardPixmap.SP_DriveHDIcon),
            ("Jails", "network-server", QStyle.StandardPixmap.SP_ComputerIcon),
            ("Diagnostics", "dialog-information", QStyle.StandardPixmap.SP_MessageBoxInformation),
            ("Performance", "utilities-system-monitor", QStyle.StandardPixmap.SP_ComputerIcon),
            ("About", "help-about", QStyle.StandardPixmap.SP_MessageBoxInformation),
        )
        for label, icon_name, fallback in nav_items:
            self.nav.addItem(QListWidgetItem(themed_icon(self, icon_name, fallback), label))
        self.nav.currentRowChanged.connect(self._page_changed)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(16, 16, 16, 12)
        content_layout.setSpacing(10)
        header = QHBoxLayout()
        header.addWidget(self.page_title)
        header.addStretch(1)
        header.addWidget(self.profile_label)
        content_layout.addLayout(header)
        content_layout.addWidget(self.search)
        content_layout.addWidget(self.stack, 1)
        content_layout.addWidget(self._detail_pane())

        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        root_layout.addWidget(self.nav)
        rule = QFrame()
        rule.setFrameShape(QFrame.Shape.VLine)
        rule.setFrameShadow(QFrame.Shadow.Sunken)
        root_layout.addWidget(rule)
        root_layout.addWidget(content, 1)
        self.setCentralWidget(root)

        status = QStatusBar()
        self.setStatusBar(status)
        self._summary = QLabel("0 running · 0 guests")
        self._summary.setContentsMargins(8, 0, 16, 0)
        self._status = QLabel("Ready")
        status.addWidget(self._summary)
        status.addWidget(self._status, 1)
        auth = QPushButton("Authorize")
        auth.setToolTip("Authenticate using the desktop session’s authorization agent")
        auth.clicked.connect(_ignore_args(self.authorize))
        status.addPermanentWidget(auth)

        self._build_tray()
        self._paint_profile_chip()
        QShortcut(QKeySequence("F5"), self, self.refresh_current)
        QShortcut(QKeySequence("Ctrl+F"), self, self.search.setFocus)
        self.guests.itemSelectionChanged.connect(self._row_selected)
        self.guests.itemDoubleClicked.connect(lambda _item: self.info_guest())
        self.guests.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.guests.customContextMenuRequested.connect(self._guest_menu)
        self.profiles.itemSelectionChanged.connect(self._row_selected)
        self.catalog.itemSelectionChanged.connect(self._catalog_picked)
        self.snapshots.itemSelectionChanged.connect(self._sync_guest_actions)
        self.jails.itemSelectionChanged.connect(self._sync_guest_actions)
        self._sync_guest_actions()
        self.nav.setCurrentRow(0)
        if initial_refresh:
            self.refresh_all()
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(5000)
        self._poll_timer.timeout.connect(self._poll)
        self._poll_timer.start()
        self._metrics_timer = QTimer(self)
        self._metrics_timer.setInterval(3000)
        self._metrics_timer.timeout.connect(self._poll_metrics)
        self._metrics_timer.start()

    def _table(self):
        table = QTableWidget()
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setAlternatingRowColors(True)
        table.setShowGrid(False)
        table.setWordWrap(False)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(30)
        table.setSortingEnabled(True)
        return table

    def _row(self, *buttons):
        bar = QHBoxLayout()
        bar.setSpacing(8)
        for button in buttons:
            bar.addWidget(button)
        bar.addStretch(1)
        return bar

    def _button(self, label, slot, mutation=False):
        button = QPushButton(label)
        button.clicked.connect(_ignore_args(slot))
        if mutation:
            self._mutation_controls.append(button)
        return button

    def _make_guest_actions(self):
        specs = (
            ("start", "Start", self.start_guest),
            ("stop", "Stop", self.stop_guest),
            ("restart", "Restart", self.restart_guest),
            ("suspend", "Suspend", self.suspend_guest),
            ("console", "Serial", self.console_guest),
            ("display", "Display", self.display_guest),
            ("desktop_config", "Native display settings", self.configure_native_display),
            ("balloon_control", "Live memory balloon", self.control_guest_balloon),
            ("agent_info", "Guest agent information", self.guest_agent_info),
            ("ssh", "SSH", lambda: self.connect_guest("ssh")),
            ("rdp", "Remote desktop (RDP)", lambda: self.connect_guest("rdp")),
            ("guest_vnc", "Guest VNC", lambda: self.connect_guest("vnc")),
            ("stream", "Stream with Moonlight", lambda: self.connect_guest("stream")),
            ("pair", "Pair Moonlight", lambda: self.connect_guest("pair")),
            ("info", "Info", self.info_guest),
            ("tor", "Tor routing", self.configure_tor),
            ("snapshot", "Snapshot", self.snapshot_guest),
            ("reset", "Reset", self.reset_guest),
            ("poweroff", "Power off", self.poweroff_guest),
            ("rollback", "Rollback", self.rollback_guest),
            ("destroy", "Destroy", self.destroy_guest),
        )
        tips = {
            "start": "Start the guest in the background",
            "stop": "Graceful guest shutdown using the guest agent or ACPI",
            "restart": "Stop the guest, then start it",
            "suspend": "Save the guest state",
            "console": "Open the guest serial console in a terminal",
            "display": "Open the integrated native display or the configured VNC viewer",
            "desktop_config": "Configure native console, GPU capture, virtual graphics, memory balloon and guest agent",
            "agent_info": "Read the operating system, guest vCPUs and network addresses via the agent",
            "balloon_control": "Inspect guest memory pressure and reclaimed pages or change the balloon target",
            "ssh": "Open an SSH session using the guest's discovered address",
            "rdp": "Connect to the guest's remote desktop with KRDC",
            "guest_vnc": "Connect to a VNC server inside the guest",
            "stream": "Stream a Sunshine application with Moonlight",
            "pair": "Pair Moonlight with the guest's Sunshine server",
            "info": "Show vm info for the guest",
            "tor": "Route the stopped guest through the host Tor transparent proxy",
            "snapshot": "ZFS snapshot. A running guest is snapshotted with -f",
            "reset": "Force reset the guest",
            "poweroff": "Force power off, including a guest stuck in the bootloader",
            "rollback": "Restore a ZFS snapshot. The guest must be stopped",
            "destroy": "Delete the guest and its disks",
        }
        for key, label, slot in specs:
            action = QAction(label, self)
            action.setToolTip(tips[key])
            action.triggered.connect(_ignore_args(slot))
            self._controls[key] = {"action": action, "button": None}

    def _guest_button(self, key):
        action = self._controls[key]["action"]
        button = self._button(action.text(), action.trigger)
        button.setToolTip(action.toolTip())
        self._controls[key]["button"] = button
        return button

    def _guests_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        self.runtime = QPushButton("Runtime")
        self.runtime.setCheckable(True)
        self.runtime.setToolTip("vm list -v adds CPU, resident size, and uptime")
        self.runtime.clicked.connect(_ignore_args(self.refresh_guests))
        self.more = QToolButton()
        self.more.setText("More")
        self.more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        more_menu = QMenu(self.more)
        for key in ("desktop_config", "tor", "balloon_control", "agent_info", "reset", "poweroff", "rollback", "destroy"):
            more_menu.addAction(self._controls[key]["action"])
        self.more.setMenu(more_menu)
        self.connect_menu = QToolButton()
        self.connect_menu.setText("Connect")
        self.connect_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        connections = QMenu(self.connect_menu)
        for key in ("ssh", "rdp", "guest_vnc", "pair", "stream"):
            connections.addAction(self._controls[key]["action"])
        connections.addSeparator()
        connections.addAction("Streaming settings", lambda: self.configure_stream(self._need_guest()))
        self.connect_menu.setMenu(connections)
        more_menu.addSeparator()
        more_menu.addAction("Export Ansible inventory", self.export_inventory)
        if os.access(HOST_SETTINGS, os.X_OK):
            more_menu.addAction("Workstation Settings", self.open_host_settings)
        if os.access("/usr/local/sbin/desktopctl", os.X_OK):
            more_menu.addAction("Suspend host", lambda: self.host_power("sleep"))
            more_menu.addAction("Hibernate host", lambda: self.host_power("hibernate"))
        layout.addLayout(
            self._row(
                self._button("Refresh", self.refresh_guests),
                self.runtime,
                self._guest_button("start"),
                self._guest_button("stop"),
                self._guest_button("restart"),
                self._guest_button("suspend"),
                self._guest_button("console"),
                self._guest_button("display"),
                self.connect_menu,
                self._guest_button("info"),
                self._guest_button("snapshot"),
                self.more,
            )
        )
        layout.addWidget(self.guests, 1)
        return page

    def _profiles_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        note = QLabel("Select a profile to edit its rules. Preview checks the current host before you switch.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.quick_row = QHBoxLayout()
        self.quick_row.setSpacing(8)
        layout.addLayout(self.quick_row)
        self.profile_summary = QLabel("Loading workspace settings…")
        self.profile_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.profile_summary.setWordWrap(True)
        layout.addWidget(self.profile_summary)
        self.profile_effect = QLabel()
        self.profile_effect.hide()
        layout.addWidget(self.profile_effect)
        self.profile_feedback = QLabel()
        self.profile_feedback.setTextFormat(Qt.TextFormat.PlainText)
        self.profile_feedback.setWordWrap(True)
        self.profile_feedback.hide()
        layout.addWidget(self.profile_feedback)
        self.profile_buttons = [
            self._button("Edit…", self.edit_profile, mutation=True),
            self._button("Show", self.show_profile),
            self._button("Check", self.check_profile),
            self._button("Preview", self.plan_profile),
            self._button("Apply", self.apply_profile, mutation=True),
        ]
        layout.addLayout(self._row(self._button("Refresh", self.refresh_profiles), *self.profile_buttons))
        layout.addWidget(self.profiles, 1)
        return page

    def _catalog_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(
            self._row(
                self._button("Refresh", self.refresh_catalog),
                self._button("Show", self.show_os),
                self._button("Versions", self.show_versions),
                self._button("Fetch", self.fetch_os, mutation=True),
                self._button("Install", self.install_os, mutation=True),
                self._button("Deploy cloud VM", self.deploy_os, mutation=True),
            )
        )
        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("Guest name"))
        name_row.addWidget(self.guest_name, 1)
        layout.addLayout(name_row)
        layout.addWidget(self.catalog, 1)
        return page

    def _devices_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        note = QLabel(
            "Ownership is exclusive. The low-latency path is a whole USB "
            "controller in the gaming profile. Reset runs only when "
            "pci-quirks.conf says yes for that device."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        self.dev_list_btn = QPushButton("Devices")
        self.dev_list_btn.setCheckable(True)
        self.dev_list_btn.setChecked(True)
        self.dev_groups_btn = QPushButton("IOMMU groups")
        self.dev_groups_btn.setCheckable(True)
        self.dev_list_btn.clicked.connect(
            lambda _checked=False: self._set_device_mode("list")
        )
        self.dev_groups_btn.clicked.connect(
            lambda _checked=False: self._set_device_mode("groups")
        )
        layout.addLayout(
            self._row(
                self._button("Refresh", self.refresh_devices),
                self.dev_list_btn,
                self.dev_groups_btn,
                self._button("GPU wizard", self.gpu_wizard),
            )
        )
        layout.addWidget(self.devices, 1)
        return page

    def _snapshots_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        self.snapshot_create = self._button("Create", self.create_snapshot, mutation=True)
        self.snapshot_restore = self._button("Restore", self.restore_snapshot, mutation=True)
        self.snapshot_clone = self._button("Linked clone", self.clone_snapshot, mutation=True)
        self.snapshot_delete = self._button("Delete", self.delete_snapshot, mutation=True)
        self.snapshot_backup = self._button("Back up", self.backup_snapshot, mutation=True)
        layout.addLayout(self._row(self._button("Refresh", self.refresh_snapshots), self.snapshot_create,
                                   self.snapshot_restore, self.snapshot_clone, self.snapshot_delete, self.snapshot_backup))
        layout.addLayout(self._row(self._button("Automatic snapshot", self.automatic_snapshot, mutation=True),
                                   self._button("Retention policy", self.retention_policy, mutation=True),
                                   self._button("Prune preview", self.prune_snapshots)))
        layout.addWidget(self.snapshots, 1)
        return page

    def _jails_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        self.jail_buttons = {}
        buttons = [self._button("Refresh", self.refresh_jails)]
        for action in ("start", "stop", "restart", "console", "info"):
            button = self._button(action.capitalize(), lambda name=action: self.jail_action(name),
                                  mutation=action in ("start", "stop", "restart"))
            self.jail_buttons[action] = button
            buttons.append(button)
        self.jail_buttons["limits"] = self._button("Resource limits", self.jail_limits, mutation=True)
        buttons.append(self.jail_buttons["limits"])
        layout.addLayout(self._row(*buttons))
        layout.addWidget(self.jails, 1)
        return page

    def _diagnostics_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self._row(self._button("Run host diagnostics", self.refresh_diagnostics)))
        layout.addWidget(self.diagnostics, 1)
        return page

    def _performance_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        self.perf_guest = QComboBox()
        self.perf_guest.addItem("Host (all)")
        self.perf_profile = QComboBox()
        self.perf_live = QCheckBox("Live metrics")
        self.perf_live.toggled.connect(lambda enabled: self._poll_metrics() if enabled else None)
        layout.addLayout(self._row(
            QLabel("Guest"), self.perf_guest,
            self._button("Sample", self.refresh_performance), self.perf_live,
            self._button("Benchmark", self.benchmark_guest, mutation=True),
            self._button("Compare", self.compare_benchmarks),
        ))
        layout.addLayout(self._row(
            QLabel("Profile"), self.perf_profile,
            self._button("Plan tuning", lambda: self.performance_plan(False)),
            self._button("Save tuning", lambda: self.performance_plan(True), mutation=True),
            self._button("Host audit", self.performance_audit),
        ))
        tools = QToolButton()
        tools.setText("Tests and integrations")
        tools.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(tools)
        menu.addAction("Network test", self.performance_network)
        menu.addAction("Storage benchmark (fio)", self.performance_disk)
        menu.addAction("ZFS cloud bases", lambda: self._performance_command(["bases", "-J"]))
        menu.addAction("Virtio network configuration", self.configure_nic)
        menu.addAction("Create isolated VALE switch", self.create_vale_switch)
        menu.addAction("Moonlight settings", lambda: self.configure_stream(self.performance_guest_name()))
        menu.addAction("PipeWire diagnostics", self.audio_diagnostics)
        menu.addAction("Import guest telemetry", lambda: self.import_telemetry(False))
        menu.addAction("Compare guest captures", lambda: self.import_telemetry(True))
        tools.setMenu(menu)
        layout.addLayout(self._row(self._button("Storage", self.performance_storage),
                                   self._button("Set storage tier", self.storage_tier, mutation=True), tools))
        layout.addWidget(self.performance, 1)
        return page

    @staticmethod
    def _update_choices(combo, choices):
        old = combo.currentText()
        if [combo.itemText(i) for i in range(combo.count())] == choices:
            return
        combo.blockSignals(True)
        combo.clear()
        combo.addItems(choices)
        if old in choices:
            combo.setCurrentText(old)
        combo.blockSignals(False)

    def performance_guest_name(self):
        name = self.perf_guest.currentText()
        return name if valid_name(name) else ""

    def _require_performance_guest(self):
        name = self.performance_guest_name()
        if not name:
            self._status.setText("Select a guest on the Performance page")
        return name

    def _performance_rows(self, rows):
        if rows and not {"METRIC", "VALUE"}.issubset(rows[0]):
            columns = list(rows[0])
        else:
            columns = columns_for(rows, PERF_COLUMNS)
        self._fill(self.performance, rows, columns)

    def _performance_result(self, out):
        self._performance_rows(parse_table(out))

    def _performance_command(self, args, after=None, *, mutation=False):
        self.perf_live.setChecked(False)
        self._run(command_argv(["perf", *args]), after or self._performance_result, mutation=mutation)

    def performance_audit(self):
        self._performance_command(["audit", "-J"])

    def refresh_performance(self):
        name = self.performance_guest_name()
        self._performance_command(["sample", "-J", *([name] if name else [])])

    def performance_plan(self, apply):
        name = self.perf_profile.currentText()
        if not valid_identifier(name):
            self._status.setText("Select a workspace profile")
            return

        def preview(out):
            rows = parse_table(out)
            self._performance_rows(rows)
            if not apply:
                return
            blocked = [row.get("DETAILS", "") for row in rows if row.get("STATUS") == "Blocked"]
            if blocked:
                self._show_detail("Cannot save tuning", "\n".join(blocked))
                return
            if not rows or not any(row.get("STATUS") == "Configure" for row in rows):
                self._show_detail("Performance settings", "This plan has no guest settings to save.")
                return
            body = "\n".join(f"{row['TARGET']}  {row['SETTING']} = {row['VALUE']}" for row in rows)
            body += "\n\nSettings take effect when guests next start from a powered-off state."
            if self._review(f"Save tuning for {name}", body, "Save settings"):
                self._performance_command(["apply", name], lambda out: self._show_detail("Performance settings", out), mutation=True)

        self._performance_command(["plan", "-J", name], preview)

    def benchmark_guest(self):
        name = self._require_performance_guest()
        if not name:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Benchmark {name}")
        layout = QVBoxLayout(dialog)
        note = QLabel("Run the workload you want to measure inside the guest. The benchmark records host and VM metrics while it runs.")
        note.setWordWrap(True)
        layout.addWidget(note)
        form = QFormLayout()
        label = QComboBox()
        label.setEditable(True)
        label.addItems(["baseline", "latest"])
        count = QSpinBox()
        count.setRange(1, 60)
        count.setValue(10)
        form.addRow("Report name", label)
        form.addRow("One-second samples", count)
        layout.addLayout(form)
        self._dialog_buttons(dialog, layout)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        report = label.currentText().strip()
        if not valid_identifier(report) or len(report) > 60:
            self._status.setText("Invalid report name")
            return
        self._performance_command(["benchmark", "-J", "-n", str(count.value()), "-s", report, name], mutation=True)

    def compare_benchmarks(self):
        name = self._require_performance_guest()
        if not name:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Compare {name} benchmarks")
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        before, after = QLineEdit("baseline"), QLineEdit("latest")
        form.addRow("Before", before)
        form.addRow("After", after)
        layout.addLayout(form)
        self._dialog_buttons(dialog, layout)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        labels = [before.text().strip(), after.text().strip()]
        if not all(valid_identifier(label) and len(label) <= 60 for label in labels):
            self._status.setText("Invalid report label")
            return
        self._performance_command(["compare", "-J", name, *labels])

    def performance_network(self):
        name = self._require_performance_guest()
        if not name:
            return
        choices = ["Latency and packet loss", "Throughput to guest (iperf3)",
                   "Throughput from guest (iperf3)", "Tailscale connection path"]
        choice, ok = QInputDialog.getItem(self, "Network test", "Test", choices, 0, False)
        if not ok:
            return
        if choice == choices[3]:
            tailscale = shutil.which("tailscale")
            row = next((row for row in self._guest_rows if row.get("NAME") == name), {})
            addresses = guest_addresses(row.get("IP", ""))
            if not tailscale or not addresses:
                self._status.setText("Tailscale and a guest address are required")
                return
            self._run([tailscale, "ping", "--c", "3", "--timeout=3s", addresses[0]],
                      lambda out: self._show_detail("Tailscale connection path", out))
            return
        args = ["network", "-J"]
        if choice != choices[0]:
            args.append("-b")
            if choice == choices[2]:
                args.append("-r")
            self._show_detail("Network throughput", "Run iperf3 -s inside the guest. The test transfers data for five seconds.")
            self._performance_command([*args, name], self._iperf_result)
        else:
            self._performance_command([*args, name])

    def configure_tor(self):
        name = self._need_guest()
        if not name:
            return
        if self._guest_state(name) != "stopped":
            self._status.setText("Power off the guest before changing Tor routing")
            return
        choices = ("Route through Tor", "Remove Tor routing")
        choice, ok = QInputDialog.getItem(self, f"Tor routing — {name}", "Action", list(choices), 0, False)
        if not ok:
            return
        enable = choice == choices[0]
        if enable:
            message = (
                f"Route guest {name} through Tor?\n\n"
                "All of the guest's NICs will be moved to the isolated torvms switch with gateway 172.31.253.1. "
                "There is no DHCP on this switch: configure a static address in 172.31.253.0/24, "
                "gateway 172.31.253.1 and DNS 172.31.253.1 inside the guest. "
                "The guest loses direct LAN and internet access and must stay powered off while routing is changed."
            )
        else:
            message = (
                f"Remove Tor routing from guest {name}?\n\n"
                "All NICs will be restored to their previous switches and the guest will regain direct network access. "
                "The guest must be powered off while routing is changed; remove any static torvms addressing from it before starting."
            )
        if not self._confirm("Tor routing", message):
            return
        self._run(command_argv(["tor-vm", name, "enable" if enable else "disable"]), mutation=True)

    def configure_nic(self):
        name = self._require_performance_guest()
        if not name:
            return
        if self._guest_state(name) != "stopped":
            self._status.setText("Power off the guest before changing network hardware")
            return

        def choose(out):
            rows = parse_table(out)
            self._performance_rows(rows)
            if any(row.get("SWITCH") == "torvms" for row in rows):
                self._status.setText("This guest is routed through Tor. Remove Tor routing before editing its network hardware")
                return
            dialog = QDialog(self)
            dialog.setWindowTitle(f"Virtual network — {name}")
            layout = QVBoxLayout(dialog)
            form = QFormLayout()
            nic = QComboBox()
            nic.addItem("Add a secondary NIC", "add")
            for row in rows:
                nic.addItem(f"NIC {row['INDEX']} ({row['MODEL']})", row["INDEX"])
            model = QComboBox()
            model.addItems(["virtio-net", "e1000"])
            backend = QComboBox()
            backend.addItem("Virtual switch", "tap")
            backend.addItem("SLIRP — NAT and DHCP", "slirp")
            if self._limits.get("SLIRP") == "No":
                backend.model().item(1).setEnabled(False)
                backend.setToolTip(self._limits.get("SLIRP_DETAILS", "SLIRP unavailable"))
            switch = QComboBox()
            switch.setEditable(True)
            switches = [row["NAME"] for row in self._switch_rows if row["NAME"] != "torvms"]
            switch.addItems(list(dict.fromkeys(["public", *switches])))
            forwards = QLineEdit()
            forwards.setPlaceholderText("tcp:127.0.0.1:2222-:22")
            forwards.setEnabled(False)
            mtu = QLineEdit()
            mtu.setPlaceholderText("Default, or match the switch MTU")
            for label, widget in (("Adapter", nic), ("Model", model), ("Backend", backend), ("Switch", switch),
                                  ("Port forwarding", forwards), ("Guest MTU", mtu)):
                form.addRow(label, widget)
            layout.addLayout(form)
            note = QLabel("For Windows, add a secondary virtio NIC first and install/test the driver in the guest before changing the existing adapter. A VALE switch is an isolated fabric unless its ports are connected separately.")
            note.setWordWrap(True)
            layout.addWidget(note)
            def select_backend(_index):
                nat = backend.currentData() == "slirp"
                switch.setDisabled(nat)
                forwards.setEnabled(nat)
                mtu.setPlaceholderText("Default, or 1280–9000" if nat else "Default, or match the switch MTU")
            backend.currentIndexChanged.connect(select_backend)

            def populate():
                row = next((row for row in rows if row["INDEX"] == nic.currentData()), None)
                if row:
                    model.setCurrentText(row["MODEL"])
                    backend.setCurrentIndex(1 if row.get("BACKEND") == "slirp" else 0)
                    switch.setCurrentText(row["SWITCH"] if row["SWITCH"] != "-" else "public")
                    forwards.setText(row.get("HOSTFWD", "-") if row.get("HOSTFWD", "-") != "-" else "")
                    mtu.setText(row["MTU"] if row["MTU"] != "default" else "")
                else:
                    model.setCurrentText("virtio-net")
                    backend.setCurrentIndex(0)
                    switch.setCurrentText("public")
                    forwards.clear()
                    mtu.clear()
            nic.currentIndexChanged.connect(lambda _index: populate())
            self._dialog_buttons(dialog, layout)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            if backend.currentData() == "slirp":
                args = ["nic", "-b", "slirp"]
                if forwards.text().strip():
                    args += ["-H", forwards.text().strip()]
                args += [name, str(nic.currentData()), model.currentText()]
            else:
                switch_name = switch.currentText().strip()
                if not valid_identifier(switch_name):
                    self._status.setText("Enter an existing switch name")
                    return
                if switch_name == "torvms":
                    self._status.setText("Use Tor routing from the guest menu to manage torvms")
                    return
                args = ["nic", name, str(nic.currentData()), model.currentText(), switch_name]
            if mtu.text().strip():
                args.append(mtu.text().strip())
            self._performance_command(args, lambda _out: self._performance_command(["nics", "-J", name]), mutation=True)
        self._performance_command(["nics", "-J", name], choose)

    def create_vale_switch(self):
        name, ok = QInputDialog.getText(self, "Create isolated VALE switch", "Switch name", text="fastnet")
        if not ok or not valid_identifier(name.strip()):
            return
        self._run(command_argv(["switch", "create", "-t", "vale", name.strip()]), mutation=True)

    def _iperf_result(self, out):
        report = json.loads(out)
        if report.get("error"):
            raise ValueError(report["error"])
        end = report.get("end", {})
        rows = []
        for name, key in (("Send throughput", "sum_sent"), ("Receive throughput", "sum_received")):
            data = end.get(key, {})
            if "bits_per_second" in data:
                rows.append({"METRIC": name, "VALUE": f"{data['bits_per_second'] / 1e6:.2f}", "UNIT": "Mbps", "SOURCE": "iperf3"})
            if "retransmits" in data:
                rows.append({"METRIC": "Retransmissions", "VALUE": str(data["retransmits"]), "UNIT": "packets", "SOURCE": "iperf3 sender"})
        if not rows:
            raise ValueError("No throughput data returned by iperf3")
        self._performance_rows(rows)

    def performance_disk(self):
        def choose(out):
            rows = parse_table(out)
            if not rows:
                return
            name, ok = QInputDialog.getItem(self, "Storage benchmark", "Datastore (128 MiB scratch file)",
                                             [row["DATASTORE"] for row in rows], 0, False)
            if ok:
                self._performance_command(["disk", "-J", name], self._fio_result, mutation=True)
        self._performance_command(["storage", "-J"], choose)

    def _fio_result(self, out):
        report = json.loads(out)
        rows = []
        for job in report.get("jobs", []):
            if job.get("error", 0):
                raise ValueError(f"fio job {job.get('jobname')} failed ({job['error']})")
            for operation in ("read", "write"):
                metrics = job.get(operation, {})
                if not metrics.get("io_bytes"):
                    continue
                source = job.get("jobname", "fio")
                prefix = f"{source} {operation}"
                for label, key, unit, scale in (("throughput", "bw_bytes", "MiB/s", 1048576),
                                                 ("IOPS", "iops", "ops/s", 1)):
                    if key in metrics:
                        rows.append({"METRIC": f"{prefix} {label}", "VALUE": f"{metrics[key] / scale:.3f}", "UNIT": unit, "SOURCE": "fio, direct I/O requested"})
                latency = metrics.get("clat_ns", {}).get("percentile", {})
                for percentile in ("95.000000", "99.000000"):
                    if percentile in latency:
                        rows.append({"METRIC": f"{prefix} completion p{int(float(percentile))}", "VALUE": f"{latency[percentile] / 1e6:.3f}", "UNIT": "ms", "SOURCE": "fio"})
        if not rows:
            raise ValueError("No storage measurements returned by fio")
        self._performance_rows(rows)

    def performance_storage(self):
        self._performance_command(["storage", "-J"])

    def storage_tier(self):
        def choose(out):
            rows = parse_table(out)
            if not rows:
                return
            names = [row["DATASTORE"] for row in rows]
            name, ok = QInputDialog.getItem(self, "Storage tier", "Datastore", names, 0, False)
            if not ok:
                return
            tiers = ["auto", "fast", "bulk"]
            current = next((row.get("TIER") for row in rows if row["DATASTORE"] == name), "auto")
            tier, ok = QInputDialog.getItem(self, "Storage tier", "Preferred storage tier", tiers,
                                            tiers.index(current) if current in tiers else 0, False)
            if ok:
                self._performance_command(["tier", name, tier], lambda _out: self.performance_storage(), mutation=True)
        self._performance_command(["storage", "-J"], choose)

    def audio_diagnostics(self):
        tool = shutil.which("pw-top")
        if not tool:
            self._show_detail("PipeWire diagnostics", "Install PipeWire tools in the desktop or Linux guest. Use pw-top to inspect QUANT, RATE and ERR. At 48 kHz, 128, 256 and 512 frames take 2.67, 5.33 and 10.67 ms per audio period.")
            return
        self._run([tool, "-b", "-n", "1"], lambda out: self._show_detail("PipeWire diagnostics", out +
                  "\nPeriod in milliseconds = 1000 × QUANT / RATE. ERR counts underruns/errors. Choose the lowest stable audio quantum."))

    def import_telemetry(self, compare):
        def choose(title):
            path, _ = QFileDialog.getOpenFileName(self, title, str(Path.home()), "CSV files (*.csv);;All files (*)")
            if not path:
                return None
            source = Path(path)
            if source.stat().st_size > 100 * 1024 * 1024:
                raise ValueError("Choose a capture under 100 MiB")
            with source.open(encoding="utf-8-sig", errors="replace", newline="") as stream:
                return telemetry_rows(stream)

        try:
            first = choose("Select baseline guest capture" if compare else "Import guest telemetry")
            if first is None:
                return
            if compare:
                second = choose("Select comparison guest capture")
                if second is None:
                    return
                first = compare_metrics(first, second)
            self.perf_live.setChecked(False)
            self._performance_rows(first)
        except (OSError, ValueError) as error:
            self._status.setText(str(error))

    def _poll_metrics(self):
        if not self.perf_live.isChecked() or not self.isVisible() or self.stack.currentIndex() != 7 or not self._poll_allowed:
            return
        if self._metrics_proc.state() != QProcess.ProcessState.NotRunning:
            return
        name = self.performance_guest_name()
        self._metrics_guest = name
        args = command_argv(["perf", "sample", "-J", *([name] if name else [])])
        self._metrics_proc.start(args[0], args[1:])
        self._metrics_proc.closeWriteChannel()

    def _metrics_finished(self, code, status):
        out = bytes(self._metrics_proc.readAllStandardOutput()).decode("utf-8", "replace")
        err = bytes(self._metrics_proc.readAllStandardError()).decode("utf-8", "replace")
        if not self.perf_live.isChecked() or self.stack.currentIndex() != 7 or self.performance_guest_name() != self._metrics_guest:
            return
        try:
            if code or status != QProcess.ExitStatus.NormalExit:
                raise ValueError(err.strip() or "Performance sample failed")
            self._performance_result(out)
        except ValueError as error:
            self.perf_live.setChecked(False)
            self._status.setText(str(error))

    def _metrics_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.perf_live.setChecked(False)
            self._status.setText(self._metrics_proc.errorString())

    def _about_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)
        label = QLabel(ABOUT_HTML)
        label.setWordWrap(True)
        label.setOpenExternalLinks(True)
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(label)
        layout.addStretch(1)
        return page

    def _detail_pane(self):
        self.detail_split = QSplitter(Qt.Orientation.Horizontal)
        self.detail_split.setMinimumHeight(180)
        detail_wrap = QWidget()
        detail_layout = QVBoxLayout(detail_wrap)
        detail_layout.setContentsMargins(0, 0, 8, 0)
        detail_layout.setSpacing(4)
        detail_layout.addWidget(self.detail_title)
        detail_layout.addWidget(self.detail, 1)
        log_wrap = QWidget()
        log_layout = QVBoxLayout(log_wrap)
        log_layout.setContentsMargins(8, 0, 0, 0)
        log_layout.setSpacing(4)
        log_head = QHBoxLayout()
        log_head.addWidget(QLabel("Command output"))
        log_head.addStretch(1)
        log_head.addWidget(self._button("Clear", self.log.clear))
        log_layout.addLayout(log_head)
        log_layout.addWidget(self.log, 1)
        self.detail_split.addWidget(detail_wrap)
        self.detail_split.addWidget(log_wrap)
        self.detail_split.setStretchFactor(0, 3)
        self.detail_split.setStretchFactor(1, 2)
        return self.detail_split

    def _build_tray(self):
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip("vm-bhyve")
        menu = QMenu(self)
        menu.addAction("Open Virtual Machines", self.present)
        if os.access(HOST_SETTINGS, os.X_OK):
            menu.addAction("Workstation Settings", self.open_host_settings)
        menu.addAction("Refresh", self.refresh_all)
        menu.addSeparator()
        self.tray_guests = menu.addMenu("Guests")
        self.tray_profiles = menu.addMenu("Workspaces")
        self.tray_guests.aboutToShow.connect(self.populate_tray_guests)
        self.tray_profiles.aboutToShow.connect(self.populate_tray_profiles)
        if os.access(HOST_SETTINGS, os.X_OK):
            menu.addSeparator()
            menu.addAction("Power and storage", lambda: self.open_host_settings("power"))
        menu.addSeparator()
        menu.addAction("Quit", self.quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()

    def populate_tray_guests(self):
        self.tray_guests.clear()
        if not self._inventory_ready:
            self.tray_guests.addAction("Open manager to refresh", self.present)
            return
        for row in self._guest_rows:
            name = row.get("NAME", "")
            if not valid_name(name):
                continue
            kind = state_kind(row.get("STATE"))
            submenu = self.tray_guests.addMenu(f"{name} — {kind.capitalize()}")
            open_action = submenu.addAction("Open guest", lambda _checked=False, n=name: self.request_guest(n, "open"))
            open_action.setEnabled(kind in ("stopped", "suspended", "stale", "running", "starting", "bootloader", "rebooting"))
            if kind in ("running", "starting", "rebooting"):
                stop = submenu.addAction("Shut down", lambda _checked=False, n=name: self.request_guest(n, "stop"))
                stop.setEnabled(not self._mutation_pending())
        if not self.tray_guests.actions():
            self.tray_guests.addAction("Create a guest", lambda: self.show_page("guests"))

    def populate_tray_profiles(self):
        self._populate_profiles(self.tray_profiles)

    def _populate_profiles(self, menu):
        menu.clear()
        for row in self._profile_rows:
            name = row.get("PROFILE", "")
            if valid_identifier(name):
                action = menu.addAction(name, lambda _checked=False, n=name: self.request_profile(n))
                action.setCheckable(True)
                action.setChecked(name == self._active_profile)
                action.setEnabled(not self._mutation_pending())
        if menu.actions():
            menu.addSeparator()
        menu.addAction("Manage profiles…", self._manage_profiles)

    def _manage_profiles(self):
        self.show_page("profiles")
        self.refresh_profiles()

    def publish_session(self):
        if self.session_bridge is not None and not getattr(self, "_reading_inventory", False):
            self.session_bridge.publish()

    def show_page(self, page):
        names = {title.lower(): i for i, title in enumerate(PAGE_TITLES)}
        if page in names:
            self.nav.setCurrentRow(names[page])
        self.present()

    def open_host_settings(self, page="system"):
        if not isinstance(page, str):
            page = "system"
        try:
            subprocess.Popen([HOST_SETTINGS, "--page", page])
        except OSError as error:
            self._status.setText(str(error))

    def request_profile(self, name):
        self.show_page("profiles")
        self.apply_named(name)

    def request_guest(self, name, action):
        if not valid_name(name) or action not in ("open", "start", "stop", "restart"):
            return
        if not self._inventory_ready:
            self._run(command_argv(["list", "-J", "-a"]),
                      lambda out: self._activate_after_refresh(out, name, action), key="guests")
            return
        row = next((item for item in self._guest_rows if item.get("NAME") == name), None)
        if row is None:
            self.present()
            self._status.setText(f"Guest {name} is unavailable")
            return
        state = state_kind(row.get("STATE"))
        endpoint = row.get("VNC", "")
        if action == "open" and state in ("running", "bootloader") and vnc_target(endpoint):
            self._open_display(name, endpoint)
            return
        if action == "open" and state in ("starting", "bootloader", "rebooting"):
            self._pending_consoles[name] = time.monotonic() + 90
            self._console_timer.start()
            return
        flags = guest_actions(row.get("STATE"))
        if action == "open" and flags["start"]:
            self._run(command_argv(["start", name]), lambda _out: self._provisioned(name, True), mutation=True)
        elif action in ("start", "stop", "restart") and flags[action]:
            self._run(command_argv([action, name]), self._then_refresh_guests, mutation=True)
        else:
            self.show_page("guests")
            self.search.clear()
            for index in range(self.guests.rowCount()):
                if self.guests.item(index, 0).text() == name:
                    self.guests.selectRow(index)
                    break
            self._status.setText("Open a serial console or configure a graphical display for this guest"
                                 if action == "open" else f"{action.capitalize()} unavailable while {name} is {state}")

    def _activate_after_refresh(self, out, name, action):
        self._got_guests(out)
        self.request_guest(name, action)

    def _paint_profile_chip(self):
        pal = self.palette()
        bg = pal.color(QPalette.ColorRole.Highlight)
        fg = pal.color(QPalette.ColorRole.HighlightedText)
        self.profile_label.setStyleSheet(
            "QPushButton {"
            f"background-color: {bg.name()};"
            f"color: {fg.name()};"
            "padding: 5px 24px 5px 12px;"
            "border-radius: 11px;"
            "font-weight: 600;"
            "border: 1px solid transparent;"
            "}"
            f"QPushButton:hover, QPushButton:focus {{ border-color: {fg.name()}; }}"
        )

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._paint_profile_chip()
            self.paint_states(self.guests)

    def paint_states(self, table):
        headers = []
        for index in range(table.columnCount()):
            item = table.horizontalHeaderItem(index)
            headers.append(item.text() if item else "")
        if "STATE" not in headers:
            return
        col = headers.index("STATE")
        name_col = headers.index("NAME") if "NAME" in headers else -1
        dark = self.palette().color(QPalette.ColorRole.Window).lightness() < 128
        for row in range(table.rowCount()):
            item = table.item(row, col)
            if item is None:
                continue
            kind = state_kind(item.text())
            pair = STATE_COLORS.get(kind, STATE_COLORS["other"])
            item.setForeground(QColor(pair[1 if dark else 0]))
            font = item.font()
            font.setBold(kind == "running")
            item.setFont(font)
            if name_col >= 0:
                name = table.item(row, name_col)
                if name is not None:
                    name_font = name.font()
                    name_font.setBold(kind == "running")
                    name.setFont(name_font)

    def _page_changed(self, index):
        if index < 0:
            return
        self.stack.setCurrentIndex(index)
        self.page_title.setText(PAGE_TITLES[index])
        self.search.setEnabled(PAGE_TITLES[index] != "About")
        self.detail_split.setVisible(PAGE_TITLES[index] != "About")
        self.detail_title.setText("Details")
        self.detail.clear()
        self._apply_search()
        if index == 3 and self.devices.rowCount() == 0:
            self.refresh_devices()
        if index in (4, 5, 6, 7):
            self.refresh_current()
        if index == 0:
            self._sync_guest_actions()
        if hasattr(self, "_poll_timer") and not self._watch_failed:
            self._poll()

    def _apply_search(self):
        table = self._current_table()
        if table is not None:
            filter_table(table, self.search.text())
        self._sync_guest_actions()

    def _current_table(self):
        tables = [self.guests, self.profiles, self.catalog, self.devices, self.snapshots, self.jails, self.diagnostics, self.performance, None]
        index = self.stack.currentIndex()
        if index < 0 or index >= len(tables):
            return None
        return tables[index]

    def _row_selected(self):
        if self.stack.currentIndex() == 0:
            self._sync_guest_actions()
        elif self.stack.currentIndex() == 1:
            self.profile_feedback.clear()
            self.profile_feedback.hide()
            self._sync_guest_actions()
        self._detail_timer.start()

    def _selection_detail(self):
        index = self.stack.currentIndex()
        if index == 0:
            name = selected_text(self.guests, "NAME")
            args = ["info", name]
            valid = valid_name(name)
        elif index == 1:
            name = selected_text(self.profiles, "PROFILE")
            args = ["profile", "show", name]
            valid = valid_identifier(name)
        else:
            return
        if valid:
            def detail(out):
                if self.stack.currentIndex() != index:
                    return
                table = self.guests if index == 0 else self.profiles
                column = "NAME" if index == 0 else "PROFILE"
                if selected_text(table, column) == name:
                    self._show_detail(name, out)
            self._run(command_argv(args), detail, key="selection-detail", quiet=True)
        else:
            self._show_detail("Selection", "")

    def _guest_menu(self, pos):
        index = self.guests.indexAt(pos)
        if not index.isValid():
            return
        self.guests.selectRow(index.row())
        menu = QMenu(self)
        for key in ("start", "stop", "restart", "suspend", "console", "display", "ssh", "rdp", "guest_vnc", "pair", "stream", "info", "agent_info", "desktop_config", "tor", "balloon_control", "snapshot"):
            menu.addAction(self._controls[key]["action"])
        menu.addSeparator()
        for key in ("reset", "poweroff", "rollback", "destroy"):
            menu.addAction(self._controls[key]["action"])
        menu.exec(self.guests.viewport().mapToGlobal(pos))

    def _sync_guest_actions(self):
        name = selected_text(self.guests, "NAME")
        selected = valid_name(name)
        state = selected_text(self.guests, "STATE") if selected else ""
        row = next((row for row in self._guest_rows if row.get("NAME") == name), {})
        forwards = {protocol for protocol in ("ssh", "rdp", "vnc") if forwarded_endpoint(row, protocol)}
        flags = guest_actions(
            state, selected,
            zfs=selected_text(self.guests, "ZFS") != "No",
            suspend=selected_text(self.guests, "SUSPEND") != "No",
            vnc=vnc_target(selected_text(self.guests, "VNC")),
            ip=guest_addresses(selected_text(self.guests, "IP")),
            forwards=forwards,
        )
        pending = self._mutation_pending()
        if pending:
            for key in flags:
                if key not in ("info", "console", "display", "ssh", "rdp", "guest_vnc", "stream", "pair"):
                    flags[key] = False
        for key, enabled in flags.items():
            entry = self._controls.get(key)
            if entry is None:
                continue
            entry["action"].setEnabled(enabled)
            button = entry.get("button")
            if button is not None:
                button.setEnabled(enabled)
        self.more.setEnabled(selected)
        self.connect_menu.setEnabled(any(flags[key] for key in ("ssh", "rdp", "guest_vnc", "stream", "pair")))
        for control in self._mutation_controls:
            control.setEnabled(not pending)
        if hasattr(self, "profile_buttons"):
            profile_selected = bool(selected_text(self.profiles, "PROFILE"))
            for button in self.profile_buttons:
                button.setEnabled(profile_selected and not pending)
        target = selected_text(self.snapshots, "SNAPSHOT")
        snap_guest, separator, snap = target.partition("@")
        snapshot_selected = bool(separator and valid_name(snap_guest) and valid_snap(snap))
        for button in (self.snapshot_clone, self.snapshot_delete, self.snapshot_backup):
            button.setEnabled(snapshot_selected and not pending)
        self.snapshot_restore.setEnabled(snapshot_selected and not pending and self._guest_state(snap_guest) == "stopped")
        jail = selected_text(self.jails, "NAME")
        jail_running = selected_text(self.jails, "STATE") == "Running"
        for action, button in self.jail_buttons.items():
            allowed = jail_running if action != "start" else not jail_running
            button.setEnabled(valid_identifier(jail) and allowed and (not pending or action in ("console", "info")))
        self.publish_session()

    def _tray_activated(self, reason):
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.present()

    def present(self):
        self.show()
        self.raise_()
        self.activateWindow()
        if self._needs_initial_refresh:
            self._needs_initial_refresh = False
            self.refresh_all()
        if hasattr(self, "_poll_timer") and not self._watch_failed:
            self._poll()

    def closeEvent(self, event):
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.hide()
            self._poll()
            event.ignore()
            return
        if self._mutation_pending():
            self._status.setText("A VM operation is still in progress")
            event.ignore()
            return
        event.accept()
        QApplication.quit()

    def quit(self):
        if self._mutation_pending():
            self.present()
            self._status.setText("Wait for the current VM operation to finish before quitting")
            return
        QApplication.quit()

    def authorize(self):
        if os.environ.get("VM_PLASMA_ELEVATE") == "doas":
            self._terminal(interactive_argv(["version"]))
        else:
            self._run(command_argv(["version"], control=True), lambda _out: self.refresh_all())

    def console_guest(self):
        name = self._need_guest()
        if name and self._controls["console"]["action"].isEnabled():
            self._terminal(interactive_argv(["console", name]))

    def display_guest(self):
        name = self._need_guest()
        if not name or not self._controls["display"]["action"].isEnabled():
            return
        self._open_display(name, selected_text(self.guests, "VNC"))

    def _open_display(self, name, endpoint):
        target = vnc_target(endpoint)
        if not target:
            self._status.setText("No graphical console available")
            return
        try:
            native = native_view_argv(name, endpoint)
            if native:
                subprocess.Popen(native)
            elif target.startswith("vnc://") and shutil.which("krdc"):
                subprocess.Popen(["krdc", target])
            elif shutil.which("vncviewer"):
                address = target.removeprefix("vnc://")
                if not target.startswith("/"):
                    host, _, port = address.rpartition(":")
                    address = f"{host}::{port}"
                subprocess.Popen(["vncviewer", address])
            else:
                self._status.setText("Install KRDC or TigerVNC to open the graphical console")
                return
        except OSError as error:
            self._status.setText(str(error))
            return
        self._status.setText(f"Opened graphical console for {name}")

    def configure_native_display(self):
        name = self._need_guest()
        if not name or not self._controls["desktop_config"]["action"].isEnabled():
            return
        def features(out):
            available = {row["FEATURE"] for row in parse_table(out) if row.get("AVAILABLE") == "Yes"}
            self._run(command_argv(["desktop", "settings", "-J", name]),
                      lambda settings: self._native_display_dialog(name, available, parse_table(settings)))
        self._run(command_argv(["desktop", "features", "-J"]), features)

    def _native_display_dialog(self, name, available, rows):
        settings = rows[0] if rows else {}
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Native display — {name}")
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        renderer = QComboBox()
        renderer.addItem("Legacy display configuration", "off")
        if "local-console" in available:
            renderer.addItem("Native firmware console", "console")
        if "ivshmem" in available:
            renderer.addItem("GPU capture (IVSHMEM)", "ivshmem")
        if "virtio-gpu" in available:
            renderer.addItem("VirtIO GPU 2D", "2d")
            renderer.addItem("VirGL OpenGL", "virgl")
        if "venus" in available:
            renderer.addItem("Venus Vulkan (experimental)", "venus")
            if "venus-remote-map" in available:
                renderer.setItemData(renderer.count() - 1,
                                     "The host supports renderer-owned Vulkan memory mappings and direct exports.",
                                     Qt.ItemDataRole.ToolTipRole)
        renderer.setCurrentIndex(max(0, renderer.findData(settings.get("DISPLAY", "off"))))
        agent = QCheckBox("Enable native QEMU guest agent")
        agent.setEnabled("guest-agent" in available)
        agent.setChecked(agent.isEnabled() and settings.get("AGENT") == "yes")
        resolution = QLineEdit(settings.get("RESOLUTION", "1920x1080"))
        fps = QSpinBox()
        fps.setRange(1, 240)
        try:
            fps.setValue(int(settings.get("FPS", 120)))
        except (TypeError, ValueError):
            fps.setValue(120)
        scanout = QLineEdit(settings.get("SCANOUT", "64M"))
        resources = QLineEdit(settings.get("RESOURCES", "256M"))
        aperture = QLineEdit(settings.get("APERTURE", "4G"))
        render_node = QLineEdit(settings.get("RENDER_NODE", "/dev/dri/renderD128"))
        balloon = QLineEdit(settings.get("BALLOON", "off"))
        balloon.setEnabled("balloon" in available)
        balloon.setToolTip("off, auto, 0 for free-page reporting, or an amount to reclaim such as 512M. Requires unwired RAM without PCI passthrough.")
        for label, widget in (("Display", renderer), ("", agent), ("Resolution", resolution),
                              ("FPS limit", fps), ("Scanout memory", scanout),
                              ("GPU resource memory", resources), ("Venus aperture", aperture),
                              ("DRM render node", render_node), ("Memory balloon", balloon)):
            form.addRow(label, widget)
        layout.addLayout(form)
        def update_fields():
            mode = renderer.currentData()
            gpu = mode in ("2d", "virgl", "venus")
            resolution.setEnabled(mode != "off")
            fps.setEnabled(mode != "off")
            scanout.setEnabled(gpu or mode == "ivshmem")
            resources.setEnabled(gpu)
            aperture.setEnabled(mode == "venus")
            render_node.setEnabled(mode in ("virgl", "venus"))
            if mode == "ivshmem" and scanout.text() == "64M":
                scanout.setText("128M")
            if mode == "venus" and resources.text() == "256M":
                resources.setText("2G")
        renderer.currentIndexChanged.connect(lambda _: update_fields())
        update_fields()
        self._dialog_buttons(dialog, layout)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        args = ["desktop", "configure", name, renderer.currentData(),
                "yes" if agent.isChecked() else "no", resolution.text().strip(), str(fps.value()),
                scanout.text().strip(), resources.text().strip(), aperture.text().strip(), render_node.text().strip(), balloon.text().strip()]
        self._run(command_argv(args, control=True), mutation=True)

    def control_guest_balloon(self):
        name = selected_text(self.guests, "NAME")
        if not valid_name(name):
            return

        def show_state(output):
            values = dict(line.split("=", 1) for line in output.splitlines() if "=" in line)
            if values.get("balloon_enabled") != "1":
                self._show_detail("Live memory balloon", "Enable the native balloon while this guest is stopped.")
                return
            try:
                target, actual, reclaimed = (int(values[key]) for key in
                    ("balloon_target_bytes", "balloon_actual_bytes", "balloon_reclaimed_resident_bytes"))
            except (KeyError, ValueError):
                self._show_detail("Live memory balloon", output)
                return
            mib = 1024 * 1024
            prompt = (f"{balloon_pressure(values)}"
                      f"Balloon at {actual / mib:g} MiB of {target / mib:g} MiB requested\n"
                      f"Total resident RAM reclaimed so far is {reclaimed / mib:g} MiB.\n\n"
                      "Enter a new inflation size (for example 512M). Use 0 to deflate.")
            default = "0" if target == 0 else (f"{target // mib}M" if target % mib == 0 else f"{target // 1024}K")
            size, ok = QInputDialog.getText(self, f"Memory balloon — {name}", prompt, text=default)
            if ok:
                size = size.strip()
                if not re.fullmatch(r"0|[1-9][0-9]*[kKmMgGtT]", size):
                    self._show_detail("Invalid memory size", "Use 0 or a positive size with K, M, G or T units.")
                    return
                self._run(command_argv(["desktop", "balloon", name, size], control=True),
                          lambda out: self._show_detail(f"{name} memory balloon", out), mutation=True)

        self._run(command_argv(["desktop", "balloon", name]), show_state)

    def host_power(self, mode):
        if self._confirm("Host power", f"Gracefully stop managed guests and {mode} the host?"):
            self._run(command_argv(["desktop", "power", mode], control=True), mutation=True)

    def guest_agent_info(self):
        name = self._need_guest()
        if name:
            self._run(command_argv(["desktop", "agent", name, "info"], control=True),
                      lambda out: self._show_detail(f"{name} guest agent", out))

    def stream_settings(self, name):
        raw = self._stream_settings.value(f"stream/{name}", "{}", type=str)
        settings = json.loads(raw)
        moonlight_options(settings)
        audio_environment(settings)
        return settings

    def configure_stream(self, name):
        if not valid_name(name):
            self._status.setText("Select a guest for streaming settings")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Moonlight streaming — {name}")
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        preset = QComboBox()
        preset.addItems([*STREAM_PRESETS, "Custom"])
        resolution = QComboBox()
        resolution.setEditable(True)
        resolution.addItems(["Client default", "1280x720", "1920x1080", "2560x1440", "3840x2160"])
        fps, bitrate, packet = QSpinBox(), QSpinBox(), QSpinBox()
        for spin, maximum in ((fps, 240), (bitrate, 150000), (packet, 9000)):
            spin.setRange(0, maximum)
            spin.setSpecialValueText("Client default")
        codec, decoder, pacing, overlay, audio = (QComboBox() for _ in range(5))
        ssh_reuse = QCheckBox("Reuse SSH connections for up to 60 seconds")
        codec.addItems(["Client default", "auto", "H.264", "HEVC", "AV1"])
        decoder.addItems(["Client default", "auto", "hardware", "software"])
        for control in (pacing, overlay):
            control.addItems(["Client default", "Enabled", "Disabled"])
        audio.addItems(["Client default", "128", "256", "512", "1024"])
        fields = (("Preset", preset), ("Resolution", resolution), ("Frame rate", fps), ("Bitrate (Kbps)", bitrate),
                  ("Packet size (bytes)", packet), ("Codec", codec), ("Decoder", decoder),
                  ("Frame pacing", pacing), ("Performance overlay", overlay), ("PipeWire quantum (48 kHz)", audio))
        for label, widget in fields:
            form.addRow(label, widget)
        layout.addLayout(form)
        layout.addWidget(ssh_reuse)
        note = QLabel("Choose a codec supported by both GPUs. The optional PipeWire quantum is a per-client latency request. Use the performance overlay to measure network and decoder delays.")
        note.setWordWrap(True)
        layout.addWidget(note)

        def load(settings):
            resolution.setCurrentText(settings.get("resolution", "Client default"))
            fps.setValue(settings.get("fps", 0))
            bitrate.setValue(settings.get("bitrate", 0))
            packet.setValue(settings.get("packet_size", 0))
            codec.setCurrentText(settings.get("codec", "Client default"))
            decoder.setCurrentText(settings.get("decoder", "Client default"))
            for key, control in (("frame_pacing", pacing), ("overlay", overlay)):
                control.setCurrentIndex((1 if settings[key] else 2) if key in settings else 0)
            audio.setCurrentText(str(settings["audio_quantum"]) if settings.get("audio_quantum") else "Client default")
            ssh_reuse.setChecked(settings.get("ssh_reuse") is True)

        try:
            saved = self.stream_settings(name)
        except (ValueError, TypeError):
            saved = {}
        preset.setCurrentText("Custom" if saved else "Client defaults")
        load(saved)
        preset.currentTextChanged.connect(lambda value: load(STREAM_PRESETS[value]) if value in STREAM_PRESETS else None)
        self._dialog_buttons(dialog, layout)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = {}
        for key, control in (("resolution", resolution), ("codec", codec), ("decoder", decoder)):
            value = control.currentText().strip()
            if value != "Client default":
                settings[key] = value
        for key, control in (("fps", fps), ("bitrate", bitrate), ("packet_size", packet)):
            if control.value():
                settings[key] = control.value()
        for key, control in (("frame_pacing", pacing), ("overlay", overlay)):
            if control.currentIndex():
                settings[key] = control.currentIndex() == 1
        if audio.currentIndex():
            settings["audio_quantum"] = int(audio.currentText())
        if ssh_reuse.isChecked():
            settings["ssh_reuse"] = True
        try:
            moonlight_options(settings)
            audio_environment(settings)
        except ValueError as error:
            self._status.setText(str(error))
            return
        self._stream_settings.setValue(f"stream/{name}", json.dumps(settings))
        self._status.setText(f"Saved streaming settings for {name}")

    def _launch_stream(self, argv, settings, name):
        options = moonlight_options(settings)
        env = audio_environment(settings)

        def launch(help_text=None):
            if help_text is not None:
                self._moonlight_help[argv[0]] = help_text
                missing = [option for option in options if option.startswith("--") and
                           option.replace("--no-", "--") not in help_text]
                if missing:
                    self._status.setText("Moonlight client does not support " + ", ".join(missing))
                    return
            try:
                if env is None:
                    subprocess.Popen([*argv, *options])
                else:
                    subprocess.Popen([*argv, *options], env=env)
            except OSError as error:
                self._status.setText(str(error))
                return
            self._status.setText(f"Opened stream connection for {name}")

        if not options:
            launch()
        elif argv[0] in self._moonlight_help:
            launch(self._moonlight_help[argv[0]])
        else:
            self._run([argv[0], "stream", "--help"], launch, key="moonlight-capabilities")

    def connect_guest(self, protocol):
        name = self._need_guest()
        action = {"vnc": "guest_vnc", "stream": "stream", "pair": "pair"}.get(protocol, protocol)
        if not name or not self._controls[action]["action"].isEnabled():
            return
        row = next((row for row in self._guest_rows if row.get("NAME") == name), {})
        endpoint = forwarded_endpoint(row, protocol)
        port = None
        addresses = guest_addresses(selected_text(self.guests, "IP"))
        if endpoint:
            address, port = endpoint
            addresses = [address]
        if not addresses:
            self._status.setText("No guest address discovered yet")
            return
        address = addresses[0]
        if len(addresses) > 1:
            address, ok = QInputDialog.getItem(self, "Guest address", f"Connect to {name}", addresses, 0, False)
            if not ok:
                return
        try:
            if protocol == "ssh":
                user = selected_text(self.guests, "SSH_USER")
                args = ["ssh"]
                if port is not None:
                    args += ["-p", str(port)]
                if user and user != "-":
                    if not valid_identifier(user):
                        self._status.setText("Invalid SSH user in guest configuration")
                        return
                    args += ["-l", user]
                if self.stream_settings(name).get("ssh_reuse") is True:
                    if self._ssh_controls is None:
                        self._ssh_controls = QTemporaryDir()
                    if not self._ssh_controls.isValid():
                        self._status.setText("Could not create SSH connection socket directory")
                        return
                    args += ["-o", "ControlMaster=auto", "-o", "ControlPersist=60",
                             "-o", "ControlPath=" + self._ssh_controls.path() + "/%C"]
                self._terminal([*args, "--", address])
                return
            if protocol in ("rdp", "vnc"):
                if not shutil.which("krdc"):
                    self._status.setText("Install KRDC for remote desktop connections")
                    return
                subprocess.Popen(["krdc", remote_url(protocol, address, port or (5900 if protocol == "vnc" else None))])
            else:
                moonlight = shutil.which("moonlight") or shutil.which("moonlight-qt")
                if not moonlight:
                    self._status.setText("Install the Moonlight Qt client to connect to Sunshine")
                    return
                args = [moonlight, protocol, address]
                if protocol == "stream":
                    app = selected_text(self.guests, "MOONLIGHT_APP") or "Desktop"
                    if app.startswith("-"):
                        self._status.setText("Invalid Moonlight application name")
                        return
                    args.append(app)
                    self._launch_stream(args, self.stream_settings(name), name)
                    return
                subprocess.Popen(args)
        except (OSError, ValueError) as error:
            self._status.setText(str(error))
            return
        self._status.setText(f"Opened {protocol} connection for {name}")

    def export_inventory(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export Ansible inventory", str(Path.home() / "vm-bhyve-inventory.json"), "JSON (*.json)")
        if not path:
            return

        def save(out):
            inventory = json.loads(out)
            # Ansible can read this as a YAML/JSON inventory source. Move
            # hostvars from the dynamic inventory protocol into all.hosts.
            hostvars = inventory.get("_meta", {}).get("hostvars", {})
            groups = {
                group: {"hosts": {host: hostvars.get(host, {}) for host in data.get("hosts", [])}}
                for group, data in inventory.items() if group != "_meta"
            }
            try:
                Path(path).write_text(json.dumps(groups, indent=2) + "\n", encoding="utf-8")
            except OSError as error:
                raise ValueError(str(error)) from error
            self._show_detail("Ansible inventory", f"Saved {len(hostvars)} guests to {path}")

        self._run(command_argv(["inventory", "--list"]), save)

    def _terminal(self, argv):
        try:
            if shutil.which("konsole"):
                subprocess.Popen(["konsole", "--separate", "-e", *argv])
                self._status.setText("Opened Konsole")
                return
            if shutil.which("xterm"):
                subprocess.Popen(["xterm", "-e", *argv])
                self._status.setText("Opened xterm")
                return
        except OSError as error:
            self._status.setText(str(error))
            return
        self._status.setText("Install Konsole or xterm to open a serial console")

    def _catalog_picked(self):
        name = selected_text(self.catalog, "NAME")
        if valid_identifier(name):
            current = self.guest_name.text().strip()
            if not current or current == self._last_catalog_name:
                self.guest_name.setText(name)
            self._last_catalog_name = name

    def refresh_current(self):
        index = self.stack.currentIndex()
        actions = [
            self.refresh_guests,
            self.refresh_profiles,
            self.refresh_catalog,
            self.refresh_devices,
            self.refresh_snapshots,
            self.refresh_jails,
            self.refresh_diagnostics,
            self.refresh_performance,
            lambda: None,
        ]
        if 0 <= index < len(actions):
            actions[index]()

    def refresh_all(self):
        self._watch_failed = False
        self.refresh_guests()
        self.refresh_profiles()
        self.refresh_catalog()
        if self.stack.currentIndex() == 3:
            self.refresh_devices()
        elif self.stack.currentIndex() in (4, 5, 6, 7):
            self.refresh_current()

    def refresh_guests(self, quiet=False):
        args = ["list", "-J", "-a"]
        if self.runtime.isChecked():
            args.append("-v")
        self._run(command_argv(args), self._got_guests, key="guests", quiet=quiet)

    def refresh_profiles(self, quiet=False):
        self._run(command_argv(["profile", "status", "-J"]), self._got_profile_status, key="profile-status", quiet=quiet)
        self._run(command_argv(["profile", "list", "-J"]), self._got_profiles, key="profiles", quiet=quiet)

    def refresh_catalog(self):
        self._run(command_argv(["limits", "-J"]), self._got_limits, key="host-limits")
        self._run(command_argv(["datastore", "list", "-J"]), self._got_datastores, key="datastores")
        self._run(command_argv(["switch", "list", "-J"]), self._got_switches, key="switches")
        self._run(command_argv(["os", "list", "-J"]), self._got_catalog, key="catalog")

    def refresh_devices(self):
        mode = self._device_mode
        callback = self._got_device_groups if mode == "groups" else self._got_devices
        def got_devices(out):
            if self._device_mode == mode:
                callback(out)
        self._run(command_argv(["device", mode, "-J"]), got_devices, key="devices")

    def refresh_snapshots(self, quiet=False):
        self._run(command_argv(["snapshot", "list", "-J"]), self._got_snapshots, key="snapshots", quiet=quiet)

    def refresh_jails(self, quiet=False):
        self._run(command_argv(["jail", "list", "-J"]), self._got_jails, key="jails", quiet=quiet)

    def refresh_diagnostics(self):
        self._run(command_argv(["doctor", "-J"]), self._got_diagnostics, key="diagnostics")

    def _poll(self):
        # Keep the read-only watcher independent from long-running guest
        # transitions, image downloads and backup transfers.
        if not self._poll_allowed:
            if self._watch_proc.state() != QProcess.ProcessState.NotRunning:
                self._watch_replacing = True
                self._watch_proc.closeWriteChannel()
            return
        active = any(state_kind(row.get("STATE", "")) in ("running", "starting", "stopping", "rebooting", "bootloader")
                     for row in self._guest_rows)
        interval = 30 if not self.isVisible() else (5 if active else 15)
        if self._mutation_pending() and self.isVisible():
            interval = 2
        if self._poll_timer.interval() != interval * 1000:
            self._poll_timer.setInterval(interval * 1000)
        if not self._watch_failed:
            args = ["watch", "-q", "-i", str(interval)]
            if self.runtime.isChecked():
                args.append("-v")
            if self.stack.currentIndex() in (1, 5):
                args.append("-j")
            if self._watch_proc.state() == QProcess.ProcessState.NotRunning:
                self._watch_args = args
                self._watch_received = False
                self._watch_buffer.clear()
                argv = command_argv(args)
                self._watch_proc.start(argv[0], argv[1:])
            elif self._watch_args != args and not self._watch_replacing:
                self._watch_replacing = True
                self._watch_proc.closeWriteChannel()
            return
        # Compatibility with an older backend that has no watch command.
        if self._busy or self._queue or self._completing:
            return
        self.refresh_guests(quiet=True)
        self.refresh_profiles(quiet=True)
        if self.stack.currentIndex() in (1, 5):
            self.refresh_jails(quiet=True)

    def _read_watch(self):
        self._watch_buffer.extend(bytes(self._watch_proc.readAllStandardOutput()))
        if len(self._watch_buffer) > 16 * 1024 * 1024:
            self._watch_failed = True
            self._watch_proc.closeWriteChannel()
            self._watch_buffer.clear()
            return
        while b"\n" in self._watch_buffer:
            line, _, remaining = self._watch_buffer.partition(b"\n")
            self._watch_buffer = bytearray(remaining)
            try:
                data = json.loads(line)
                guests = data["guests"]
                profile = data["profile"]
                self._reading_inventory = True
                try:
                    if "profiles" in data:
                        self._got_profiles(data["profiles"])
                    self._got_guest_rows(guests)
                    self._got_profile_status(profile)
                finally:
                    self._reading_inventory = False
                self.publish_session()
                if "-j" in self._watch_args:
                    self._got_jails(json.dumps(data["jails"]))
                self._watch_received = True
            except (ValueError, TypeError, KeyError, AttributeError):
                self._watch_failed = True
                self._inventory_ready = False
                self._got_profile_status("")
                self._got_profiles([])
                self._watch_proc.closeWriteChannel()
                return

    def _watch_finished(self, code, status):
        self._read_watch()
        self._watch_proc.readAllStandardError()
        if self._watch_replacing:
            self._watch_replacing = False
            if self._poll_allowed and not getattr(self, "_watch_shutdown", False):
                QTimer.singleShot(0, self._poll)
        else:
            self._watch_failed = True
            if code in (126, 127):
                self._poll_allowed = False
                self._inventory_ready = False
                self._got_profile_status("")
                self._got_profiles([])
            elif self._poll_allowed and not getattr(self, "_watch_shutdown", False):
                QTimer.singleShot(0, self._poll)

    def _watch_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._watch_failed = True

    def _stop_watch(self):
        self._watch_shutdown = True
        self._poll_allowed = False
        self._watch_replacing = True
        if self._watch_proc.state() != QProcess.ProcessState.NotRunning:
            self._watch_proc.closeWriteChannel()
            self._watch_proc.waitForFinished(500)
        if self._metrics_proc.state() != QProcess.ProcessState.NotRunning:
            self._metrics_proc.terminate()
            self._metrics_proc.waitForFinished(500)

    def _set_device_mode(self, mode):
        self.dev_list_btn.setChecked(mode == "list")
        self.dev_groups_btn.setChecked(mode == "groups")
        if mode == self._device_mode and self.devices.rowCount() > 0:
            return
        self._device_mode = mode
        self.refresh_devices()

    def start_guest(self):
        if not self._controls["start"]["action"].isEnabled():
            return
        name = self._need_guest()
        if name:
            self._run(command_argv(["start", name]), self._then_refresh_guests, mutation=True)

    def stop_guest(self):
        if not self._controls["stop"]["action"].isEnabled():
            return
        name = self._need_guest()
        if name:
            self._run(command_argv(["stop", name]), self._then_refresh_guests, mutation=True)

    def restart_guest(self):
        if not self._controls["restart"]["action"].isEnabled():
            return
        name = self._need_guest()
        if name:
            self._run(command_argv(["restart", name]), self._then_refresh_guests, mutation=True)

    def suspend_guest(self):
        if not self._controls["suspend"]["action"].isEnabled():
            return
        name = self._need_guest()
        if name:
            self._run(command_argv(["suspend", name]), self._then_refresh_guests, mutation=True)

    def poweroff_guest(self):
        if not self._controls["poweroff"]["action"].isEnabled():
            return
        name = self._need_guest()
        if not name:
            return
        if not self._confirm(
            "Power off",
            f"Force power off {name}? A guest still in the bootloader is destroyed. "
            "Stop is the ACPI path.",
            danger=True,
        ):
            return
        self._run(command_argv(["poweroff", "-f", name]), self._then_refresh_guests, mutation=True)

    def reset_guest(self):
        if not self._controls["reset"]["action"].isEnabled():
            return
        name = self._need_guest()
        if not name:
            return
        if not self._confirm("Reset", f"Force reset {name}?", danger=True):
            return
        self._run(command_argv(["reset", "-f", name]), self._then_refresh_guests, mutation=True)

    def destroy_guest(self):
        if not self._controls["destroy"]["action"].isEnabled():
            return
        name = self._need_guest()
        if not name:
            return
        if not self._confirm(
            "Destroy guest",
            f"Destroy {name} and its disks? This cannot be undone.",
            danger=True,
        ):
            return
        self._run(command_argv(["destroy", "-f", name]), self._then_refresh_guests, mutation=True)

    def snapshot_guest(self):
        if not self._controls["snapshot"]["action"].isEnabled():
            return
        name = self._need_guest()
        if not name:
            return
        running = state_kind(selected_text(self.guests, "STATE")) == "running"
        label = "Snapshot name. Leave it blank and vm uses the current time. ZFS only."
        if running:
            label += " This guest is running, so the snapshot uses -f."
        text, ok = QInputDialog.getText(self, "Snapshot", label)
        if not ok:
            return
        snap = text.strip()
        if snap and not valid_snap(snap):
            self._status.setText("Snapshot name must start with a letter or digit")
            return
        target = f"{name}@{snap}" if snap else name
        args = ["snapshot"]
        if running:
            args.append("-f")
        args.append(target)
        self._run(
            command_argv(args),
            lambda out, guest=name: self._show_detail(guest + " snapshot", out),
            mutation=True,
        )

    def rollback_guest(self):
        if not self._controls["rollback"]["action"].isEnabled():
            return
        name = self._need_guest()
        if not name:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Rollback")
        layout = QVBoxLayout(dialog)
        layout.addWidget(
            QLabel(
                f"Roll {name} back to a ZFS snapshot. The guest must be stopped."
            )
        )
        edit = QLineEdit()
        edit.setPlaceholderText("snapshot name")
        layout.addWidget(edit)
        newer = QCheckBox("Remove snapshots newer than this one")
        layout.addWidget(newer)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        snap = edit.text().strip()
        if not valid_snap(snap):
            self._status.setText("Snapshot name must start with a letter or digit")
            return
        args = ["rollback"]
        if newer.isChecked():
            args.append("-r")
        args.append(f"{name}@{snap}")
        self._run(
            command_argv(args),
            lambda out, guest=name: self._show_detail(guest + " rollback", out),
            mutation=True,
        )

    def info_guest(self):
        name = self._need_guest()
        if name:
            self._run(
                command_argv(["info", name]),
                lambda out, guest=name: self._show_detail(guest, out),
            )

    def _guest_state(self, name):
        return next((state_kind(row.get("STATE", "")) for row in self._guest_rows if row.get("NAME") == name), "other")

    def _choose_zfs_guest(self, stopped=False):
        guests = [row["NAME"] for row in self._guest_rows if row.get("ZFS") == "Yes"
                  and (not stopped or state_kind(row.get("STATE", "")) == "stopped")]
        if not guests:
            self._status.setText("No eligible ZFS guests")
            return ""
        selected = selected_text(self.snapshots, "SNAPSHOT").partition("@")[0]
        guest, ok = QInputDialog.getItem(self, "ZFS guest", "Guest", guests, guests.index(selected) if selected in guests else 0, False)
        return guest if ok else ""

    def _snapshot_target(self):
        target = selected_text(self.snapshots, "SNAPSHOT")
        guest, separator, snap = target.partition("@")
        if not separator or not valid_name(guest) or not valid_snap(snap):
            self._status.setText("Select a snapshot first")
            return ""
        return target

    def create_snapshot(self):
        guest = self._choose_zfs_guest()
        if not guest:
            return
        name, ok = QInputDialog.getText(self, "Create snapshot", "Snapshot name (blank uses the current time)")
        if not ok:
            return
        name = name.strip()
        if name and not valid_snap(name):
            self._status.setText("Invalid snapshot name")
            return
        args = ["snapshot", "create"]
        if self._guest_state(guest) == "running":
            if not self._confirm("Live snapshot", f"Create a crash-consistent snapshot of running guest {guest}?", danger=True):
                return
            args.append("-f")
        self._run(command_argv([*args, f"{guest}@{name}" if name else guest]), mutation=True)

    def restore_snapshot(self):
        target = self._snapshot_target()
        if not target or not self.snapshot_restore.isEnabled():
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Restore snapshot")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(f"Restore {target}? Changes made since this snapshot will be lost."))
        newer = QCheckBox("Remove newer snapshots as well")
        layout.addWidget(newer)
        buttons = self._dialog_buttons(dialog, layout)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Restore")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setDefault(True)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            args = ["rollback", *(["-r"] if newer.isChecked() else []), target]
            self._run(command_argv(args), mutation=True)

    def clone_snapshot(self):
        target = self._snapshot_target()
        if not target:
            return
        guest, ok = QInputDialog.getText(self, "Linked clone", "New guest name", text=target.partition("@")[0] + "-clone")
        if not ok or not valid_name(guest.strip()):
            return
        self._run(command_argv(["clone", target, guest.strip()]), mutation=True)

    def delete_snapshot(self):
        target = self._snapshot_target()
        if target and self._confirm("Delete snapshot", f"Permanently remove {target}?", danger=True):
            self._run(command_argv(["snapshot", "delete", target]), mutation=True)

    def automatic_snapshot(self):
        guest = self._choose_zfs_guest(stopped=True)
        if guest and self._confirm("Automatic snapshot", f"Create an automatic snapshot for {guest} and apply its retention policy?"):
            self._run(command_argv(["snapshot", "auto", guest]), mutation=True)

    def retention_policy(self):
        guest = self._choose_zfs_guest()
        if not guest:
            return
        keep, ok = QInputDialog.getInt(self, "Snapshot retention", "Automatic snapshots to keep", 7, 1, 1000)
        if ok:
            self._run(command_argv(["snapshot", "policy", guest, str(keep)]), mutation=True)

    def prune_snapshots(self):
        guest = self._choose_zfs_guest()
        if not guest:
            return
        keep, ok = QInputDialog.getInt(self, "Prune automatic snapshots", "Number to keep", 7, 1, 1000)
        if not ok:
            return
        def preview(out):
            self._show_detail("Retention preview", out)
            if "Would remove " in out and self._review("Apply retention", out, "Remove listed snapshots"):
                self._run(command_argv(["snapshot", "retain", "-f", guest, str(keep)]), mutation=True)
        self._run(command_argv(["snapshot", "retain", guest, str(keep)]), preview)

    def backup_snapshot(self):
        target = self._snapshot_target()
        if not target:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Back up {target}")
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        host = QLineEdit()
        host.setPlaceholderText("backup-user@nas")
        dataset = QLineEdit()
        dataset.setPlaceholderText("tank/backups/guest")
        base = QLineEdit()
        base.setPlaceholderText("Optional existing snapshot name")
        rate = QLineEdit()
        rate.setPlaceholderText("Profile default, or 40M (requires mbuffer)")
        compressed = QCheckBox("Send compressed ZFS blocks")
        form.addRow("SSH host", host)
        form.addRow("Remote dataset", dataset)
        form.addRow("Incremental base", base)
        form.addRow("Bandwidth limit", rate)
        form.addRow(compressed)
        layout.addLayout(form)
        buttons = self._dialog_buttons(dialog, layout)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Back up")
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if not host.text().strip() or not dataset.text().strip() or (base.text().strip() and not valid_snap(base.text().strip())):
            self._status.setText("Enter a backup host, remote dataset and valid incremental base")
            return
        args = ["backup", "send"]
        if compressed.isChecked():
            args.append("-c")
        if rate.text().strip():
            args += ["-l", rate.text().strip()]
        if base.text().strip():
            args += ["-i", base.text().strip()]
        self._run(command_argv([*args, target, host.text().strip(), dataset.text().strip()]), mutation=True)

    def jail_limits(self):
        name = selected_text(self.jails, "NAME")
        if not valid_identifier(name) or selected_text(self.jails, "STATE") != "Running":
            self._status.setText("Select a running jail")
            return

        def choose(out):
            rows = parse_table(out)
            self._show_detail(f"Resource limits — {name}", "\n".join(row["RULE"] for row in rows) or "No jail resource limits configured")
            resource, ok = QInputDialog.getItem(self, "Jail resource limit", "Resource",
                                                ["cpu", "readbps", "writebps", "readiops", "writeiops"], 0, False)
            if not ok:
                return
            prompt = "Percent of one logical CPU, or off" if resource == "cpu" else "Rate (e.g. 40M for bandwidth or 1000 for IOPS), or off"
            value, ok = QInputDialog.getText(self, "Jail resource limit", prompt)
            if ok and value.strip():
                self._run(command_argv(["perf", "jail-limit", name, resource, value.strip()]),
                          lambda result: self._show_detail("Jail resource limit", result), mutation=True)
        self._run(command_argv(["perf", "jail-limits", "-J", name]), choose)

    def jail_action(self, action):
        name = selected_text(self.jails, "NAME")
        if not valid_identifier(name) or not self.jail_buttons[action].isEnabled():
            return
        if action == "console":
            self._terminal(interactive_argv(["jail", "console", name]))
        elif action == "info":
            self._run(command_argv(["jail", "info", name]), lambda out: self._show_detail(name, out))
        else:
            if action in ("stop", "restart") and not self._confirm("Jail lifecycle", f"{action.capitalize()} jail {name}?"):
                return
            self._run(command_argv(["jail", action, name]), lambda _out: self.refresh_jails(quiet=True), mutation=True)

    def gpu_wizard(self):
        if self._mutation_pending():
            self._status.setText("Wait for the current operation to finish")
            return
        self._run(command_argv(["device", "wizard", "-J"]), self._wizard_dialog)

    def _wizard_dialog(self, out):
        candidates = parse_table(out)
        gpus = [row for row in candidates if row.get("TYPE") == "GPU" and row.get("CONFLICTS", "-") == "-"]
        usb = [row for row in candidates if row.get("TYPE") == "USB" and row.get("CONFLICTS", "-") == "-"]
        guests = [row["NAME"] for row in self._guest_rows if state_kind(row.get("STATE", "")) == "stopped"]
        if not gpus or not guests:
            self._show_detail("GPU wizard", "A stopped guest and an eligible GPU group are required.\n\n" + out)
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("GPU passthrough wizard")
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        guest = QComboBox()
        guest.addItems(guests)
        profile = QLineEdit("gaming-" + guest.currentText())
        gpu = QComboBox()
        controllers = QListWidget()
        controllers.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
        controllers.setMaximumHeight(120)
        gpu.setMinimumContentsLength(24)
        gpu.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        for row in gpus:
            gpu.addItem(f"{row['BSF']} — {row.get('DESCRIPTION', '')} ({row.get('MEMBERS', '')})", row["BSF"])
        for row in usb:
            item = QListWidgetItem(f"{row['BSF']} — {row.get('DESCRIPTION', '')} ({row.get('MEMBERS', '')})")
            item.setData(Qt.ItemDataRole.UserRole, row["BSF"])
            controllers.addItem(item)
        form.addRow("Guest", guest)
        form.addRow("New profile", profile)
        form.addRow("GPU", gpu)
        form.addRow("USB controllers (optional)", controllers)
        layout.addLayout(form)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setPlainText("\n".join(f"{row['TYPE']} {row['BSF']}: {row.get('DESCRIPTION','')}\nGroup: {row.get('MEMBERS','')} | Owners: {row.get('OWNERS','-')} | Conflicts: {row.get('CONFLICTS','-')}" for row in candidates))
        details.setMinimumHeight(160)
        layout.addWidget(details)
        self._dialog_buttons(dialog, layout)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        name = profile.text().strip()
        if not valid_identifier(name):
            self._status.setText("Invalid profile name")
            return
        values = [name, guest.currentText(), gpu.currentData()]
        values.extend(item.data(Qt.ItemDataRole.UserRole) for item in controllers.selectedItems())

        def preview(text):
            self._show_detail("GPU profile preview", text)
            if self._review("Create GPU profile", text, "Create profile"):
                self._run(command_argv(["device", "wizard", "create", *values]), lambda _out: self.refresh_profiles(), mutation=True)

        self._run(command_argv(["device", "wizard", "plan", *values]), preview)

    def edit_profile(self):
        name = self._need_profile()
        if not name:
            return
        # One read gives the editor a consistent view of guest, jail and
        # profile settings even if the background watcher was paused.
        def loaded(out):
            data = json.loads(out)
            if not isinstance(data, dict) or not all(
                    isinstance(data.get(key), list) for key in ("profiles", "guests", "jails")):
                raise ValueError("This host did not return the workspace inventory.")
            self._got_profiles(data["profiles"])
            self._got_guest_rows(data["guests"])
            self._got_jails(json.dumps(data["jails"]))
            row = next((item for item in data["profiles"] if item["PROFILE"] == name), None)
            if row is None:
                raise ValueError("This profile was removed. Select another profile.")
            self._edit_policy(row, data["guests"], data["jails"])
        self._run(command_argv(["watch", "-n", "1", "-j"]), loaded, key="profile-edit")

    def _edit_policy(self, row, guests, jails):
        name = row["PROFILE"]
        if (not re.fullmatch(r"[0-9]+-[0-9]+", row.get("REVISION", ""))
                or any(key not in row for key in ("START", "STOP", "JAIL_START", "JAIL_STOP"))
                or any(row.get(key) not in ("yes", "no") for key in ("SNAPSHOT", "QUIET"))):
            raise ValueError("Cannot edit incomplete workspace settings. Check the profile file.")
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Edit workspace · {name}")
        dialog.resize(610, 465)
        layout = QVBoxLayout(dialog)
        note = QLabel("Choose what happens when you apply this workspace. Saving changes does not start or stop anything.")
        note.setWordWrap(True)
        layout.addWidget(note)
        resources = QTableWidget(0, 4)
        resources.setHorizontalHeaderLabels(["Type", "Name", "Current state", "On apply"])
        resources.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        resources.verticalHeader().hide()
        resources.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        resources.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        actions = []
        for label, items, start, stop in (("Guest", guests, "START", "STOP"),
                                           ("Jail", jails, "JAIL_START", "JAIL_STOP")):
            states = {}
            for item in items:
                if (not isinstance(item, dict) or not isinstance(item.get("NAME"), str)
                        or not valid_identifier(item["NAME"]) or not isinstance(item.get("STATE"), str)):
                    raise ValueError("Invalid workspace resource inventory")
                states[item["NAME"]] = item["STATE"]
            starts, stops = row[start].split(), row[stop].split()
            if set(starts).intersection(stops):
                raise ValueError("This profile has conflicting start and stop rules.")
            # Keep existing action order and show missing assignments. A
            # temporarily absent resource must never silently lose its rule.
            for resource in dict.fromkeys([*starts, *stops, *sorted(states)]):
                if not valid_identifier(resource):
                    raise ValueError("Unsupported resource name in the profile file.")
                index = resources.rowCount()
                resources.insertRow(index)
                for column, value in enumerate((label, resource, states.get(resource, "Not configured"))):
                    resources.setItem(index, column, QTableWidgetItem(value))
                choice = QComboBox()
                choice.setAccessibleName(f"{label} {resource} on apply")
                choice.addItems(["Leave alone", "Start", "Stop"])
                choice.setCurrentIndex(1 if resource in starts else 2 if resource in stops else 0)
                if resource not in states:
                    choice.model().item(1).setEnabled(False)
                resources.setCellWidget(index, 3, choice)
                actions.append((resource, choice, start, stop))
        if actions:
            layout.addWidget(resources, 1)
        else:
            layout.addWidget(QLabel("No guests or jails are configured."), 1)
        snapshot = QCheckBox("Take a ZFS snapshot of assigned guests before switching")
        snapshot.setChecked(row["SNAPSHOT"] == "yes")
        quiet = QCheckBox("Quiet noncritical Plasma notifications while active")
        quiet.setChecked(row["QUIET"] == "yes")
        layout.addWidget(snapshot)
        layout.addWidget(quiet)
        if row.get("HANDOFF"):
            layout.addWidget(QLabel("Hardware assignments are managed in Devices → GPU wizard."))
        buttons = self._dialog_buttons(dialog, layout)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Save settings")
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = {key: [] for key in ("START", "STOP", "JAIL_START", "JAIL_STOP")}
        for resource, choice, start, stop in actions:
            if choice.currentIndex():
                values[start if choice.currentIndex() == 1 else stop].append(resource)
        args = ["profile", "configure", name, row["REVISION"],
                *(",".join(names) or "-" for names in values.values()),
                "yes" if snapshot.isChecked() else "no", "yes" if quiet.isChecked() else "no"]
        def saved(out):
            self.profile_feedback.setText(out.strip())
            self.profile_feedback.show()
        self._run(command_argv(args), saved, mutation=True)

    def show_profile(self):
        name = self._need_profile()
        if name:
            self._run(
                command_argv(["profile", "show", name]),
                lambda out, profile=name: self._show_detail(profile, out),
            )

    def check_profile(self):
        name = self._need_profile()
        if name:
            self._run(
                command_argv(["profile", "check", name]),
                lambda out, profile=name: self._show_detail(profile + " check", out),
            )

    def _profile_plan(self, name, apply=False):
        revision = next((row.get("REVISION") for row in self._profile_rows if row["PROFILE"] == name), None)
        self.profile_feedback.hide()
        self.profile_feedback.clear()
        self._detail_timer.stop()

        def preview(out):
            rows = parse_table(out)
            if not rows or any(not {"ACTION", "TARGET", "STATE", "DETAILS"} <= row.keys() for row in rows):
                raise ValueError("Incomplete workspace preview")
            body = "\n\n".join(f"{row['ACTION']} {row['TARGET']} ({row['STATE']})\n{row['DETAILS']}" for row in rows)
            self._show_detail(name + " plan", body)
            reasons = [row["DETAILS"].strip().lstrip("! ") for row in rows if row["STATE"] == "Blocked"]
            if reasons:
                self.profile_feedback.setText(f"Cannot apply {name}. " + "\n".join(reasons))
                self.profile_feedback.show()
                return
            if not apply:
                return
            if rows[-1]["TARGET"] != name or rows[-1]["STATE"] != "Ready":
                raise ValueError("Workspace readiness could not be confirmed")
            if rows[-1]["ACTION"] == "Profile":
                self.profile_feedback.setText(f"{name} is already active.")
                self.profile_feedback.show()
                self.refresh_profiles(quiet=True)
                return
            if rows[-1]["ACTION"] != "Validation":
                raise ValueError("Missing workspace validation")
            if self._review(f"Apply profile {name}", body, "Apply profile"):
                args = ["profile", "apply", name]
                if revision:
                    args.append(revision)
                self._run(command_argv(args), lambda out: self._show_detail(name + " result", out), mutation=True)
        self._run(command_argv(["profile", "plan", "-J", name]), preview)

    def plan_profile(self):
        name = self._need_profile()
        if name:
            self._profile_plan(name)

    def apply_profile(self):
        name = self._need_profile()
        if name:
            self.apply_named(name)

    def apply_named(self, name):
        if not valid_identifier(name):
            self._status.setText("Select a profile first")
            return
        self.search.clear()
        for row in range(self.profiles.rowCount()):
            if self.profiles.item(row, 0).text() == name:
                self.profiles.selectRow(row)
                break
        self._profile_plan(name, apply=True)

    def show_os(self):
        name = self._need_os()
        if name:
            self._run(
                command_argv(["os", "show", name]),
                lambda out, os_name=name: self._show_detail(os_name, out),
            )

    def show_versions(self):
        self._run(
            command_argv(["os", "versions"]),
            lambda out: self._show_detail("Versions", out),
        )

    def fetch_os(self):
        name = self._need_os()
        if name:
            if any(row.get("NAME") == name and row.get("KIND") == "recovery" for row in self._catalog_rows):
                self.show_os()
                return
            self._run(
                command_argv(["os", "fetch", name]),
                lambda out, os_name=name: self._show_detail(os_name + " fetch", out),
                mutation=True,
            )

    def install_os(self):
        name = self._need_os()
        if not name:
            return
        entry = next((row for row in self._catalog_rows if row.get("NAME") == name), None)
        if entry is None:
            return
        if entry.get("KIND") == "disk":
            self.deploy_os()
            return
        guest = self.guest_name.text().strip() or name
        if not valid_name(guest):
            self._status.setText("Guest names must begin and end with a letter or digit (2–231 characters)")
            return
        if any(row.get("NAME") == guest for row in self._guest_rows):
            if entry.get("KIND") == "recovery":
                self._status.setText("Recovery requires a new guest with a blank disk. Choose an unused name.")
                return
            prompt = f"Boot {guest} from the {name} installer? Its existing virtual disks will be present."
            if self._confirm("Install", prompt, danger=True):
                self._run(command_argv(["os", "install", name, guest]),
                          lambda _out: self._provisioned(guest, entry.get("CONSOLE") == "VNC"), mutation=True)
            return
        self._provision_dialog(entry, guest, cloud=False)

    def deploy_os(self):
        name = self._need_os()
        if not name:
            return
        cloud = next((row for row in self._catalog_rows if row.get("KIND") == "disk"
                      and row.get("NAME") in (name, name + "-cloud", name + "-arm64", name + "-cloud-arm64")), None)
        if cloud is None:
            self._status.setText("Select a catalog cloud image for deployment")
            return
        self._provision_dialog(cloud, self.guest_name.text().strip() or name, cloud=True)

    def _provision_dialog(self, entry, guest_name, cloud):
        dialog = QDialog(self)
        dialog.setWindowTitle(f"{'Deploy' if cloud else 'Install'} {entry['NAME']}")
        dialog.setMinimumWidth(520)
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        if entry.get("KIND") == "recovery":
            notice = QLabel("Experimental SteamOS recovery. Use Fetch for image instructions. "
                            "Recovery erases the selected disk. Choose the new virtual NVMe drive.")
            notice.setWordWrap(True)
            layout.addWidget(notice)
        guest = QLineEdit(guest_name)
        cpu = QSpinBox()
        limit = self._limits.get("MAX_VCPUS", "")
        max_cpu = int(limit) if limit.isdecimal() and 1 <= int(limit) <= 65535 else 65535
        cpu.setRange(1, max_cpu)
        default_cpu = entry.get("CPU", "2")
        defaults = (int(default_cpu) if default_cpu.isdecimal() else 2,
                    entry.get("MEMORY", "4G"), entry.get("DISK", "32G"))
        cpu.setValue(defaults[0])
        memory = QLineEdit(defaults[1])
        disk = QLineEdit(defaults[2])
        hardware = QComboBox()
        hardware.addItem("Catalog defaults", defaults)
        for label, resources in (("Workstation — 8 vCPU, 16G, 128G", (8, "16G", "128G")),
                                 ("High capacity — 16 vCPU, 32G, 256G", (16, "32G", "256G")),
                                 ("Large compute — 32 vCPU, 64G, 512G", (32, "64G", "512G"))):
            hardware.addItem(label, resources)
            hardware.model().item(hardware.count() - 1).setEnabled(resources[0] <= max_cpu)
        def apply_hardware(_index):
            count, ram, size = hardware.currentData()
            cpu.setValue(count)
            memory.setText(ram)
            disk.setText(size)
        hardware.currentIndexChanged.connect(apply_hardware)
        capacity = self._limits.get("MEMORY_BYTES", "")
        host_details = []
        if limit.isdecimal():
            host_details.append(f"{limit} vCPUs per VM")
        if capacity.isdecimal():
            host_details.append(f"{int(capacity) / (1024 ** 3):.1f} GiB host RAM")
        if host_details:
            layout.addWidget(QLabel("Host capacity · " + " · ".join(host_details)))
        datastore = QComboBox()
        datastore.setEditable(True)
        datastore.addItems(list(dict.fromkeys(["default", *[row["NAME"] for row in self._datastore_rows
                                                            if row.get("TYPE") in ("directory", "zfs") and row.get("PATH")]])))
        fast_storage = QCheckBox("Choose datastore by tier and available space")
        fast_storage.toggled.connect(lambda enabled: datastore.setDisabled(enabled))
        storage_preset = QComboBox()
        storage_preset.addItems(["Template default", "latency", "throughput"])
        backend = QComboBox()
        backend.addItem("Template network (switch)", "")
        backend.addItem("SLIRP — NAT and DHCP", "slirp")
        if self._limits.get("SLIRP") == "No":
            backend.model().item(1).setEnabled(False)
            backend.setToolTip(self._limits.get("SLIRP_DETAILS", "SLIRP is unavailable on this host"))
        forwards = QLineEdit("tcp:127.0.0.1:2222-:22" if cloud else "")
        forwards.setPlaceholderText("tcp:127.0.0.1:2222-:22;tcp:127.0.0.1:33890-:3389")
        forwards.setEnabled(False)
        network = QLineEdit()
        network.setPlaceholderText("DHCP (or ip=192.0.2.10/24;gateway4=192.0.2.1)")
        def select_backend(_index):
            nat = backend.currentData() == "slirp"
            forwards.setEnabled(nat)
            network.setPlaceholderText("DHCP (or ip=10.0.2.15/24;gateway4=10.0.2.2)" if nat else
                                       "DHCP (or ip=192.0.2.10/24;gateway4=192.0.2.1)")
        backend.currentIndexChanged.connect(select_backend)
        for label, widget in (("Guest", guest), ("Hardware", hardware), ("vCPUs", cpu), ("Memory", memory),
                              ("Disk", disk), ("Datastore", datastore), ("Network backend", backend),
                              ("Port forwarding", forwards)):
            form.addRow(label, widget)
        if cloud:
            key = QLineEdit()
            default_key = Path.home() / ".ssh/id_ed25519.pub"
            if default_key.is_file():
                key.setText(str(default_key))
            key.setPlaceholderText("Select an OpenSSH public key")
            key_row = QHBoxLayout()
            key_row.addWidget(key, 1)
            def choose_key():
                path, _ = QFileDialog.getOpenFileName(dialog, "Public SSH key", str(Path.home() / ".ssh"), "Public keys (*.pub);;All files (*)")
                if path:
                    key.setText(path)
            key_row.addWidget(self._button("Browse", choose_key))
            form.addRow("SSH public key", key_row)
            form.addRow("Network configuration", network)
        form.addRow("ZFS storage preset", storage_preset)
        layout.addLayout(form)
        layout.addWidget(fast_storage)
        if cloud:
            linked = QCheckBox("Reuse verified ZFS cloud base (linked clone)")
            start = QCheckBox("Start guest after deployment")
            start.setChecked(True)
            layout.addWidget(linked)
            layout.addWidget(start)
        else:
            open_console = QCheckBox("Open graphical console when the installer is ready")
            open_console.setChecked(entry.get("CONSOLE") == "VNC")
            layout.addWidget(open_console)
        self._dialog_buttons(dialog, layout)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        guest_name = guest.text().strip()
        if not valid_name(guest_name) or any(row.get("NAME") == guest_name for row in self._guest_rows):
            self._status.setText("Choose a valid, unused guest name")
            return
        args = ["os", "deploy" if cloud else "install", "-c", str(cpu.value()),
                "-m", memory.text().strip(), "-s", disk.text().strip()]
        args += ["-F"] if fast_storage.isChecked() else ["-d", datastore.currentText().strip() or "default"]
        if storage_preset.currentIndex():
            args += ["-P", storage_preset.currentText()]
        if backend.currentData() == "slirp":
            args += ["-b", "slirp"]
            if forwards.text().strip():
                args += ["-H", forwards.text().strip()]
        if cloud:
            path = Path(key.text().strip()).expanduser()
            if not path.is_file():
                self._status.setText("Choose a readable public SSH key")
                return
            args += ["-k", str(path.absolute())]
            if linked.isChecked():
                args.append("-L")
            if network.text().strip():
                args += ["-n", network.text().strip()]
            if not start.isChecked():
                args.append("-N")
        show_console = not cloud and open_console.isChecked()
        self._run(command_argv([*args, entry["NAME"], guest_name]),
                  lambda _out: self._provisioned(guest_name, show_console), mutation=True)

    def _provisioned(self, name, open_console=False):
        self._provision_selection = name
        self.search.clear()
        self.nav.setCurrentRow(0)
        if open_console:
            self._pending_consoles[name] = time.monotonic() + 90
            self._console_timer.start()
        self.refresh_guests(quiet=True)

    def _await_consoles(self, refresh=True):
        now = time.monotonic()
        for name, deadline in list(self._pending_consoles.items()):
            row = next((row for row in self._guest_rows if row.get("NAME") == name), {})
            endpoint = row.get("VNC", "")
            if state_kind(row.get("STATE", "")) in ("running", "bootloader") and vnc_target(endpoint):
                self._pending_consoles.pop(name)
                self._open_display(name, endpoint)
            elif now >= deadline:
                self._pending_consoles.pop(name)
                self._notify("Graphical console unavailable", name, warning=True)
                self._status.setText(f"No graphical console became available for {name}")
        if not self._pending_consoles:
            self._console_timer.stop()
        elif refresh:
            self.refresh_guests(quiet=True)

    def _dialog_buttons(self, dialog, layout):
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        return buttons

    def _review(self, title, text, action):
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.resize(640, 440)
        layout = QVBoxLayout(dialog)
        detail = QPlainTextEdit(text)
        detail.setReadOnly(True)
        layout.addWidget(detail, 1)
        buttons = self._dialog_buttons(dialog, layout)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(action)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setDefault(True)
        return dialog.exec() == QDialog.DialogCode.Accepted

    def _confirm(self, title, text, danger=False):
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning if danger else QMessageBox.Icon.Question)
        box.setWindowTitle(title)
        box.setText(text)
        box.setStandardButtons(
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        box.setDefaultButton(
            QMessageBox.StandardButton.No if danger else QMessageBox.StandardButton.Yes
        )
        return box.exec() == QMessageBox.StandardButton.Yes

    def _need_guest(self):
        name = selected_text(self.guests, "NAME")
        if not valid_name(name):
            self._status.setText("Select a guest first")
            return ""
        return name

    def _need_profile(self):
        name = selected_text(self.profiles, "PROFILE")
        if not valid_identifier(name):
            self._status.setText("Select a profile first")
            return ""
        return name

    def _need_os(self):
        name = selected_text(self.catalog, "NAME")
        if not valid_identifier(name):
            self._status.setText("Select an operating system first")
            return ""
        return name

    def _show_detail(self, title, text):
        self.detail_title.setText("Details — " + title)
        body = (text or "").rstrip()
        self.detail.setPlainText(body or "(no output)")

    def _mutation_pending(self):
        return bool(
            (self._job and self._job.mutation)
            or any(job.mutation for job in self._queue)
        )

    def _busy_text(self):
        extra = f" · {len(self._queue)} queued" if self._queue else ""
        return (self._current or "Running") + extra

    def _run(self, argv, after=None, *, key="", mutation=False, quiet=False):
        if mutation and self._mutation_pending():
            self._status.setText("Another VM operation is pending")
            return
        # Repeated refresh/selection requests can replace older reads.
        # Mutating jobs are never dropped or replaced by a refresh.
        job = Command(list(argv), after, key, mutation, quiet)
        if key:
            for index, queued in enumerate(self._queue):
                if queued.key == key:
                    self._queue[index] = job
                    return
        self._queue.append(job)
        self._sync_guest_actions()
        self._pump()

    def _start(self, job):
        self._job = job
        self._busy = True
        self._stdout = bytearray()
        self._stderr = bytearray()
        self._out_decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._err_decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._current = " ".join(job.argv)
        self._status.setText(self._busy_text())
        if not job.quiet:
            self.log.appendPlainText("$ " + self._current + "\n")
        self._proc.start(job.argv[0], job.argv[1:])
        self._proc.closeWriteChannel()
        self._sync_guest_actions()

    def _pump(self):
        if not self._busy and not self._completing and self._queue:
            self._start(self._queue.pop(0))

    def _append_output(self, text):
        if not text:
            return
        cursor = self.log.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text.replace("\r\n", "\n").replace("\r", "\n"))
        self.log.setTextCursor(cursor)
        self.log.ensureCursorVisible()

    def _read_out(self):
        data = bytes(self._proc.readAllStandardOutput())
        self._stdout.extend(data)
        if self._job and not self._job.quiet:
            self._append_output(self._out_decoder.decode(data))

    def _read_err(self):
        data = bytes(self._proc.readAllStandardError())
        self._stderr.extend(data)
        if self._job and not self._job.quiet:
            self._append_output(self._err_decoder.decode(data))

    def _failed(self, error):
        if error != QProcess.ProcessError.FailedToStart or not self._job:
            return
        self._complete(False, "", self._proc.errorString(), refresh=False)
        # Wait for Qt to finish emitting error notifications before reuse.
        QTimer.singleShot(0, self._pump)

    def _finished(self, code, status):
        if not self._job:
            return
        self._read_out()
        self._read_err()
        out = self._stdout.decode("utf-8", "replace")
        err = self._stderr.decode("utf-8", "replace")
        if not self._job.quiet:
            self._append_output(self._out_decoder.decode(b"", final=True))
            self._append_output(self._err_decoder.decode(b"", final=True))
        success = code == 0 and status == QProcess.ExitStatus.NormalExit
        if not success and not err.strip():
            err = f"Command exited {code}"
        authorization_failed = code in (126, 127)
        if authorization_failed:
            # A cancelled authorization or missing helper should not lead
            # to a succession of automatic authentication dialogs.
            self._queue = [job for job in self._queue if job.mutation]
        self._complete(success, out, err, refresh=not authorization_failed)
        QTimer.singleShot(0, self._pump)

    def _complete(self, success, out, err, refresh=True):
        job = self._job
        self._job = None
        self._busy = False
        self._completing = True
        if success and job.after:
            try:
                job.after(out)
            except (ValueError, RuntimeError, KeyError, TypeError) as error:
                success = False
                err = str(error)
        if not success:
            if job.key in ("profile-status", "profiles"):
                self._got_profile_status("")
            if job.key == "profiles":
                self._got_profiles([])
            if job.quiet or not refresh:
                self._poll_allowed = False
                self._inventory_ready = False
            message = err.strip() or "Command failed"
            self._last_status = message.splitlines()[-1]
            self._show_detail("Command failed", (out + "\n" + err).strip())
            if job.quiet:
                self.log.appendPlainText(message)
        elif not job.quiet and not self._busy:
            self._poll_allowed = self._auto_poll
            self._last_status = "Completed" if job.mutation else "Ready"
        if job.mutation:
            # A failed operation can also have changed guest state.
            if refresh and not self._busy:
                self.refresh_guests(quiet=True)
                self.refresh_profiles(quiet=True)
                if self.stack.currentIndex() == 3:
                    self.refresh_devices()
                elif self.stack.currentIndex() == 4:
                    self.refresh_snapshots(quiet=True)
                elif self.stack.currentIndex() in (1, 5):
                    self.refresh_jails(quiet=True)
            if not success:
                self._notify("VM operation failed", self._last_status, warning=True)
            elif "fetch" in job.argv:
                self._notify("Image download complete", job.argv[-1])
            elif "deploy" in job.argv or "install" in job.argv:
                self._notify("Guest provisioned", job.argv[-1])
            elif not self.isVisible() and not any(action in job.argv for action in ("start", "stop", "restart")):
                self._notify("Operation complete", self._current)
        if not self._busy:
            self._status.setText(self._last_status)
        self._completing = False
        self._sync_guest_actions()

    def _fill(self, table, rows, columns, select_column=None, select_value=None):
        changed = fill_table(table, rows, columns, select_column, select_value)
        if not changed:
            return
        if table in (self.guests, self.jails):
            self.paint_states(table)
        if table is self._current_table():
            filter_table(table, self.search.text())
        self._sync_guest_actions()

    def _got_guests(self, out):
        rows = parse_table(out)
        self._got_guest_rows(rows)

    def _got_guest_rows(self, rows):
        inventory_changed = not self._inventory_ready or self._guest_rows != rows
        self._guest_rows = rows
        self._inventory_ready = True
        if inventory_changed and self._profile_rows:
            self._render_profiles(self._active_profile)
        self._update_choices(self.perf_guest, ["Host (all)", *[row["NAME"] for row in rows]])
        states = {row.get("NAME", ""): state_kind(row.get("STATE", "")) for row in rows}
        self._notify_changes(self._guest_states, states, "Guest")
        self._guest_states = states
        self._fill(
            self.guests,
            rows,
            columns_for(rows, GUEST_COLUMNS),
            "NAME",
            self._provision_selection or selected_text(self.guests, "NAME"),
        )
        if self._provision_selection:
            for index in range(self.guests.rowCount()):
                if self.guests.item(index, 0).text() == self._provision_selection:
                    self.guests.selectRow(index)
                    self._provision_selection = ""
                    break
        for column in range(self.guests.columnCount()):
            label = self.guests.horizontalHeaderItem(column).text()
            endpoint_column = label in ("SSH_HOST", "SSH_PORT", "RDP_HOST", "RDP_PORT", "VNC_HOST", "VNC_PORT")
            self.guests.setColumnHidden(column, label in ("SSH_USER", "MOONLIGHT_APP") or
                                        (endpoint_column and not any(row.get(label, "-") not in ("-", "") for row in rows)))
        running = sum(1 for row in rows if state_kind(row.get("STATE", "")) == "running")
        self._summary.setText(f"{running} running · {len(rows)} guests")
        self._sync_guest_actions()
        self._await_consoles(refresh=False)

    def _notify(self, title, body, warning=False):
        if QSystemTrayIcon.isSystemTrayAvailable():
            icon = QSystemTrayIcon.MessageIcon.Warning if warning else QSystemTrayIcon.MessageIcon.Information
            self.tray.showMessage(title, body, icon)

    def _notify_changes(self, previous, current, resource):
        if previous is None:
            return
        for name, state in current.items():
            before = previous.get(name)
            if before == state:
                continue
            if state == "running":
                self._notify(f"{resource} started", name)
            elif state == "stopped":
                if before in ("starting", "bootloader", "rebooting"):
                    self._notify(f"{resource} stopped during startup", name, warning=True)
                else:
                    self._notify(f"{resource} stopped", name)
            elif state in ("stale", "orphaned"):
                self._notify(f"{resource} needs attention", name, warning=True)

    def _got_profile_status(self, out):
        text = out.strip() if isinstance(out, str) else ""
        old = self._active_profile
        self._active_profile = ""
        self._profile_needs_review = ""
        if isinstance(out, list) or text.startswith("["):
            rows = out if isinstance(out, list) else parse_table(text)
            row = rows[0] if len(rows) == 1 and isinstance(rows[0], dict) else {}
            name, state = row.get("PROFILE", ""), row.get("STATE")
            if not isinstance(name, str):
                name = ""
            if state == "Active" and valid_identifier(name):
                self._active_profile = name
                text = name
            elif state == "Degraded" and valid_identifier(name):
                self._profile_needs_review = name
                text = f"{name} (degraded)"
            elif state == "Inactive":
                text = "Choose profile…"
            else:
                text = ""
        elif text == "no profile is active":
            text = "Choose profile…"
        elif valid_identifier(text):
            self._active_profile = text
        else:
            text = ""
        text = text or "Profile status unavailable"
        self.profile_label.setText(text)
        self.profile_label.setAccessibleName("Switch workspace profile. " + text)
        self.tray.setToolTip("vm-bhyve — " + text)
        self._render_profiles(old)
        self.publish_session()

    def _got_profiles(self, out):
        rows = out if isinstance(out, list) else parse_table(out)
        if (not all(isinstance(row, dict) and all(isinstance(v, str) for v in row.values())
                    and valid_identifier(row.get("PROFILE", "")) for row in rows)
                or len({row["PROFILE"] for row in rows}) != len(rows)):
            raise ValueError("Invalid workspace inventory")
        if rows == self._profile_rows and self.profiles.columnCount():
            return
        self._profile_rows = rows
        self._update_choices(self.perf_profile, [row["PROFILE"] for row in rows])
        self._rebuild_quick(rows)
        self._render_profiles()
        self.publish_session()

    def _render_profiles(self, previous=""):
        rows = []
        live = {row["NAME"]: row.get("STATE", "") for row in self._guest_rows if "NAME" in row}
        for policy in self._profile_rows:
            name = policy["PROFILE"]
            def rules(start, stop, inventory=None):
                if start not in policy or stop not in policy:
                    return "Unknown"
                actions = []
                for key, verb in ((start, "Start"), (stop, "Stop")):
                    for target in policy[key].split():
                        if inventory is None:
                            actions.append(f"{verb} {target}")
                        elif target not in inventory:
                            if key == start:
                                actions.append(f"Missing {target}")
                        elif state_kind(inventory[target]) != ("running" if key == start else "stopped"):
                            actions.append(f"{verb} {target}")
                        else:
                            actions.append(f"{target} · {inventory[target]}")
                return " · ".join(actions) or "Unchanged"
            rows.append({"PROFILE": name, "DESCRIPTION": policy.get("DESCRIPTION", ""),
                         "STATE": ("Active" if name == self._active_profile else
                                   "Review" if name == self._profile_needs_review else "—"),
                         "NOTIFICATIONS": {"yes": "Quiet", "no": "Normal"}.get(policy.get("QUIET"), "Unknown"),
                         "GUESTS": rules("START", "STOP", live if self._inventory_ready else None),
                         "JAILS": rules("JAIL_START", "JAIL_STOP", getattr(self, "_jail_inventory", None))})
        current = self._active_profile or self._profile_needs_review
        selected = selected_text(self.profiles, "PROFILE")
        if not selected or (previous and selected == previous):
            selected = current or selected
        self._fill(self.profiles, rows, PROFILE_COLUMNS, "PROFILE", selected)
        for index in range(self.profiles.rowCount()):
            for column in (3, 4, 5):
                cell = self.profiles.item(index, column)
                cell.setToolTip(cell.text())
        if current and (not previous or self.perf_profile.currentText() == previous):
            if self.perf_profile.findText(current) >= 0 and current != previous:
                self.perf_profile.setCurrentText(current)
        if self._profile_needs_review:
            summary = f"{current} needs review. Saved rules or running resources changed. Preview before applying again."
        elif self._active_profile:
            summary = f"Active workspace · {current}"
        elif not rows:
            summary = "No workspace profiles available."
        else:
            summary = self.profile_label.text()
        self.profile_summary.setText(summary)

    def _rebuild_quick(self, rows):
        while self.quick_row.count():
            item = self.quick_row.takeAt(0)
            widget = item.widget()
            if widget is not None:
                if widget in self._mutation_controls:
                    self._mutation_controls.remove(widget)
                widget.deleteLater()
        by_name = {row.get("PROFILE", ""): row.get("DESCRIPTION", "") for row in rows}
        for name in QUICK_PROFILES:
            if name not in by_name or not valid_identifier(name):
                continue
            button = self._button(
                name.capitalize(),
                lambda _checked=False, profile=name: self.apply_named(profile),
                mutation=True,
            )
            tip = by_name.get(name) or ""
            if tip and tip != "-":
                button.setToolTip(tip)
            self.quick_row.addWidget(button)
        self.quick_row.addStretch(1)

    def _got_catalog(self, out):
        rows = parse_table(out)
        self._catalog_rows = rows
        self._fill(self.catalog, rows, columns_for(rows, CATALOG_COLUMNS), "NAME", selected_text(self.catalog, "NAME"))

    def _got_limits(self, out):
        rows = parse_table(out)
        self._limits = rows[0] if rows else {}

    def _got_datastores(self, out):
        self._datastore_rows = parse_table(out)

    def _got_switches(self, out):
        self._switch_rows = parse_table(out)

    def _got_devices(self, out):
        rows = parse_table(out)
        self._fill(self.devices, rows, columns_for(rows, DEVICE_COLUMNS))

    def _got_device_groups(self, out):
        rows = parse_table(out)
        self._fill(self.devices, rows, columns_for(rows, GROUP_COLUMNS))

    def _got_snapshots(self, out):
        rows = parse_table(out)
        for row in rows:
            try:
                row["CREATED"] = datetime.fromtimestamp(int(row["CREATED"])).strftime("%Y-%m-%d %H:%M:%S")
            except (KeyError, ValueError, OverflowError, OSError):
                pass
        self._fill(self.snapshots, rows, columns_for(rows, SNAPSHOT_COLUMNS), "SNAPSHOT", selected_text(self.snapshots, "SNAPSHOT"))

    def _got_jails(self, out):
        rows = parse_table(out)
        self._jail_inventory = {row["NAME"]: row.get("STATE", "") for row in rows if "NAME" in row}
        if self._profile_rows:
            self._render_profiles(self._active_profile)
        states = {row.get("NAME", ""): state_kind(row.get("STATE", "")) for row in rows}
        self._notify_changes(self._jail_states, states, "Jail")
        self._jail_states = states
        self._fill(self.jails, rows, columns_for(rows, JAIL_COLUMNS), "NAME", selected_text(self.jails, "NAME"))

    def _got_diagnostics(self, out):
        rows = parse_table(out)
        self._fill(self.diagnostics, rows, columns_for(rows, DOCTOR_COLUMNS))

    def _then_refresh_guests(self, _out):
        self.refresh_guests(quiet=True)


def run(argv):
    parser = argparse.ArgumentParser(prog=argv[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--tray", action="store_true")
    group.add_argument("--profile")
    group.add_argument("--open", dest="guest")
    group.add_argument("--page", choices=("guests", "profiles", "devices", "diagnostics", "performance"))
    args = parser.parse_args(argv[1:])
    if args.profile and not valid_identifier(args.profile) or args.guest and not valid_name(args.guest):
        return 64
    action, value = (("tray", "") if args.tray else ("profile", args.profile) if args.profile
                     else ("open", args.guest) if args.guest else ("show", args.page or "guests"))
    app = QApplication([argv[0]])
    app.setApplicationName("vm-bhyve")
    app.setDesktopFileName("vm-bhyve")
    app.setQuitOnLastWindowClosed(False)
    bus = QDBusConnection.sessionBus()
    if bus.isConnected() and bus.interface().isServiceRegistered(SERVICE).value():
        return 0 if send_activation(bus, action, value) else 1
    window = MainWindow(initial_refresh=False)
    bridge = SessionBridge(window, bus)
    if bus.isConnected():
        if not bridge.register():
            return 0 if send_activation(bus, action, value) else 1
        window.session_bridge = bridge
        app.aboutToQuit.connect(bridge.close)
    tray_only = args.tray and QSystemTrayIcon.isSystemTrayAvailable()
    if tray_only:
        if window._auto_poll:
            window.refresh_guests(quiet=True)
            window.refresh_profiles(quiet=True)
            window._run(command_argv(["profile", "list", "-J"]), window._got_profiles, key="profiles", quiet=True)
        window._poll()
    else:
        window.present()
        if action != "tray":
            bridge.activate(action, value)
    return app.exec()
