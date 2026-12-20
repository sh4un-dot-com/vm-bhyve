# SPDX-License-Identifier: BSD-2-Clause
# SPDX-FileCopyrightText: 2026 vm-bhyve contributors
"""Plasma window, system menu target, and system tray icon."""

import shutil
import subprocess

from PySide6.QtCore import QEvent, QSize, Qt, QProcess, QTimer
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
)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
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
    columns_for,
    command_argv,
    guest_actions,
    interactive_argv,
    parse_table,
    row_visible,
    state_kind,
    valid_name,
    valid_snap,
)

SERVER_NAME = "vm-bhyve-plasma"

ABOUT_HTML = """
<p><b>vm-bhyve</b> manages FreeBSD bhyve guests on a KDE desktop.</p>
<p>The window and the tray icon call the <tt>vm</tt> command. A profile
apply stops one set of guests, hands the named PCI devices to
<tt>ppt</tt>, and starts the next guest. The gaming guest's picture
comes from the GPU's own outputs. The low-latency input path is a whole
USB controller in that profile.</p>
<p>The install catalog stores the current image for each named system.
Windows 11 is saved by hand. The windows11 template starts swtpm for
TPM 2.0. Secure Boot keys are the ones shipped in the bhyve UEFI
firmware.</p>
<p>Stock FreeBSD 15.x still has passthrough gaps: No Snoop, the hypervisor
CPUID check, the Blackwell GSP reboot hang, and PCI config snapshotted
before FLR finishes. This window does not patch those.</p>
"""

# Light text, then dark text. Chosen so a Running row stays readable on
# Breeze and on Breeze Dark without painting the whole row.
STATE_COLORS = {
    "running": ("#1a7f37", "#3fb950"),
    "stopped": ("#57606a", "#8b949e"),
    "suspended": ("#9a6700", "#d4a72c"),
    "locked": ("#cf222e", "#ff7b72"),
    "other": ("#57606a", "#8b949e"),
}

GUEST_COLUMNS = [
    "NAME",
    "DATASTORE",
    "LOADER",
    "CPU",
    "MEMORY",
    "VNC",
    "AUTO",
    "%CPU",
    "RSZ",
    "UPTIME",
    "STATE",
    "TAGS",
]
PROFILE_COLUMNS = ["PROFILE", "DESCRIPTION"]
CATALOG_COLUMNS = ["NAME", "TEMPLATE", "DISK", "DESCRIPTION"]
DEVICE_COLUMNS = ["DEVICE", "BSF", "PPT", "GROUP", "OWNER", "DESCRIPTION"]
GROUP_COLUMNS = ["GROUP", "MEMBERS"]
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
    table.blockSignals(True)
    table.setSortingEnabled(False)
    table.clear()
    table.setColumnCount(len(columns))
    table.setHorizontalHeaderLabels(columns)
    table.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, key in enumerate(columns):
            item = QTableWidgetItem(row.get(key, ""))
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            table.setItem(r, c, item)
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    if columns:
        header.setSectionResizeMode(len(columns) - 1, QHeaderView.ResizeMode.Stretch)
    if select_column and select_value and select_column in columns:
        for r, row in enumerate(rows):
            if row.get(select_column, "") == select_value:
                table.selectRow(r)
                break
    table.setSortingEnabled(True)
    table.blockSignals(False)


