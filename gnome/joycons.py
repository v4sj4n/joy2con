#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""JoyCons2: a GNOME (GTK 4 / libadwaita) app for the joy2con driver.

Only a client: it shows what the driver reports on its Unix socket and sends
actions back. Closing the window leaves the driver, and the Joy-Cons, running.
Drawing geometry comes from the installed joy2con package (joy2con.art).
"""

import json
import math
import os
import socket
import sys
import time
from collections import deque

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GLibUnix, GObject, Graphene, Gsk, Gtk, Pango

from joy2con import art

APP_ID = "local.joycons.App"
SIDES = ("left", "right")
NAMES = {"left": "Left Joy-Con", "right": "Right Joy-Con"}
ACCENTS = {"left": "#9be1e6", "right": "#ff8c5f"}


def rgba(text, alpha=1.0):
    c = Gdk.RGBA()
    c.parse(text)
    c.alpha = alpha
    return c


def faded(color, alpha):
    c = color.copy()
    c.alpha *= alpha
    return c


def is_charging(jc):
    return jc["charge"] not in (0, 0x20)


def battery_icon(jc):
    level = max(0, min(100, round(jc["battery_pct"] / 10) * 10))
    suffix = ("-charged" if level == 100 else "-charging") if is_charging(jc) else ""
    return f"battery-level-{level}{suffix}-symbolic"


def angles(q):
    """Orientation -> degrees of (tilt, roll, turn)."""
    w, x, y, z = q
    return (math.degrees(math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))),
            math.degrees(math.asin(max(-1.0, min(1.0, 2 * (w * y - z * x))))),
            math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))))


# ------------------------------------------------------------------ driver

class Driver(GObject.Object):
    """Connection to the joy2con daemon: newline-delimited JSON."""

    __gsignals__ = {"state": (GObject.SignalFlags.RUN_FIRST, None, ()),
                    "connection": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self):
        super().__init__()
        self.state, self.events = {}, deque(maxlen=200)
        self.sock, self.buffer = None, b""
        self.path = os.environ.get("JOY2CON_SOCKET") or os.path.join(
            GLib.get_user_runtime_dir(), "joy2con.sock")
        self.connect_socket()
        GLib.timeout_add_seconds(1, self.connect_socket)

    @property
    def joycons(self):
        return self.state.get("joycons", {})

    def known(self, side):
        """(address, details) remembered for a side, or (None, None)."""
        for mac, k in self.state.get("known", {}).items():
            if k.get("side") == side:
                return mac, k
        return None, None

    def accent(self, side):
        jc = self.joycons.get(side)
        colors = (jc["info"] if jc else self.known(side)[1] or {}).get("colors") or {}
        return colors.get("highlight") or ACCENTS[side]

    def leds(self, side):
        emulated = self.state.get("emulated", {})
        return (emulated.get("pro") or emulated.get(side) or {}).get("player_leds", 0)

    def connect_socket(self):
        if self.sock is None:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
            try:
                s.connect(self.path)
            except OSError:
                s.close()
                return True
            s.setblocking(False)
            self.sock, self.buffer = s, b""
            self.events.clear()         # the driver sends its whole log again
            GLibUnix.fd_add_full(GLib.PRIORITY_DEFAULT_IDLE, s.fileno(),
                                 GLib.IOCondition.IN | GLib.IOCondition.HUP, self.read, s)
            self.emit("connection")
        return True

    def read(self, _fd, _condition, sock):
        try:
            data = sock.recv(1 << 18)
        except BlockingIOError:
            return True
        except OSError:
            data = b""
        if not data:
            sock.close()
            self.sock, self.state = None, {}
            self.emit("connection")
            return False
        *lines, self.buffer = (self.buffer + data).split(b"\n")
        latest = None
        for i, line in enumerate(lines):
            # Snapshots come 60 times a second; when behind, only the newest
            # matters, except for log entries carried by the others.
            if i < len(lines) - 2 and b'"events"' not in line:
                continue
            try:
                message = json.loads(line)
            except ValueError:
                continue
            self.events.extend(message.get("events", ()))
            latest = message.get("state", latest)
        if latest is not None:
            self.state = latest
            self.emit("state")
        return True

    def action(self, name, **args):
        if self.sock:
            try:
                self.sock.send((json.dumps({"action": name, "args": args}) + "\n").encode())
            except OSError:
                pass        # the reader notices a lost connection


# ---------------------------------------------------------------- drawings

def circle(cx, cy, r):
    b = Gsk.PathBuilder()
    b.add_circle(Graphene.Point().init(cx, cy), r)
    return b.to_path()


def rounded(cx, cy, w, h, r):
    rect = Gsk.RoundedRect()
    rect.init_from_rect(Graphene.Rect().init(cx - w / 2, cy - h / 2, w, h), r)
    b = Gsk.PathBuilder()
    b.add_rounded_rect(rect)
    return b.to_path()


# Symbols drawn on buttons: name -> (path around the button's centre, filled)
SYMBOLS = {
    "MINUS": ("M-7,-1.5 h14 v3 h-14 Z", True),
    "PLUS": ("M-7,-1.5 h5.5 v-5.5 h3 v5.5 h5.5 v3 h-5.5 v5.5 h-3 v-5.5 h-5.5 Z", True),
    "UP": ("M0,-5 L4.6,3 L-4.6,3 Z", True), "DOWN": ("M0,5 L4.6,-3 L-4.6,-3 Z", True),
    "LEFT": ("M-5,0 L3,-4.6 L3,4.6 Z", True), "RIGHT": ("M5,0 L-3,-4.6 L-3,4.6 Z", True),
    "HOME": ("M0,-6 L6,0 L4,0 L4,5 L-4,5 L-4,0 L-6,0 Z", False),
    "C": ("M4.2,-3.8 A5.6,5.6 0 1 0 4.2,3.8", False),
    "CAPTURE": ("M5,0 A5,5 0 1 0 -5,0 A5,5 0 1 0 5,0 Z", False),
}


class JoyConArt(Gtk.Widget):
    """Live line drawing in the theme's colours; pressed buttons fill with
    the system accent colour."""

    def __init__(self, driver, side, height):
        super().__init__(halign=Gtk.Align.CENTER, accessible_role=Gtk.AccessibleRole.PRESENTATION)
        self.driver, self.side, self.shown = driver, side, None
        self.set_size_request(round(height * art.W / art.H), height)
        self.body = Gsk.Path.parse(art.body_path(side))
        self.shoulders = {n: Gsk.Path.parse(art.shoulder_path(side, n)) for n in art.SHOULDERS[side]}
        self.shapes = {}
        for name, (kind, cx, cy, a, b) in art.BUTTONS[side].items():
            if not name.endswith("STICK"):
                self.shapes[name] = circle(cx, cy, a) if kind == "c" else rounded(cx, cy, a, b, min(a, b, 10) / 2)
        self.symbols = {n: (Gsk.Path.parse(p), f) for n, (p, f) in SYMBOLS.items() if n in self.shapes}
        self.connect("map", lambda *_: self.refresh())

    def refresh(self):
        jc = self.driver.joycons.get(self.side)
        now = (jc and (tuple(jc["buttons"]), round(jc["stick"][0], 2), round(jc["stick"][1], 2)),
               self.driver.accent(self.side), self.driver.leds(self.side))
        if now != self.shown:
            self.shown = now
            self.queue_draw()

    def do_snapshot(self, snapshot):
        if self.shown is None:
            return
        live, accent, leds = self.shown
        pressed, x, y = live or ((), 0, 0)
        line = self.get_color()
        style = Adw.StyleManager.get_default()
        hot = style.get_accent_color_rgba()
        side_accent = rgba(accent)
        thin, thick = Gsk.Stroke.new(1.7), Gsk.Stroke.new(3)
        fill = lambda path, color: snapshot.append_fill(path, Gsk.FillRule.WINDING, color)

        scale = min(self.get_width() / art.W, self.get_height() / art.H)
        snapshot.save()
        snapshot.translate(Graphene.Point().init((self.get_width() - art.W * scale) / 2,
                                                 (self.get_height() - art.H * scale) / 2))
        snapshot.scale(scale, scale)
        snapshot.push_opacity(1.0 if live else 0.4)

        for name, path in self.shoulders.items():
            fill(path, hot if name in pressed else faded(line, 0.08))
        fill(self.body, faded(line, 0.08))
        strip_x = 142 if self.side == "left" else 18
        fill(rounded(strip_x, 230, 8, 388, 3), side_accent)
        for i, led_y in enumerate(art.LEDS[self.side][1]):
            on = live and leds >> i & 1
            fill(rounded(strip_x, led_y, 4, 7, 1), rgba("#ffffff") if on else rgba("#000000", 0.4))
        snapshot.push_opacity(0.6)      # as one layer: these outlines overlap
        for path in (*self.shoulders.values(), self.body):
            snapshot.append_stroke(path, thin, line)
        snapshot.pop()

        for name, path in self.shapes.items():
            down = name in pressed
            rail = name.startswith(("SL", "SR"))
            if down:
                fill(path, hot)
            if rail:
                snapshot.append_stroke(path, thin, faded(line, 0.5))
                continue
            snapshot.append_stroke(path, thin, hot if down else faded(line, 0.6))
            ink = rgba("#ffffff") if down else faded(line, 0.85)
            _, cx, cy, _, _ = art.BUTTONS[self.side][name]
            snapshot.save()
            snapshot.translate(Graphene.Point().init(cx, cy))
            if name in self.symbols:
                symbol, solid = self.symbols[name]
                if solid:
                    fill(symbol, ink)
                else:
                    snapshot.append_stroke(symbol, thin, ink)
            else:
                layout = self.create_pango_layout(name)
                font = Pango.FontDescription.from_string("Sans Bold")
                font.set_absolute_size(13 * Pango.SCALE)
                layout.set_font_description(font)
                w, h = layout.get_pixel_size()
                snapshot.translate(Graphene.Point().init(-w / 2, -h / 2))
                snapshot.append_layout(layout, ink)
            snapshot.restore()

        cx, cy, travel, cap = art.STICK[self.side]
        clicked = ("LSTICK" if self.side == "left" else "RSTICK") in pressed
        snapshot.append_stroke(circle(cx, cy, cap + 8), thick, side_accent)
        knob = circle(cx + x * travel * 0.8, cy - y * travel * 0.8, cap)
        fill(knob, hot if clicked else faded(line, 0.18))
        snapshot.append_stroke(knob, thin, faded(line, 0.75))
        snapshot.pop()
        snapshot.restore()


class MotionGraph(Gtk.Widget):
    """The last few seconds of tilt, roll and turn."""

    SPAN = 5.0
    LINES = (("Tilt", "#3584e4"), ("Roll", "#2ec27e"), ("Turn", "#ff7800"))

    def __init__(self, driver, side):
        super().__init__(height_request=130, hexpand=True)
        self.driver, self.side, self.samples = driver, side, deque()
        self.update_property([Gtk.AccessibleProperty.LABEL], ["Motion over the last five seconds"])

    def refresh(self):
        jc = self.driver.joycons.get(self.side)
        now = time.monotonic()
        if jc:
            self.samples.append((now, angles(jc["quat"])))
        while self.samples and now - self.samples[0][0] > self.SPAN:
            self.samples.popleft()
        self.queue_draw()

    def do_snapshot(self, snapshot):
        w, h, now = self.get_width(), self.get_height(), time.monotonic()
        grid = Gsk.PathBuilder()
        for k in (0.0, 0.5, 1.0):
            grid.move_to(0, 1 + k * (h - 2))
            grid.line_to(w, 1 + k * (h - 2))
        snapshot.append_stroke(grid.to_path(), Gsk.Stroke.new(1), faded(self.get_color(), 0.15))
        if len(self.samples) < 2:
            return
        for axis, (_, color) in enumerate(self.LINES):
            b, last = Gsk.PathBuilder(), None
            for t, values in self.samples:
                v = values[axis]
                point = (w * (1 - (now - t) / self.SPAN), h / 2 - v / 180 * (h / 2 - 2))
                # don't draw the jump from +180 to -180 degrees
                (b.move_to if last is None or abs(v - last) > 180 else b.line_to)(*point)
                last = v
            snapshot.append_stroke(b.to_path(), Gsk.Stroke.new(2), rgba(color))


# ----------------------------------------------------------------- widgets

def group(title=None, *rows):
    g = Adw.PreferencesGroup(title=title or "")
    for r in rows:
        g.add(r)
    return g


def property_row(title):
    row = Adw.ActionRow(title=title, subtitle_selectable=True)
    row.add_css_class("property")
    return row


def value_label():
    return Gtk.Label(css_classes=["dim-label", "numeric"])


def button_row(title, subtitle, label, callback):
    row = Adw.ActionRow(title=title, subtitle=subtitle)
    button = Gtk.Button(label=label, valign=Gtk.Align.CENTER)
    button.connect("clicked", lambda *_: callback())
    row.add_suffix(button)
    row.set_activatable_widget(button)
    return row


def put(widget, name, value):
    """Set a property only when it changes, so idle rows aren't redrawn."""
    if widget.get_property(name) != value:
        widget.set_property(name, value)


