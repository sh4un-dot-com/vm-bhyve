// SPDX-License-Identifier: BSD-2-Clause
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents
import org.kde.plasma.plasmoid
import org.kde.plasma.workspace.dbus as DBus

PlasmoidItem {
    id: root

    readonly property string service: "org.vm_bhyve.Plasma"
    readonly property string objectPath: "/org/vm_bhyve/Plasma"
    property var workspace: ({guests: [], profiles: [], ready: false, busy: false, running: 0, revision: 0})
    property string errorText: ""
    property int generation: 0
    readonly property bool ready: workspace.ready && watcher.registered
    toolTipMainText: i18n("Virtual Machines")
    toolTipSubText: ready ? workspace.profile + " · " + i18np("%1 running guest", "%1 running guests", workspace.running)
                          : i18n("Open vm-bhyve")
    preferredRepresentation: compactRepresentation

    function request(member, args, signature, resolve, reject) {
        DBus.SessionBus.asyncCall({
            service: root.service, path: root.objectPath, iface: root.service,
            member: member, signature: signature, arguments: args
        }, resolve, reject)
    }

    function update(payload) {
        try {
            const next = JSON.parse(payload);
            if (next.version === 1 && next.revision >= workspace.revision) {
                workspace = next;
                errorText = "";
            }
        } catch (_) {
            errorText = i18n("Guest status unavailable");
        }
    }

    function refresh() {
        const current = generation;
        request("GetState", [], "()", reply => {
            if (current === generation) update(reply.value);
        }, _ => {
            if (current === generation) errorText = i18n("Guest status unavailable");
        });
    }

    function activate(action, value) {
        request("Activate", [action, value], "(ss)", reply => {
            if (!reply.value) errorText = i18n("Action unavailable");
        }, _ => { errorText = i18n("Unable to contact vm-bhyve"); });
    }

    DBus.DBusServiceWatcher {
        id: watcher
        busType: DBus.BusType.Session
        watchedService: root.service
        onRegisteredChanged: {
            root.generation++;
            root.workspace = ({guests: [], profiles: [], ready: false, busy: false, running: 0, revision: 0});
            if (registered) root.refresh();
        }
    }

    DBus.SignalWatcher {
        busType: DBus.BusType.Session
        service: root.service
        path: root.objectPath
        iface: root.service
        function dbusStateChanged(payload) { root.update(payload); }
    }

    Component.onCompleted: if (watcher.registered) refresh()
    onExpandedChanged: if (expanded) refresh()

    compactRepresentation: MouseArea {
        Accessible.name: root.toolTipMainText
        Accessible.role: Accessible.Button
        onClicked: root.expanded = !root.expanded
        Kirigami.Icon {
            anchors.centerIn: parent
            width: Math.min(parent.width, parent.height)
            height: width
            source: "vm-bhyve"
        }
    }

    fullRepresentation: ColumnLayout {
        Layout.minimumWidth: Kirigami.Units.gridUnit * 19
        Layout.minimumHeight: Kirigami.Units.gridUnit * 12
        Layout.preferredHeight: Kirigami.Units.gridUnit * 23
        spacing: Kirigami.Units.smallSpacing

        RowLayout {
            Layout.fillWidth: true
            Kirigami.Heading {
                level: 2
                text: i18n("Virtual Machines")
                Layout.fillWidth: true
            }
            PlasmaComponents.BusyIndicator {
                running: root.workspace.busy
                visible: running
                Layout.preferredWidth: Kirigami.Units.iconSizes.small
                Layout.preferredHeight: width
            }
        }
        PlasmaComponents.Label {
            Layout.fillWidth: true
            text: root.errorText || (!root.ready ? i18n("Waiting for guest inventory")
                  : root.workspace.profile + (root.workspace.quiet_unavailable ? i18n(" · Quiet mode unavailable")
                  : root.workspace.quiet ? i18n(" · Notifications quiet") : ""))
            wrapMode: Text.WordWrap
            textFormat: Text.PlainText
        }

        PlasmaComponents.ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            ListView {
                clip: true
                model: root.ready ? root.workspace.guests : []
                delegate: PlasmaComponents.ItemDelegate {
                    required property var modelData
                    width: ListView.view.width
                    enabled: !root.workspace.busy
                    contentItem: RowLayout {
                        ColumnLayout {
                            Layout.fillWidth: true
                            PlasmaComponents.Label {
                                Layout.fillWidth: true
                                text: modelData.name
                                elide: Text.ElideRight
                                textFormat: Text.PlainText
                            }
                            PlasmaComponents.Label {
                                text: modelData.state
                                opacity: 0.75
                                textFormat: Text.PlainText
                            }
                        }
                        PlasmaComponents.Button {
                            text: i18n("Open")
                            enabled: ["running", "stopped", "suspended", "stale", "starting", "bootloader", "rebooting"].includes(modelData.state)
                            onClicked: root.activate("open", modelData.name)
                        }
                        PlasmaComponents.ToolButton {
                            icon.name: "system-shutdown"
                            Accessible.name: i18n("Shut down %1", modelData.name)
                            enabled: ["running", "starting", "rebooting"].includes(modelData.state)
                            onClicked: root.activate("stop", modelData.name)
                        }
                    }
                }
            }
        }

        PlasmaComponents.ComboBox {
            Layout.fillWidth: true
            visible: root.workspace.profiles.length > 0
            enabled: !root.workspace.busy && root.ready
            model: root.workspace.profiles
            currentIndex: -1
            displayText: i18n("Switch workspace…")
            onActivated: index => {
                if (index >= 0 && index < model.length)
                    root.activate("profile", model[index])
                currentIndex = -1
            }
        }
        RowLayout {
            Layout.fillWidth: true
            PlasmaComponents.Button {
                Layout.fillWidth: true
                text: i18n("Manager")
                icon.name: "vm-bhyve"
                onClicked: root.activate("show", "guests")
            }
            PlasmaComponents.Button {
                Layout.fillWidth: true
                visible: root.workspace.host_settings === true
                text: i18n("Settings")
                icon.name: "preferences-system"
                onClicked: root.activate("host", "system")
            }
        }
    }
}