def selected_text(table, column):
    row = table.currentRow()
    if row < 0:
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


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("vm-bhyve")
        self.setWindowIcon(app_icon())
        self.resize(1120, 740)
        self.setMinimumSize(860, 560)
        self._proc = QProcess(self)
        self._stdout = bytearray()
        self._stderr = bytearray()
        self._busy = False
        self._start_error = False
        self._after = None
        self._queue = []
        self._current = ""
        self._chain = False
        self._keep_guest = ""
        self._device_mode = "list"
        self._controls = {}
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
        self.guest_name = QLineEdit()
        self.guest_name.setPlaceholderText("guest name, or leave blank to use the catalog name")
        self.profile_label = QLabel("no profile is active")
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
        auth = QPushButton("Authorize doas")
        auth.setToolTip("Open a terminal so doas can ask for a password once")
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
        self._sync_guest_actions()
        self.nav.setCurrentRow(0)
        self.refresh_all()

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

    def _button(self, label, slot):
        button = QPushButton(label)
        button.clicked.connect(_ignore_args(slot))
        return button

    def _make_guest_actions(self):
        specs = (
            ("start", "Start", self.start_guest),
            ("stop", "Stop", self.stop_guest),
            ("restart", "Restart", self.restart_guest),
            ("suspend", "Suspend", self.suspend_guest),
            ("console", "Console", self.console_guest),
            ("info", "Info", self.info_guest),
            ("snapshot", "Snapshot", self.snapshot_guest),
            ("reset", "Reset", self.reset_guest),
            ("poweroff", "Power off", self.poweroff_guest),
            ("rollback", "Rollback", self.rollback_guest),
            ("destroy", "Destroy", self.destroy_guest),
        )
        tips = {
            "start": "Start the guest in the background",
            "stop": "ACPI shutdown. A guest stuck in the bootloader needs Power off",
            "restart": "Stop the guest, then start it",
            "suspend": "Save the guest state",
            "console": "Open the guest console in a terminal",
            "info": "Show vm info for the guest",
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
        for key in ("reset", "poweroff", "rollback", "destroy"):
            more_menu.addAction(self._controls[key]["action"])
        self.more.setMenu(more_menu)
        layout.addLayout(
            self._row(
                self._button("Refresh", self.refresh_guests),
                self.runtime,
                self._guest_button("start"),
                self._guest_button("stop"),
                self._guest_button("restart"),
                self._guest_button("suspend"),
                self._guest_button("console"),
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
        note = QLabel(
            "Apply stops the current guests, moves the PCI devices named "
            "in the profile, and starts the next guest. Gaming mode uses "
            "the GPU's own outputs and one whole USB controller."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        self.quick_row = QHBoxLayout()
        self.quick_row.setSpacing(8)
        layout.addLayout(self.quick_row)
        layout.addLayout(
            self._row(
                self._button("Refresh", self.refresh_profiles),
                self._button("Show", self.show_profile),
                self._button("Check", self.check_profile),
                self._button("Apply", self.apply_profile),
            )
        )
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
                self._button("Fetch", self.fetch_os),
                self._button("Install", self.install_os),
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
            )
        )
        layout.addWidget(self.devices, 1)
        return page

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
        menu = QMenu()
        open_action = QAction("Open vm-bhyve", self)
        open_action.triggered.connect(_ignore_args(self.present))
        refresh_action = QAction("Refresh", self)
        refresh_action.triggered.connect(_ignore_args(self.refresh_all))
        desktop_action = QAction("Apply desktop", self)
        desktop_action.triggered.connect(
            lambda _checked=False: self.apply_named("desktop")
        )
        gaming_action = QAction("Apply gaming", self)
        gaming_action.triggered.connect(
            lambda _checked=False: self.apply_named("gaming")
        )
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(_ignore_args(QApplication.quit))
        menu.addAction(open_action)
        menu.addAction(refresh_action)
        menu.addSeparator()
        menu.addAction(desktop_action)
        menu.addAction(gaming_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()

    def _paint_profile_chip(self):
        pal = self.palette()
        bg = pal.color(QPalette.ColorRole.Highlight)
        fg = pal.color(QPalette.ColorRole.HighlightedText)
        self.profile_label.setStyleSheet(
            "QLabel {"
            f"background-color: {bg.name()};"
            f"color: {fg.name()};"
            "padding: 4px 12px;"
            "border-radius: 11px;"
            "font-weight: 600;"
            "}"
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
        titles = ["Guests", "Profiles", "Catalog", "Devices", "About"]
        self.page_title.setText(titles[index])
        self.search.setEnabled(index != 4)
        self.detail_split.setVisible(index != 4)
        self._apply_search()
        if index == 3 and self.devices.rowCount() == 0:
            self.refresh_devices()
        if index == 0:
            self._sync_guest_actions()

    def _apply_search(self):
        table = self._current_table()
        if table is not None:
            filter_table(table, self.search.text())

    def _current_table(self):
        tables = [self.guests, self.profiles, self.catalog, self.devices, None]
        index = self.stack.currentIndex()
        if index < 0 or index >= len(tables):
            return None
        return tables[index]

    def _row_selected(self):
        if self.stack.currentIndex() == 0:
            self._sync_guest_actions()
        self._detail_timer.start()

    def _selection_detail(self):
        index = self.stack.currentIndex()
        if index == 0:
            name = selected_text(self.guests, "NAME")
            if valid_name(name):
                self._run(
                    command_argv(["info", name]),
                    lambda out, guest=name: self._show_detail(guest, out),
                )
        elif index == 1:
            name = selected_text(self.profiles, "PROFILE")
            if valid_name(name):
                self._run(
                    command_argv(["profile", "show", name]),
                    lambda out, profile=name: self._show_detail(profile, out),
                )

    def _guest_menu(self, pos):
        index = self.guests.indexAt(pos)
        if index.isValid():
            self.guests.selectRow(index.row())
        menu = QMenu(self)
        for key in ("start", "stop", "restart", "suspend", "console", "info", "snapshot"):
            menu.addAction(self._controls[key]["action"])
        menu.addSeparator()
        for key in ("reset", "poweroff", "rollback", "destroy"):
            menu.addAction(self._controls[key]["action"])
        menu.exec(self.guests.viewport().mapToGlobal(pos))

    def _sync_guest_actions(self):
        name = selected_text(self.guests, "NAME")
        selected = valid_name(name)
        state = selected_text(self.guests, "STATE") if selected else ""
        flags = guest_actions(state, selected)
        for key, enabled in flags.items():
            entry = self._controls.get(key)
            if entry is None:
                continue
            entry["action"].setEnabled(enabled)
            button = entry.get("button")
            if button is not None:
                button.setEnabled(enabled)
        self.more.setEnabled(selected)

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

    def closeEvent(self, event):
        if self.tray.isVisible():
            self.hide()
            event.ignore()
            return
        event.accept()

    def authorize(self):
        self._terminal(interactive_argv(["version"]))

    def console_guest(self):
        name = self._need_guest()
        if not name:
            return
        self._terminal(interactive_argv(["console", name]))

    def _terminal(self, argv):
        if shutil.which("konsole"):
            subprocess.Popen(["konsole", "--separate", "-e", *argv])
            self._status.setText("Opened Konsole")
            return
        if shutil.which("xterm"):
            subprocess.Popen(["xterm", "-e", *argv])
            self._status.setText("Opened xterm")
            return
        self._status.setText("Install konsole or xterm to authorize doas and open a console")

    def _catalog_picked(self):
        name = selected_text(self.catalog, "NAME")
        if valid_name(name) and not self.guest_name.text().strip():
            self.guest_name.setText(name)

    def refresh_current(self):
        index = self.stack.currentIndex()
        actions = [
            self.refresh_guests,
            self.refresh_profiles,
            self.refresh_catalog,
            self.refresh_devices,
            lambda: None,
        ]
        if 0 <= index < len(actions):
            actions[index]()

    def refresh_all(self):
        self._chain = True
        self.refresh_guests()

    def refresh_guests(self):
        self._keep_guest = selected_text(self.guests, "NAME")
        args = ["list", "-v"] if self.runtime.isChecked() else ["list"]
        self._run(command_argv(args), self._got_guests)

    def refresh_profiles(self):
        self._run(command_argv(["profile", "status"]), self._got_profile_status)

    def refresh_catalog(self):
        self._run(command_argv(["os", "list"]), self._got_catalog)

    def refresh_devices(self):
        if self._device_mode == "groups":
            self._run(command_argv(["device", "groups"]), self._got_device_groups)
        else:
            self._run(command_argv(["device", "list"]), self._got_devices)

    def _set_device_mode(self, mode):
        self.dev_list_btn.setChecked(mode == "list")
        self.dev_groups_btn.setChecked(mode == "groups")
        if mode == self._device_mode and self.devices.rowCount() > 0:
            return
        self._device_mode = mode
        self.refresh_devices()

    def start_guest(self):
        name = self._need_guest()
        if name:
            self._run(command_argv(["start", name]), self._then_refresh_guests)

    def stop_guest(self):
        name = self._need_guest()
        if name:
            self._run(command_argv(["stop", name]), self._then_refresh_guests)

    def restart_guest(self):
        name = self._need_guest()
        if name:
            self._run(command_argv(["restart", name]), self._then_refresh_guests)

    def suspend_guest(self):
        name = self._need_guest()
        if name:
            self._run(command_argv(["suspend", name]), self._then_refresh_guests)

    def poweroff_guest(self):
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
        self._run(command_argv(["poweroff", "-f", name]), self._then_refresh_guests)

    def reset_guest(self):
        name = self._need_guest()
        if not name:
            return
        if not self._confirm("Reset", f"Force reset {name}?", danger=True):
            return
        self._run(command_argv(["reset", "-f", name]), self._then_refresh_guests)

    def destroy_guest(self):
        name = self._need_guest()
        if not name:
            return
        if not self._confirm(
            "Destroy guest",
            f"Destroy {name} and its disks? This cannot be undone.",
            danger=True,
        ):
            return
        self._run(command_argv(["destroy", "-f", name]), self._then_refresh_guests)

    def snapshot_guest(self):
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
        )

    def rollback_guest(self):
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
        )

    def info_guest(self):
        name = self._need_guest()
        if name:
            self._run(
                command_argv(["info", name]),
                lambda out, guest=name: self._show_detail(guest, out),
            )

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

    def apply_profile(self):
        name = self._need_profile()
        if name:
            self.apply_named(name)

    def apply_named(self, name):
        if not valid_name(name):
            self._status.setText("Select a profile first")
            return
        if not self._confirm(
            "Apply profile",
            f"Apply profile {name}? This stops the current guests, moves the "
            "PCI devices named in the profile, and starts the next guest.",
        ):
            return
        self._run(command_argv(["profile", "apply", name]), self._then_refresh_profiles)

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
            self._run(
                command_argv(["os", "fetch", name]),
                lambda out, os_name=name: self._show_detail(os_name + " fetch", out),
            )

    def install_os(self):
        name = self._need_os()
        if not name:
            return
        guest = self.guest_name.text().strip() or name
        if not valid_name(guest):
            self._status.setText(
                "Guest name must be lowercase letters, digits, dot, underscore, or hyphen"
            )
            return
        if not self._confirm(
            "Install",
            f"Create {guest} from {name} and boot the installer?\n\n"
            "The image downloads first. Windows 11 still needs the ISO saved by hand. "
            "The window stays open. Other vm commands wait until this one finishes.",
        ):
            return
        self._run(
            command_argv(["os", "install", name, guest]),
            self._then_refresh_guests,
        )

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
        if not valid_name(name):
            self._status.setText("Select a profile first")
            return ""
        return name

    def _need_os(self):
        name = selected_text(self.catalog, "NAME")
        if not valid_name(name):
            self._status.setText("Select an operating system first")
            return ""
        return name

    def _show_detail(self, title, text):
        self.detail_title.setText("Details — " + title)
        body = (text or "").rstrip()
        self.detail.setPlainText(body or "(no output)")

    def _busy_text(self):
        extra = f" · {len(self._queue)} queued" if self._queue else ""
        return (self._current or "Running") + extra

    def _run(self, argv, after):
        if self._busy:
            if len(self._queue) >= 12:
                self._queue.pop(0)
            self._queue.append((list(argv), after))
            self._status.setText(self._busy_text())
            return
        self._start(argv, after)

    def _start(self, argv, after):
        if not argv or not argv[0]:
            self._pump()
            return
        self._busy = True
        self._start_error = False
        self._after = after
        self._stdout = bytearray()
        self._stderr = bytearray()
        self._current = " ".join(argv)
        self._status.setText(self._busy_text())
        self.log.appendPlainText("$ " + self._current)
        self._proc.start(argv[0], argv[1:])

    def _pump(self):
        if self._busy or not self._queue:
            if not self._busy and not self._queue:
                self._status.setText("Ready")
            return
        argv, after = self._queue.pop(0)
        self._start(argv, after)

    def _read_out(self):
        self._stdout.extend(bytes(self._proc.readAllStandardOutput()))

    def _read_err(self):
        self._stderr.extend(bytes(self._proc.readAllStandardError()))

    def _failed(self, error):
        if error != QProcess.ProcessError.FailedToStart or not self._busy:
            return
        self._busy = False
        self._start_error = True
        self._after = None
        self._status.setText("Could not start the command. Install doas, or run as root.")
        self.log.appendPlainText("failed to start")
        self._pump()

    def _finished(self, code, _status):
        if self._start_error:
            self._start_error = False
            return
        self._busy = False
        out = self._stdout.decode("utf-8", "replace")
        err = self._stderr.decode("utf-8", "replace")
        if out.strip():
            self.log.appendPlainText(out.rstrip())
        if err.strip():
            self.log.appendPlainText(err.rstrip())
        body = out.rstrip()
        if err.strip():
            body = (body + "\n" + err.rstrip()).strip()
        callback = self._after
        self._after = None
        if code == 0 and callback is not None:
            callback(out)
        elif code != 0:
            self._status.setText(
                f"Command exited {code}. Authorize doas if this was a permission prompt."
            )
            self._show_detail("Command failed", body or f"exit {code}")
        if not self._busy:
            self._pump()

    def _fill(self, table, rows, columns, select_column=None, select_value=None):
        fill_table(table, rows, columns, select_column, select_value)
        if table is self.guests:
            self.paint_states(table)
        if table is self._current_table():
            filter_table(table, self.search.text())

    def _got_guests(self, out):
        rows = parse_table(out)
        self._fill(
            self.guests,
            rows,
            columns_for(rows, GUEST_COLUMNS),
            "NAME",
            self._keep_guest,
        )
        running = sum(1 for row in rows if state_kind(row.get("STATE", "")) == "running")
        self._summary.setText(f"{running} running · {len(rows)} guests")
        self._sync_guest_actions()
        if self._chain:
            self.refresh_profiles()

    def _got_profile_status(self, out):
        text = out.strip() or "no profile is active"
        line = text.splitlines()[-1]
        self.profile_label.setText(line)
        self.tray.setToolTip("vm-bhyve — " + line)
        self._run(command_argv(["profile", "list"]), self._got_profiles)

    def _got_profiles(self, out):
        rows = parse_table(out)
        self._fill(self.profiles, rows, columns_for(rows, PROFILE_COLUMNS))
        self._rebuild_quick(rows)
        if self._chain:
            self._chain = False
            self.refresh_catalog()

    def _rebuild_quick(self, rows):
        while self.quick_row.count():
            item = self.quick_row.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        by_name = {row.get("PROFILE", ""): row.get("DESCRIPTION", "") for row in rows}
        for name in QUICK_PROFILES:
            if name not in by_name or not valid_name(name):
                continue
            button = self._button(
                name.capitalize(),
                lambda _checked=False, profile=name: self.apply_named(profile),
            )
            tip = by_name.get(name) or ""
            if tip and tip != "-":
                button.setToolTip(tip)
            self.quick_row.addWidget(button)
        self.quick_row.addStretch(1)

    def _got_catalog(self, out):
        rows = parse_table(out)
        self._fill(self.catalog, rows, columns_for(rows, CATALOG_COLUMNS))

    def _got_devices(self, out):
        rows = parse_table(out)
        self._fill(self.devices, rows, columns_for(rows, DEVICE_COLUMNS))

    def _got_device_groups(self, out):
        rows = parse_table(out)
        self._fill(self.devices, rows, columns_for(rows, GROUP_COLUMNS))

    def _then_refresh_guests(self, _out):
        self.refresh_guests()

    def _then_refresh_profiles(self, _out):
        self.refresh_profiles()


def _wake_running():
    sock = QLocalSocket()
    sock.connectToServer(SERVER_NAME)
    if not sock.waitForConnected(400):
        return False
    sock.write(b"show\n")
    sock.flush()
    sock.waitForBytesWritten(400)
    sock.disconnectFromServer()
    return True


def run(argv):
    app = QApplication(argv)
    app.setApplicationName("vm-bhyve")
    app.setDesktopFileName("vm-bhyve")
    app.setQuitOnLastWindowClosed(False)
    if _wake_running():
        return 0
    server = QLocalServer()
    QLocalServer.removeServer(SERVER_NAME)
    server.listen(SERVER_NAME)
    window = MainWindow()
    server.newConnection.connect(lambda: _accept(server, window))
    if "--tray" in argv and window.tray.isVisible():
        window.hide()
    else:
        window.show()
    return app.exec()


def _accept(server, window):
    sock = server.nextPendingConnection()
    if sock is None:
        return
    sock.waitForReadyRead(200)
    window.present()
    sock.disconnectFromServer()