class Page(Adw.NavigationPage):
    """A page with a header bar. fast() runs per snapshot, slow() twice a second."""

    def __init__(self, window, title, tag):
        super().__init__(title=title, tag=tag)
        self.window, self.driver = window, window.driver
        self.header = Adw.HeaderBar()
        self.view = Adw.ToolbarView()
        self.view.add_top_bar(self.header)
        self.set_child(self.view)

    def fast(self):
        pass

    def slow(self):
        pass


class HomePage(Page):
    def __init__(self, window):
        super().__init__(window, "JoyCons2", "home")
        menu = Gio.Menu()
        menu.append("_Diagnostics", "win.diagnostics")
        menu.append("_About JoyCons2", "win.about")
        self.header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu,
                                            primary=True, tooltip_text="Main Menu"))
        self.busy = Adw.Banner(title="Another app is searching for Bluetooth devices, which blocks "
                                     "Joy-Cons. Close Bluetooth settings.")
        self.other = Adw.Banner(button_label="_Use Here")
        self.other.connect("button-clicked", self.confirm_takeover)
        self.view.add_top_bar(self.busy)
        self.view.add_top_bar(self.other)
        self.held = {}      # control -> time until which snapshots must not overwrite it
        self.syncing = False
        self.other_mac = None

        # Both controllers, live
        pair = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER, homogeneous=True)
        self.art, self.captions = {}, {}
        for side in SIDES:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=12,
                          margin_bottom=6, margin_start=12, margin_end=12)
            self.art[side] = JoyConArt(self.driver, side, 270)
            icon, label = Gtk.Image(), Gtk.Label(css_classes=["numeric"])
            caption = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
            caption.append(icon)
            caption.append(label)
            self.captions[side] = caption, icon, label
            box.append(self.art[side])
            box.append(caption)
            button = Gtk.Button(child=box, css_classes=["flat"], tooltip_text=NAMES[side])
            button.connect("clicked", lambda _b, s=side: window.open_joycon(s))
            pair.append(button)
        self.hint = Gtk.Label(
            label="Press any button on a Joy-Con to wake it.\nTo pair a new one, press the small "
                  "sync button on its rail.",
            wrap=True, justify=Gtk.Justification.CENTER, css_classes=["dim-label"], margin_top=12)
        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        hero.append(pair)
        hero.append(self.hint)

        self.mode = Adw.ComboRow(title="Appear As", model=Gtk.StringList.new(
            ["One Controller", "Two Joy-Cons"]))
        self.imu = Adw.ComboRow(title="Motion Controls From", model=Gtk.StringList.new(
            ["Right Joy-Con", "Left Joy-Con"]))
        self.drift = Adw.SwitchRow(title="Correct Gyro Drift",
                                   subtitle="Re-centers motion whenever a Joy-Con lies still")
        self.bind(self.mode, "selected", lambda v: ("mode", {"mode": "joycons" if v else "pro"}))
        self.bind(self.imu, "selected", lambda v: ("imu_source", {"source": "left" if v else "right"}))
        self.bind(self.drift, "active", lambda v: ("gyro_autocal", {"enabled": v}))
        self.users = property_row("In Use By")

        prefs = Adw.PreferencesPage()
        prefs.add(group(None, hero))
        prefs.add(group("In Games", self.mode, self.imu, self.drift, self.users))

        start = Gtk.Button(label="_Start Driver", use_underline=True, halign=Gtk.Align.CENTER,
                           css_classes=["pill", "suggested-action"])
        start.connect("clicked", lambda *_: window.start_driver())
        stopped = Adw.StatusPage(icon_name="input-gaming-symbolic", title="Driver Not Running",
                                 description="Joy-Cons can connect once the joy2con driver is started.",
                                 child=start)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.stack.add_named(prefs, "main")
        self.stack.add_named(stopped, "stopped")
        self.view.set_content(self.stack)

    def bind(self, row, prop, request):
        """Send a change made by the user, and don't let older snapshots undo it."""
        def changed(*_):
            if not self.syncing:
                self.held[row] = time.monotonic() + 1
                name, args = request(row.get_property(prop))
                self.driver.action(name, **args)
        row.connect("notify::" + prop, changed)

    def sync(self, row, prop, value):
        if time.monotonic() >= self.held.get(row, 0):
            self.syncing = True
            put(row, prop, value)
            self.syncing = False

    def confirm_takeover(self, *_):
        mac = self.other_mac
        dialog = Adw.AlertDialog(
            heading="Use Joy-Con With This Computer?",
            body="It may stop reconnecting to your Switch on its own. Attach it to the console "
                 "to pair it there again.")
        dialog.add_response("cancel", "_Cancel")
        dialog.add_response("use", "_Use Here")
        dialog.set_response_appearance("use", Adw.ResponseAppearance.SUGGESTED)
        dialog.connect("response", lambda _d, r: r == "use" and self.driver.action("takeover", mac=mac))
        dialog.present(self.window)

    def fast(self):
        for drawing in self.art.values():
            drawing.refresh()

    def slow(self):
        d, state = self.driver, self.driver.state
        put(self.stack, "visible-child-name", "main" if d.sock else "stopped")
        put(self.busy, "revealed", bool(state.get("foreign_discovery")))
        others = [s for s in state.get("seen", ()) if s.get("kind") == "other-host"]
        if others:
            self.other_mac = others[0]["mac"]
            put(self.other, "title", f"{NAMES[others[0]['side']]} nearby is paired with a Switch")
        put(self.other, "revealed", bool(others))
        if not state:
            return
        for side, (_, icon, label) in self.captions.items():
            jc = d.joycons.get(side)
            put(icon, "visible", bool(jc and jc["ready"]))
            if jc and jc["ready"]:
                put(icon, "icon-name", battery_icon(jc))
                put(label, "label", f"{jc['battery_pct']}%")
            else:
                put(label, "label", "Connecting…" if jc else "Asleep" if d.known(side)[0] else "Not Paired")
        put(self.hint, "visible", len(d.joycons) < 2)
        self.sync(self.mode, "selected", int(state.get("mode") == "joycons"))
        self.sync(self.imu, "selected", int(state.get("imu_source") == "left"))
        self.sync(self.drift, "active", bool(state.get("gyro_autocal")))
        put(self.imu, "visible", self.mode.get_selected() == 0)
        names = sorted({c["name"] for e in state.get("emulated", {}).values() for c in e["consumers"]})
        put(self.users, "subtitle", GLib.markup_escape_text(", ".join(names)) or "No app right now")


