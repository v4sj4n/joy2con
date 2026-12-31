// SPDX-License-Identifier: GPL-3.0-or-later
// Button positions, stick travel and LEDs use the same sprite coordinates as GTK.
import QtQuick

Item {
    id: art
    required property string side
    property color accent: side === "left" ? "#9be1e6" : "#ff8c5f"
    property var buttonsDown: []
    property var stick: [0, 0]
    property int playerLeds: 0
    property bool live: true
    readonly property real s: width / 293
    readonly property string sourceBase: "image://joycon/" + side + "/"

    function pressed(name) { return buttonsDown.indexOf(name) >= 0; }

    implicitWidth: 293
    implicitHeight: 776

    Image {
        anchors.fill: parent
        source: art.sourceBase + "joycon"
        mipmap: true
    }
    Repeater {
        model: backend.layout(art.side)
        delegate: Rectangle {
            required property var modelData
            width: modelData.w * art.s
            height: (modelData.shape === "plus" ? 11 : modelData.h) * art.s
            x: modelData.cx * art.s - width / 2
            y: modelData.cy * art.s - height / 2
            radius: modelData.radius * art.s
            color: Qt.rgba(art.accent.r, art.accent.g, art.accent.b, 0.48)
            border.color: art.accent
            opacity: art.pressed(modelData.name) ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 40 } }
            Rectangle {
                visible: parent.modelData.shape === "plus"
                anchors.centerIn: parent
                width: parent.height
                height: parent.width
                radius: parent.radius
                color: parent.color
            }
        }
    }
    Repeater {
        model: art.side === "left" ? ["L", "ZL"] : ["R", "ZR"]
        delegate: Image {
            required property string modelData
            anchors.fill: parent
            source: art.sourceBase + modelData + "/" + art.accent.toString().slice(1)
            opacity: art.pressed(modelData) ? 0.9 : 0
            Behavior on opacity { NumberAnimation { duration: 40 } }
        }
    }
    Rectangle {
        readonly property var c: backend.stick(art.side)
        readonly property bool click: art.pressed(art.side === "left" ? "LSTICK" : "RSTICK")
        readonly property real travel: c[4] * art.s / Math.max(1, Math.hypot(art.stick[0], art.stick[1]))
        visible: click || Math.hypot(art.stick[0], art.stick[1]) > 0.015
        width: c[2] * 2 * art.s
        height: width
        radius: width / 2
        x: c[0] * art.s - radius
        y: c[1] * art.s - radius
        color: "#101114"
        border.color: click ? art.accent : "transparent"
        Image {
            width: 116 * art.s
            height: width
            anchors.centerIn: parent
            anchors.horizontalCenterOffset: art.stick[0] * parent.travel
            anchors.verticalCenterOffset: -art.stick[1] * parent.travel
            source: art.sourceBase + "cap"
            scale: parent.click ? 0.94 : 1
            mipmap: true
        }
    }
    Repeater {
        model: 4
        delegate: Rectangle {
            id: led
            required property int index
            readonly property var l: backend.leds(art.side)
            readonly property bool flashing: ((art.playerLeds >> 4) >> index) & 1
            visible: art.live && (((art.playerLeds >> index) & 1) || flashing)
            width: 10 * art.s
            height: width
            radius: 3 * art.s
            x: l[0] * art.s - width / 2
            y: l[1][index] * art.s - height / 2
            color: "#b4ff90"
            border.color: "#5fe23a"
            SequentialAnimation on opacity {
                running: led.flashing
                loops: Animation.Infinite
                NumberAnimation { to: 0.15; duration: 300 }
                NumberAnimation { to: 1; duration: 300 }
            }
        }
    }
}
