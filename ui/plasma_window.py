# SPDX-License-Identifier: BSD-2-Clause
# SPDX-FileCopyrightText: 2026 vm-bhyve contributors
"""Plasma window, system menu target, and system tray icon."""

import shutil
import subprocess

from PySide6.QtCore import Qt, QProcess
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStatusBar,
    QSystemTrayIcon,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from vm_bhyve_plasma import command_argv, interactive_argv, parse_table, valid_name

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


def fill_table(table, rows, columns):
    table.clear()
    table.setColumnCount(len(columns))
    table.setHorizontalHeaderLabels(columns)
    table.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, key in enumerate(columns):
            item = QTableWidgetItem(row.get(key, ""))
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            table.setItem(r, c, item)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    if columns:
        table.horizontalHeader().setSectionResizeMode(
            len(columns) - 1, QHeaderView.ResizeMode.Stretch
        )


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


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("vm-bhyve")
        self.setWindowIcon(app_icon())
        self.resize(980, 680)
        self._proc = QProcess(self)
        self._stdout = bytearray()
        self._stderr = bytearray()
        self._busy = False
        self._after = None
        self._proc.readyReadStandardOutput.connect(self._read_out)
        self._proc.readyReadStandardError.connect(self._read_err)
        self._proc.finished.connect(self._finished)
        self._proc.errorOccurred.connect(self._failed)

        self.guests = self._table()
        self.profiles = self._table()
        self.catalog = self._table()
        self.devices = self._table()
        self.guest_name = QLineEdit()
        self.guest_name.setPlaceholderText("guest name for install")
        self.profile_label = QLabel("Profile: …")
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(400)
        self.log.setFixedHeight(150)

        tabs = QTabWidget()
        tabs.addTab(self._guests_tab(), "Guests")
        tabs.addTab(self._profiles_tab(), "Profiles")
        tabs.addTab(self._catalog_tab(), "Catalog")
        tabs.addTab(self._devices_tab(), "Devices")
        tabs.addTab(self._about_tab(), "About")
        tabs.currentChanged.connect(self._tab_changed)
        self._tabs = tabs

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.addWidget(self.profile_label)
        layout.addWidget(tabs, 1)
        layout.addWidget(QLabel("Command output"))
        layout.addWidget(self.log)
        self.setCentralWidget(root)

        status = QStatusBar()
        self.setStatusBar(status)
        self._status = QLabel("Ready")
        status.addWidget(self._status, 1)
        auth = QPushButton("Authorize doas")
        auth.clicked.connect(self.authorize)
        status.addPermanentWidget(auth)

        self._build_tray()
        self.refresh_all()

    def _table(self):
        table = QTableWidget()
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        return table

    def _row(self, *buttons):
        bar = QHBoxLayout()
        for button in buttons:
            bar.addWidget(button)
        bar.addStretch(1)
        return bar

    def _button(self, label, slot):
        button = QPushButton(label)
        button.clicked.connect(slot)
        return button

    def _guests_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addLayout(self._row(
            self._button("Refresh", self.refresh_guests),
            self._button("Start", self.start_guest),
            self._button("Stop", self.stop_guest),
            self._button("Power off", self.poweroff_guest),
            self._button("Console", self.console_guest),
        ))
        layout.addWidget(self.guests)
        return page

    def _profiles_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        note = QLabel(
            "Apply stops the current guests, moves the PCI devices named "
            "in the profile, and starts the next guest. Gaming mode uses "
            "the GPU's own outputs."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addLayout(self._row(
            self._button("Refresh", self.refresh_profiles),
            self._button("Check", self.check_profile),
            self._button("Apply", self.apply_profile),
        ))
        layout.addWidget(self.profiles)
        return page

    def _catalog_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addLayout(self._row(
            self._button("Refresh", self.refresh_catalog),
            self._button("Show", self.show_os),
            self._button("Versions", self.show_versions),
            self._button("Fetch", self.fetch_os),
            self._button("Install", self.install_os),
        ))
        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("Guest name"))
        name_row.addWidget(self.guest_name, 1)
        layout.addLayout(name_row)
        layout.addWidget(self.catalog)
        self.catalog.itemSelectionChanged.connect(self._catalog_picked)
        return page

    def _devices_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addLayout(self._row(self._button("Refresh", self.refresh_devices)))
        layout.addWidget(self.devices)
        return page

    def _about_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        label = QLabel(ABOUT_HTML)
        label.setWordWrap(True)
        label.setOpenExternalLinks(True)
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.addWidget(label)
        layout.addStretch(1)
        return page

    def _build_tray(self):
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip("vm-bhyve")
        menu = QMenu()
        open_action = QAction("Open vm-bhyve", self)
        open_action.triggered.connect(self.present)
        refresh_action = QAction("Refresh", self)
        refresh_action.triggered.connect(self.refresh_all)
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(QApplication.quit)
        menu.addAction(open_action)
        menu.addAction(refresh_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()

    def _tab_changed(self, index):
        if self._tabs.tabText(index) == "Devices" and self.devices.rowCount() == 0:
            self.refresh_devices()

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
        argv = interactive_argv(["version"])
        self._terminal(argv)

    def console_guest(self):
        name = selected_text(self.guests, "NAME")
        if not valid_name(name):
            self._status.setText("Select a guest first")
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

    def refresh_all(self):
        self.refresh_guests()

    def refresh_guests(self):
        self._run(command_argv(["list"]), self._got_guests)

    def refresh_profiles(self):
        self._run(command_argv(["profile", "status"]), self._got_profile_status)

    def refresh_catalog(self):
        self._run(command_argv(["os", "list"]), self._got_catalog)

    def refresh_devices(self):
        self._run(command_argv(["device", "list"]), self._got_devices)

    def start_guest(self):
        name = self._need_guest()
        if name:
            self._run(command_argv(["start", name]), self._then_refresh_guests)

    def stop_guest(self):
        name = self._need_guest()
        if name:
            self._run(command_argv(["stop", name]), self._then_refresh_guests)

    def poweroff_guest(self):
        name = self._need_guest()
        if not name:
            return
        answer = QMessageBox.question(
            self,
            "Power off",
            f"Force power off {name}? A guest still in the bootloader is destroyed.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._run(command_argv(["poweroff", "-f", name]), self._then_refresh_guests)

    def check_profile(self):
        name = self._need_profile()
        if name:
            self._run(command_argv(["profile", "check", name]), None)

    def apply_profile(self):
        name = self._need_profile()
        if not name:
            return
        answer = QMessageBox.question(
            self,
            "Apply profile",
            f"Apply profile {name}? This stops the current guests, moves the "
            "PCI devices named in the profile, and starts the next guest.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._run(command_argv(["profile", "apply", name]), self._then_refresh_profiles)

    def show_os(self):
        name = self._need_os()
        if name:
            self._run(command_argv(["os", "show", name]), None)

    def show_versions(self):
        self._run(command_argv(["os", "versions"]), None)

    def fetch_os(self):
        name = self._need_os()
        if name:
            self._run(command_argv(["os", "fetch", name]), None)

    def install_os(self):
        name = self._need_os()
        guest = self.guest_name.text().strip() or name
        if not name:
            return
        if not valid_name(guest):
            self._status.setText("Guest name must be lowercase letters, digits, dot, underscore, or hyphen")
            return
        self._run(command_argv(["os", "install", name, guest]), self._then_refresh_guests)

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

    def _run(self, argv, after):
        if self._busy:
            self._status.setText("A command is still running")
            return
        if not argv or not argv[0]:
            return
        self._busy = True
        self._after = after
        self._stdout = bytearray()
        self._stderr = bytearray()
        shown = " ".join(argv)
        self._status.setText(shown)
        self.log.appendPlainText("$ " + shown)
        self._proc.start(argv[0], argv[1:])

    def _read_out(self):
        self._stdout.extend(bytes(self._proc.readAllStandardOutput()))

    def _read_err(self):
        self._stderr.extend(bytes(self._proc.readAllStandardError()))

    def _failed(self, error):
        if error == QProcess.ProcessError.FailedToStart and self._busy:
            self._busy = False
            self._status.setText("Could not start the command. Install doas, or run as root.")
            self.log.appendPlainText("failed to start")
            self._after = None

    def _finished(self, code, _status):
        self._busy = False
        out = self._stdout.decode("utf-8", "replace")
        err = self._stderr.decode("utf-8", "replace")
        if out.strip():
            self.log.appendPlainText(out.rstrip())
        if err.strip():
            self.log.appendPlainText(err.rstrip())
        if code == 0:
            self._status.setText("Ready")
        else:
            self._status.setText(f"Command exited {code}. Authorize doas if this was a permission prompt.")
        callback = self._after
        self._after = None
        if code == 0 and callback is not None:
            callback(out)

    def _got_guests(self, out):
        rows = parse_table(out)
        columns = ["NAME", "DATASTORE", "LOADER", "CPU", "MEMORY", "VNC", "AUTO", "STATE", "TAGS"]
        if rows:
            columns = [key for key in columns if key in rows[0]] or list(rows[0])
        fill_table(self.guests, rows, columns)
        self.refresh_profiles()

    def _got_profile_status(self, out):
        text = out.strip() or "no profile is active"
        self.profile_label.setText("Profile: " + text.splitlines()[-1])
        self.tray.setToolTip("vm-bhyve — " + text.splitlines()[-1])
        self._run(command_argv(["profile", "list"]), self._got_profiles)

    def _got_profiles(self, out):
        rows = parse_table(out)
        columns = ["PROFILE", "DESCRIPTION"]
        if rows:
            columns = [key for key in columns if key in rows[0]] or list(rows[0])
        fill_table(self.profiles, rows, columns)
        self.refresh_catalog()

    def _got_catalog(self, out):
        rows = parse_table(out)
        columns = ["NAME", "TEMPLATE", "DISK", "DESCRIPTION"]
        if rows:
            columns = [key for key in columns if key in rows[0]] or list(rows[0])
        fill_table(self.catalog, rows, columns)

    def _got_devices(self, out):
        rows = parse_table(out)
        columns = ["DEVICE", "BSF", "PPT", "GROUP", "OWNER", "DESCRIPTION"]
        if rows:
            columns = [key for key in columns if key in rows[0]] or list(rows[0])
        fill_table(self.devices, rows, columns)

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