class JoyConPage(Page):
    def __init__(self, window, side):
        super().__init__(window, NAMES[side], side)
        self.side, action = side, self.driver.action
        self.art = JoyConArt(self.driver, side, 250)
        self.art.set_margin_top(6)

        self.connection = Adw.ActionRow(title="Connection")
        self.battery = Adw.ActionRow(title="Battery")
        self.input = Adw.ActionRow(title="Input Rate")
        self.battery_value, self.battery_image, self.input_value = value_label(), Gtk.Image(), value_label()
        self.battery.add_suffix(self.battery_value)
        self.battery.add_suffix(self.battery_image)
        self.input.add_suffix(self.input_value)

        self.graph = MotionGraph(self.driver, side)
        legend = Gtk.Box(homogeneous=True)
        self.legend = []
        for name, color in MotionGraph.LINES:
            label = Gtk.Label(css_classes=["caption", "numeric"])
            legend.append(label)
            self.legend.append((label, name, color))
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=12,
                       margin_bottom=12, margin_start=12, margin_end=12)
        card.append(self.graph)
        card.append(legend)
        graph_row = Adw.PreferencesRow(child=card, activatable=False, focusable=False)

        self.serial, self.firmware, self.address = map(
            property_row, ("Serial Number", "Firmware", "Bluetooth Address"))
        disconnect = Adw.ButtonRow(title="_Disconnect", use_underline=True)
        disconnect.connect("activated", self.disconnect_joycon)

        self.live_only = [
            group("Motion", graph_row,
                  button_row("Re-center", "Use the current direction as straight ahead", "Re-center",
                             lambda: action("reset_orientation"))),
            group("Test",
                  button_row("Rumble", "", "Play", lambda: action("rumble", side=side, amp=0.4, seconds=0.35)),
                  button_row("Sound", "Helps you find a lost Joy-Con", "Play",
                             lambda: action("sample", side=side, id=2)))]
        self.disconnect_group = group(None, disconnect)
        prefs = Adw.PreferencesPage()
        for g in (group(None, self.art), group(None, self.connection, self.battery, self.input),
                  *self.live_only, group("Details", self.serial, self.firmware, self.address),
                  self.disconnect_group):
            prefs.add(g)
        self.view.set_content(prefs)

    def disconnect_joycon(self, *_):
        self.driver.action("disconnect", side=self.side)
        self.window.toast("Joy-Con disconnected")

    def fast(self):
        self.art.refresh()
        self.graph.refresh()

    def slow(self):
        d = self.driver
        jc = d.joycons.get(self.side)
        mac, known = d.known(self.side)
        info = jc["info"] if jc else known or {}
        for widget in (self.battery, self.input, *self.live_only, self.disconnect_group):
            put(widget, "visible", bool(jc))
        put(self.connection, "subtitle",
            ("Connected" if jc["ready"] else "Connecting…") if jc else
            "Asleep. Press any button on it to reconnect." if known else
            "Not paired. Press the small sync button on its rail.")
        put(self.serial, "subtitle", GLib.markup_escape_text(info.get("serial") or "Unknown"))
        put(self.firmware, "subtitle", GLib.markup_escape_text(info.get("firmware") or "Unknown"))
        put(self.address, "subtitle", (jc["mac"] if jc else mac) or "Unknown")
        if not jc:
            return
        charge = "Fully charged" if jc["charge"] == 0x20 else "Charging" if is_charging(jc) else "Not charging"
        put(self.battery, "subtitle", f"{charge}, {jc['battery_mv'] / 1000:.2f} V. The estimate can read low.")
        put(self.battery_value, "label", f"{jc['battery_pct']}%")
        put(self.battery_image, "icon-name", battery_icon(jc))
        slow = 0 < jc["rate_hz"] < 100
        put(self.input, "subtitle", "Slower than usual. Other Bluetooth devices may be busy." if slow
            else "Running at full speed" if jc["rate_hz"] else "Waiting for input")
        put(self.input_value, "label", f"{jc['rate_hz']:.0f} per second")
        for (label, name, color), v in zip(self.legend, angles(jc["quat"])):
            label.set_markup(f'<span foreground="{color}">●</span> {name} {v:.0f}°')


class DiagnosticsPage(Page):
    def __init__(self, window):
        super().__init__(window, "Diagnostics", "diagnostics")
        self.links = {s: property_row(NAMES[s]) for s in SIDES}
        self.devices, self.log = group("Virtual Controllers"), group("Log")
        self.device_rows, self.log_rows, self.seen = {}, [], None
        self.none = Adw.ActionRow(title="None", subtitle="One appears when a Joy-Con connects")
        self.devices.add(self.none)
        prefs = Adw.PreferencesPage()
        for g in (group("Bluetooth", *self.links.values()), self.devices, self.log):
            prefs.add(g)
        self.view.set_content(prefs)

    def slow(self):
        d = self.driver
        for side, row in self.links.items():
            j = d.joycons.get(side)
            put(row, "subtitle", "Not connected" if not j else
                f"Every {j['interval_ms']:.1f} ms, jitter {j['jitter_ms']:.1f} ms\n"
                f"{j['reports']} reports received, {j['gaps']} late")
        emulated = d.state.get("emulated", {})
        for key in set(self.device_rows) - set(emulated):
            self.devices.remove(self.device_rows.pop(key))
        for key, e in emulated.items():
            if key not in self.device_rows:
                self.device_rows[key] = property_row(GLib.markup_escape_text(e["name"]))
                self.devices.add(self.device_rows[key])
            nodes = e["nodes"].get("hidraw", []) + [n["node"] for n in e["nodes"].get("event", [])]
            put(self.device_rows[key], "subtitle", GLib.markup_escape_text(
                (", ".join(nodes) or "No device files yet")
                + f"\nMotion {'on' if e['imu'] else 'off'}, rumble {'on' if e['vibration'] else 'off'}, "
                  f"{e['reports']} reports sent"))
        put(self.none, "visible", not emulated)

        events = list(d.events)[-50:]
        seen = [e["seq"] for e in events]
        if seen != self.seen:
            self.seen = seen
            for row in self.log_rows:
                self.log.remove(row)
            self.log_rows = []
            for e in reversed(events):
                row = Adw.ActionRow(title=e["text"], use_markup=False, title_selectable=True,
                                    subtitle=time.strftime("%H:%M:%S", time.localtime(e["t"])))
                if e["level"] == "warn":
                    row.add_prefix(Gtk.Image(icon_name="dialog-warning-symbolic", css_classes=["warning"]))
                self.log.add(row)
                self.log_rows.append(row)


# ------------------------------------------------------------- application

class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="JoyCons2", default_width=460, default_height=800,
                         width_request=360, height_request=400)
        self.driver = app.driver
        self.nav = Adw.NavigationView()
        self.toasts = Adw.ToastOverlay(child=self.nav)
        self.set_content(self.toasts)
        self.nav.add(HomePage(self))
        for name, callback in (("diagnostics", lambda *_: self.open(DiagnosticsPage(self))),
                               ("about", self.about)):
            action = Gio.SimpleAction(name=name)
            action.connect("activate", callback)
            self.add_action(action)
        self.last_slow = 0.0
        self.handlers = [self.driver.connect("state", lambda *_: self.refresh()),
                         self.driver.connect("connection", lambda *_: self.refresh(True))]
        self.nav.connect("notify::visible-page", lambda *_: self.refresh(True))
        self.connect("close-request", self.closed)
        self.refresh(True)

    def closed(self, *_):
        for handler in self.handlers:
            self.driver.disconnect(handler)
        return False

    def refresh(self, now=False):
        page = self.nav.get_visible_page()
        if page is None:
            return
        page.fast()
        if now or time.monotonic() - self.last_slow > 0.5:
            self.last_slow = time.monotonic()
            page.slow()

    def open(self, page):
        if self.nav.get_visible_page().get_tag() != page.get_tag():
            page.slow()
            self.nav.push(page)

    def open_joycon(self, side):
        self.open(JoyConPage(self, side))

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=text))

    def start_driver(self):
        def done(process, result):
            try:
                ok = process.wait_check_finish(result)
            except GLib.Error:
                ok = False
            if not ok:
                self.toast("Could not start the driver")
        try:
            Gio.Subprocess.new(["systemctl", "--user", "start", "joy2con.service"],
                               Gio.SubprocessFlags.NONE).wait_check_async(None, done)
        except GLib.Error:
            self.toast("Could not start the driver")

    def about(self, *_):
        dialog = Adw.AboutDialog(
            application_name="JoyCons2", application_icon="joy2con", version="1.0",
            comments="A GNOME interface for the joy2con driver.",
            license_type=Gtk.License.GPL_3_0)
        dialog.add_link("joy2con Driver", "https://github.com/jacc/joy2con")
        dialog.add_credit_section("Driver and Joy-Con Drawings", ["Jack LaFond https://github.com/jacc"])
        dialog.present(self)


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        self.driver = None
        self.connect("activate", self.activated)

    def activated(self, *_):
        self.driver = self.driver or Driver()
        window = self.get_active_window()
        if not window:
            window = Window(self)
            quit_action = Gio.SimpleAction(name="quit")
            quit_action.connect("activate", lambda *_: self.quit())
            self.add_action(quit_action)
            self.set_accels_for_action("app.quit", ["<Control>q"])
            self.set_accels_for_action("window.close", ["<Control>w"])
        window.present()


if __name__ == "__main__":
    GLib.set_application_name("JoyCons2")
    sys.exit(App().run(sys.argv))
