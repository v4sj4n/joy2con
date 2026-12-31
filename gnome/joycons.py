#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""JoyCons2: a GNOME (GTK 4 / libadwaita) app for the joy2con driver.

Only a client: it shows what the driver reports on its Unix socket and sends
actions back. Closing the window leaves the driver, and the Joy-Cons, running.
Uses real Switch 2 Joy-Con 2 renders with live input, stick, and LED overlays.
"""

import json
import math
import os
import socket
import sys
import time
from collections import deque
from statistics import median

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GLibUnix, GObject, Graphene, Gsk, Gtk

# Also support running this script directly from a source checkout.
_root = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
if os.path.isfile(os.path.join(_root, "joy2con", "battery.py")):
    sys.path.insert(0, _root)
from joy2con.battery import battery_percent

APP_ID = "local.joycons.App"
SIDES = ("left", "right")
NAMES = {"left": "Left Joy-Con", "right": "Right Joy-Con"}
ACCENTS = {"left": "#39cff5", "right": "#ff6a45"}
ASSETS_DIR = os.path.join(os.path.dirname(os.path.realpath(__file__)), "assets")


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
    pct = jc["battery_pct"]
    if pct is None:
        return "battery-missing-symbolic"
    level = min(100, (pct + 5) // 10 * 10)
    if is_charging(jc):
        level = min(90, level)  # Adwaita has no 100-charging icon
    suffix = "-charged" if jc["charge"] == 0x20 else "-charging" if is_charging(jc) else ""
    return f"battery-level-{level}{suffix}-symbolic"


def battery_label(jc):
    pct = jc["battery_pct"]
    return f"{pct}%" if pct is not None else "—"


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
        self.voltages = {}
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
            self.voltages.clear()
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
            self.update_batteries()
            self.emit("state")
        return True

    def update_batteries(self):
        # Older daemons use a generic cell-voltage curve. Recalculate from
        # the BLE reading and reject brief dips from rumble on each controller.
        active = {}
        for jc in self.joycons.values():
            key = (jc["mac"], is_charging(jc))
            readings = self.voltages.get(key)
            if readings is None:
                readings = deque(maxlen=61)  # about one second at 60 Hz
            active[key] = readings
            mv = jc["battery_mv"]
            if 0 < mv < 5000:
                readings.append(mv)
            if readings or jc["charge"] == 0x20:
                jc["battery_pct"] = battery_percent(median(readings) if readings else 0, jc["charge"])
            else:
                jc["battery_pct"] = None
        self.voltages = active

    def action(self, name, **args):
        if self.sock:
            try:
                self.sock.send((json.dumps({"action": name, "args": args}) + "\n").encode())
            except OSError:
                pass        # the reader notices a lost connection


# ---------------------------------------------------------------- drawings

# Native dimensions of gnome/assets/joycon-{left,right}.png
JC_W, JC_H = 293.0, 776.0

# Exact pixel-measured button cap coordinates (inset inside each dark slot) in 293 x 776 sprite space:
# name -> (shape, cx, cy, w, h, r)
_BUTTONS = {
    "left": {
        "MINUS": ("pill", 200.5, 98.0, 36.0, 9.6, 2.4),
        "UP": ("circle", 131.2, 342.0, 51.0, 51.0, 25.5),
        "DOWN": ("circle", 131.2, 449.0, 51.0, 51.0, 25.5),
        "LEFT": ("circle", 75.2, 395.0, 51.0, 51.0, 25.5),
        "RIGHT": ("circle", 188.0, 395.0, 51.0, 51.0, 25.5),
        "CAPTURE": ("square", 180.8, 531.2, 36.5, 36.5, 5.0),
        "SL_L": ("pill", 273.0, 198.0, 9.0, 118.0, 3.5),
        "SR_L": ("pill", 273.0, 578.0, 9.0, 118.0, 3.5),
    },
    "right": {
        "PLUS": ("plus", 90.5, 97.5, 35.5, 35.5, 1.8),
        "X": ("circle", 160.0, 150.0, 51.0, 51.0, 25.5),
        "A": ("circle", 216.0, 204.0, 51.0, 51.0, 25.5),
        "B": ("circle", 160.0, 257.0, 51.0, 51.0, 25.5),
        "Y": ("circle", 104.0, 204.0, 51.0, 51.0, 25.5),
        "HOME": ("circle", 112.0, 530.0, 46.0, 46.0, 23.0),
        "C": ("square", 112.8, 607.2, 36.5, 36.5, 5.0),
        "SL_R": ("pill", 19.0, 198.0, 9.0, 118.0, 3.5),
        "SR_R": ("pill", 19.0, 578.0, 9.0, 118.0, 3.5),
    },
}

_STICKS = {
    "left": (131.5, 203.0, 52.0, 60.5, 9.5),    # cx, cy, cap_r, collar_r, max_travel
    "right": (160.5, 392.0, 52.0, 59.0, 9.5),
}
_CAP_HALF = 58.0  # half-width of cap-{left,right}.png (116 x 116)

# Pixel-traced outer edge of the physical L bumper on joycon-left.png (mirrored for R)
_BUMPER_OUTER_LEFT = (
    (210, 8), (198, 9), (186, 10), (174, 11), (162, 12), (150, 14),
    (138, 17), (126, 21), (114, 25), (102, 30), (90, 36), (78, 44),
    (66, 54), (53, 66), (44, 78), (36, 90), (29, 102), (24, 114),
    (20, 126), (16, 138), (13, 150), (11, 162), (9, 174),
)
_BUMPER_THICK = (
    7.5, 8.0, 8.5, 8.5, 9.0, 9.0, 9.5, 9.5, 10.0, 10.5, 11.0, 11.5,
    11.5, 11.0, 10.5, 10.0, 9.5, 9.0, 8.5, 8.5, 8.5, 8.0, 7.5,
)

_LEDS = {
    "left": (262.0, (348.0, 374.5, 400.5, 427.5)),
    "right": (30.1, (348.0, 374.5, 400.5, 427.5)),
}

_TEXTURES = {}


def pt(x, y):
    return Graphene.Point().init(x, y)


def grect(x, y, w, h):
    return Graphene.Rect().init(x, y, w, h)


def shade(color, factor, alpha=None):
    c = Gdk.RGBA()
    if factor >= 1.0:
        t = min(1.0, factor - 1.0)
        c.red = color.red + (1.0 - color.red) * t
        c.green = color.green + (1.0 - color.green) * t
        c.blue = color.blue + (1.0 - color.blue) * t
    else:
        f = max(0.0, factor)
        c.red = color.red * f
        c.green = color.green * f
        c.blue = color.blue * f
    c.alpha = color.alpha if alpha is None else alpha
    return c


def circle(cx, cy, r):
    b = Gsk.PathBuilder()
    b.add_circle(pt(cx, cy), r)
    return b.to_path()


def rounded(cx, cy, w, h, r):
    rect = Gsk.RoundedRect()
    rect.init_from_rect(grect(cx - w / 2, cy - h / 2, w, h), r)
    b = Gsk.PathBuilder()
    b.add_rounded_rect(rect)
    return b.to_path()


def plus_path(cx, cy, span=38.0, thick=12.0, r=2.0):
    h = span / 2.0
    t = thick / 2.0
    r = min(r, t)
    b = Gsk.PathBuilder()
    b.move_to(cx - t + r, cy - h)
    b.line_to(cx + t - r, cy - h)
    b.quad_to(cx + t, cy - h, cx + t, cy - h + r)
    b.line_to(cx + t, cy - t)
    b.line_to(cx + h - r, cy - t)
    b.quad_to(cx + h, cy - t, cx + h, cy - t + r)
    b.line_to(cx + h, cy + t - r)
    b.quad_to(cx + h, cy + t, cx + h - r, cy + t)
    b.line_to(cx + t, cy + t)
    b.line_to(cx + t, cy + h - r)
    b.quad_to(cx + t, cy + h, cx + t - r, cy + h)
    b.line_to(cx - t + r, cy + h)
    b.quad_to(cx - t, cy + h, cx - t, cy + h - r)
    b.line_to(cx - t, cy + t)
    b.line_to(cx - h + r, cy + t)
    b.quad_to(cx - h, cy + t, cx - h, cy + t - r)
    b.line_to(cx - h, cy - t + r)
    b.quad_to(cx - h, cy - t, cx - h + r, cy - t)
    b.line_to(cx - t, cy - t)
    b.line_to(cx - t, cy - h + r)
    b.quad_to(cx - t, cy - h, cx - t + r, cy - h)
    b.close()
    return b.to_path()


def vivid(color, sat_boost=1.40, lum_boost=1.08, alpha=None):
    """Push accent color saturation higher so press/move glows pop on the dark body."""
    mean = (color.red + color.green + color.blue) / 3.0
    c = Gdk.RGBA()
    c.red = max(0.0, min(1.0, (mean + (color.red - mean) * sat_boost) * lum_boost))
    c.green = max(0.0, min(1.0, (mean + (color.green - mean) * sat_boost) * lum_boost))
    c.blue = max(0.0, min(1.0, (mean + (color.blue - mean) * sat_boost) * lum_boost))
    c.alpha = color.alpha if alpha is None else alpha
    return c


def stops(*pairs):
    out = []
    for offset, color in pairs:
        s = Gsk.ColorStop()
        s.offset = float(offset)
        s.color = color
        out.append(s)
    return out


def radial_fill(snapshot, path, cx, cy, r, pairs):
    ok, bounds = path.get_bounds()
    if not ok:
        bounds = grect(cx - r, cy - r, r * 2, r * 2)
    snapshot.push_fill(path, Gsk.FillRule.WINDING)
    snapshot.append_radial_gradient(bounds, pt(cx, cy), r, r, 0.0, 1.0, stops(*pairs))
    snapshot.pop()


def _arc_segment(cx, cy, r, center_angle, half_span, steps=20):
    b = Gsk.PathBuilder()
    for i in range(steps + 1):
        a = center_angle - half_span + (2.0 * half_span) * i / steps
        x, y = cx + math.cos(a) * r, cy + math.sin(a) * r
        if i == 0:
            b.move_to(x, y)
        else:
            b.line_to(x, y)
    return b.to_path()


def _bumper_normals(pts):
    """Unit inward normals for _BUMPER_OUTER_LEFT (pointing down-right into shell)."""
    out = []
    n = len(pts)
    for i in range(n):
        p0 = pts[max(0, i - 1)]
        p1 = pts[min(n - 1, i + 1)]
        tx, ty = p1[0] - p0[0], p1[1] - p0[1]
        ln = math.hypot(tx, ty) or 1.0
        out.append((ty / ln, -tx / ln))
    return out


def bumper_path(side):
    """Exact filled silhouette of the physical L/R (L1/R1) bumper lip."""
    norms = _bumper_normals(_BUMPER_OUTER_LEFT)
    outer, inner = [], []
    for (x, y), (nx, ny), t in zip(_BUMPER_OUTER_LEFT, norms, _BUMPER_THICK):
        ox, oy = x, y
        ix, iy = x + nx * t, y + ny * t
        if side == "right":
            ox, ix = JC_W - ox, JC_W - ix
        outer.append((ox, oy))
        inner.append((ix, iy))
    pts = outer + inner[::-1]
    b = Gsk.PathBuilder()
    b.move_to(*pts[0])
    for x, y in pts[1:]:
        b.line_to(x, y)
    b.close()
    return b.to_path()


def bumper_edge_path(side):
    """Outer lip stroke path of L/R (L1/R1) for soft edge highlight."""
    pts = [(x, y) if side == "left" else (JC_W - x, y) for x, y in _BUMPER_OUTER_LEFT]
    b = Gsk.PathBuilder()
    b.move_to(*pts[0])
    for x, y in pts[1:]:
        b.line_to(x, y)
    return b.to_path()


def trigger_path(side):
    """Distinct outer ZL/ZR (L2/R2) trigger silhouette peeking behind L/R."""
    norms = _bumper_normals(_BUMPER_OUTER_LEFT)
    outer, inner = [], []
    start, end = 2, 16
    span = end - start
    for i in range(start, end + 1):
        (x, y), (nx, ny) = _BUMPER_OUTER_LEFT[i], norms[i]
        f = (i - start) / span
        # Taper cleanly at both ends so it reads as the rear trigger emerging behind the bumper
        w = 7.5 * math.sin(math.pi * f) ** 0.75
        ox, oy = x - nx * (w + 1.5), y - ny * (w + 1.5)
        ix, iy = x - nx * 0.5, y - ny * 0.5
        if side == "right":
            ox, ix = JC_W - ox, JC_W - ix
        outer.append((ox, oy))
        inner.append((ix, iy))
    pts = outer + inner[::-1]
    b = Gsk.PathBuilder()
    b.move_to(*pts[0])
    for x, y in pts[1:]:
        b.line_to(x, y)
    b.close()
    return b.to_path()


def load_sprite(side, kind="joycon"):
    key = (kind, side)
    if key not in _TEXTURES:
        path = os.path.join(ASSETS_DIR, f"{kind}-{side}.png")
        _TEXTURES[key] = Gdk.Texture.new_from_filename(path)
    return _TEXTURES[key]


class JoyConArt(Gtk.Widget):
    """Real photorealistic Switch 2 Joy-Con 2 render with a live moving rubber
    thumbstick cap, pixel-exact L1/R1 & L2/R2 shoulder highlights, smooth
    button-press glows, and feathered player LEDs."""

    def __init__(self, driver, side, height):
        super().__init__(halign=Gtk.Align.CENTER, accessible_role=Gtk.AccessibleRole.PRESENTATION)
        self.driver, self.side, self.shown = driver, side, None
        self.set_size_request(round(height * JC_W / JC_H), height)
        self.texture = load_sprite(side, "joycon")
        self.cap_texture = load_sprite(side, "cap")
        self.buttons = {}
        for name, (kind, cx, cy, w, h, r) in _BUTTONS[side].items():
            if kind == "circle":
                path = circle(cx, cy, r)
            elif kind == "plus":
                path = plus_path(cx, cy, span=w, thick=12.0, r=r)
            else:
                path = rounded(cx, cy, w, h, r)
            self.buttons[name] = (kind, cx, cy, max(w, h) / 2.0, path)
        self.bumper_name = "L" if side == "left" else "R"
        self.trigger_name = "ZL" if side == "left" else "ZR"
        self.bumper_poly = bumper_path(side)
        self.bumper_edge = bumper_edge_path(side)
        self.trigger_poly = trigger_path(side)
        self.connect("map", lambda *_: self.refresh())

    def refresh(self):
        jc = self.driver.joycons.get(self.side)
        now = (jc and (tuple(jc["buttons"]), round(jc["stick"][0], 3), round(jc["stick"][1], 3)),
               self.driver.accent(self.side), self.driver.leds(self.side))
        if now != self.shown:
            self.shown = now
            self.queue_draw()

    def do_snapshot(self, snapshot):
        if self.shown is None:
            return
        live, accent_hex, leds = self.shown
        pressed, sx, sy = live or ((), 0.0, 0.0)
        accent = vivid(rgba(accent_hex), sat_boost=1.45, lum_boost=1.08)

        scale = min(self.get_width() / JC_W, self.get_height() / JC_H)
        snapshot.save()
        snapshot.translate(pt((self.get_width() - JC_W * scale) / 2,
                              (self.get_height() - JC_H * scale) / 2))
        snapshot.scale(scale, scale)
        snapshot.push_opacity(1.0 if live else 0.72)

        # 1. Real darkened Switch 2 Joy-Con 2 photorealistic product render
        snapshot.append_texture(self.texture, grect(0, 0, JC_W, JC_H))

        # 2. Smoothly feathered emerald-lime player LEDs right over the 4 rail windows
        led_x, led_ys = _LEDS[self.side]
        for i, led_y in enumerate(led_ys):
            if live and (leds >> i & 1):
                snapshot.save()
                snapshot.push_blur(11.0)
                snapshot.append_fill(rounded(led_x, led_y, 22.0, 22.0, 9.0),
                                     Gsk.FillRule.WINDING, rgba("#5bff4d", 0.65))
                snapshot.pop()
                snapshot.restore()
                snapshot.save()
                snapshot.push_blur(3.4)
                snapshot.append_fill(rounded(led_x, led_y, 13.0, 13.5, 4.5),
                                     Gsk.FillRule.WINDING, rgba("#8aff66", 0.92))
                snapshot.pop()
                snapshot.restore()
                snapshot.append_fill(rounded(led_x, led_y, 8.5, 9.0, 2.5),
                                     Gsk.FillRule.WINDING, rgba("#f2ffea", 1.0))

        # 3. Pixel-exact shoulder triggers: ZL/ZR (L2/R2) rear glow behind L/R (L1/R1) bumper
        if self.trigger_name in pressed:
            # L2 / R2 peeks visibly behind the upper curve of L1 / R1
            snapshot.save()
            snapshot.push_blur(10.0)
            snapshot.append_fill(self.trigger_poly, Gsk.FillRule.WINDING, shade(accent, 1.05, 0.85))
            snapshot.pop()
            snapshot.restore()
            snapshot.append_fill(self.trigger_poly, Gsk.FillRule.WINDING, shade(accent, 1.15, 0.90))
            snapshot.save()
            snapshot.push_fill(self.trigger_poly, Gsk.FillRule.WINDING)
            snapshot.push_blur(1.2)
            snapshot.append_stroke(self.trigger_poly, Gsk.Stroke.new(2.4), rgba("#ffffff", 0.72))
            snapshot.pop()
            snapshot.pop()
            snapshot.restore()

        if self.bumper_name in pressed:
            # L1 / R1 lights strictly along the exact protruding physical bumper silhouette
            snapshot.save()
            snapshot.push_blur(11.0)
            snapshot.append_stroke(self.bumper_edge, Gsk.Stroke.new(12.0), shade(accent, 1.05, 0.68))
            snapshot.pop()
            snapshot.restore()
            snapshot.save()
            snapshot.push_fill(self.bumper_poly, Gsk.FillRule.WINDING)
            snapshot.append_fill(self.bumper_poly, Gsk.FillRule.WINDING, shade(accent, 1.10, 0.56))
            snapshot.save()
            snapshot.push_blur(1.2)
            snapshot.append_stroke(self.bumper_edge, Gsk.Stroke.new(3.4), shade(accent, 1.40, 0.90))
            snapshot.pop()
            snapshot.restore()
            snapshot.pop()
            snapshot.restore()

        # 4. Rich translucent colored pressed-button glows (keeps every printed legend crisp!)
        for name, (_kind, cx, cy, rad, path) in self.buttons.items():
            if name not in pressed:
                continue
            rail = name.startswith(("SL", "SR"))
            # Vivid outer halo emitted from the button perimeter
            snapshot.save()
            snapshot.push_blur(9.0 if rail else 11.0)
            snapshot.append_stroke(path, Gsk.Stroke.new(10.0 if rail else 8.5),
                                   shade(accent, 1.02, 0.72 if rail else 0.65))
            snapshot.pop()
            snapshot.restore()

            if rail:
                snapshot.save()
                snapshot.push_blur(2.5)
                snapshot.append_fill(path, Gsk.FillRule.WINDING, shade(accent, 1.25, 0.52))
                snapshot.pop()
                snapshot.restore()
                snapshot.save()
                snapshot.push_blur(1.2)
                snapshot.append_stroke(path, Gsk.Stroke.new(2.4), shade(accent, 1.48, 0.78))
                snapshot.pop()
                snapshot.restore()
            else:
                # Vivid glassy radial rim glow clipped strictly inside the physical button cap
                snapshot.push_fill(path, Gsk.FillRule.WINDING)
                radial_fill(snapshot, path, cx, cy, rad * 1.05,
                            ((0.0, shade(accent, 1.08, 0.11)),
                             (0.58, shade(accent, 1.06, 0.24)),
                             (1.0, shade(accent, 1.18, 0.48))))
                snapshot.save()
                snapshot.push_blur(1.3)
                snapshot.append_stroke(path, Gsk.Stroke.new(3.4), shade(accent, 1.38, 0.85))
                snapshot.pop()
                snapshot.restore()
                snapshot.pop()

        # 5. Real darkened thumbstick cap physically gliding inside its colored collar well
        cx, cy, cap_r, collar_r, travel = _STICKS[self.side]
        clicked = ("LSTICK" if self.side == "left" else "RSTICK") in pressed
        mag = math.hypot(sx, sy)
        if mag > 1.0:
            sx, sy = sx / mag, sy / mag
            mag = 1.0

        if mag > 0.015 or clicked:
            dx = sx * travel
            dy = -sy * travel
            kx = cx + dx
            ky = cy + dy
            cap_scale = 0.945 if clicked else 1.0

            # Clean recessed dark cavity revealed inside the colored collar when the cap slides
            well_r = collar_r - 4.0
            well = circle(cx, cy, well_r)
            radial_fill(snapshot, well, cx, cy, well_r,
                        ((0.0, rgba("#050608", 1.0)),
                         (0.76, rgba("#0c0e11", 1.0)),
                         (1.0, rgba("#171b1f", 1.0))))
            # Subtle inner shadow ring at top of the recessed cavity
            snapshot.push_fill(well, Gsk.FillRule.WINDING)
            snapshot.save()
            snapshot.push_blur(2.5)
            snapshot.append_stroke(circle(cx, cy + 2.5, well_r), Gsk.Stroke.new(4.0),
                                   rgba("#000000", 0.82))
            snapshot.pop()
            snapshot.restore()
            snapshot.pop()

            # Vivid colored directional glow tracing the collar side the stick moves toward
            if mag > 0.04:
                ang = math.atan2(dy, dx)
                span = 0.72 + 0.42 * mag
                arc_glow = _arc_segment(cx, cy, collar_r, ang, span)
                arc_wide = Gsk.Stroke.new(9.0)
                arc_wide.set_line_cap(Gsk.LineCap.ROUND)
                arc_core = Gsk.Stroke.new(3.6)
                arc_core.set_line_cap(Gsk.LineCap.ROUND)
                snapshot.save()
                snapshot.push_blur(8.0)
                snapshot.append_stroke(arc_glow, arc_wide, shade(accent, 1.05, 0.75 * mag))
                snapshot.pop()
                snapshot.restore()
                snapshot.save()
                snapshot.push_blur(1.4)
                snapshot.append_stroke(arc_glow, arc_core, shade(accent, 1.38, 0.92 * mag))
                snapshot.pop()
                snapshot.restore()

            # Soft realistic shadow cast by the gliding rubber cap onto the well
            snapshot.save()
            snapshot.push_fill(circle(cx, cy, collar_r - 1.5), Gsk.FillRule.WINDING)
            snapshot.save()
            snapshot.translate(pt(kx + 1.5, ky + 4.5))
            snapshot.push_blur(5.0)
            snapshot.append_fill(circle(0, 0, cap_r * cap_scale), Gsk.FillRule.WINDING,
                                 rgba("#000000", 0.82))
            snapshot.pop()
            snapshot.restore()
            snapshot.pop()
            snapshot.restore()

            # Actual darkened photorealistic matte rubber thumbstick cap gliding smoothly to (kx, ky)
            snapshot.save()
            snapshot.translate(pt(kx, ky))
            snapshot.scale(cap_scale, cap_scale)
            snapshot.append_texture(self.cap_texture,
                                    grect(-_CAP_HALF, -_CAP_HALF, _CAP_HALF * 2, _CAP_HALF * 2))
            if mag > 0.04:
                # Subtle colored rim reflection on the tilted rubber edge
                cap_path = circle(0, 0, cap_r)
                snapshot.push_fill(cap_path, Gsk.FillRule.WINDING)
                edge_ang = math.atan2(dy, dx)
                edge_arc = _arc_segment(0, 0, cap_r - 1.0, edge_ang, 0.85)
                es = Gsk.Stroke.new(4.2)
                es.set_line_cap(Gsk.LineCap.ROUND)
                snapshot.save()
                snapshot.push_blur(2.8)
                snapshot.append_stroke(edge_arc, es, shade(accent, 1.25, 0.42 * mag))
                snapshot.pop()
                snapshot.restore()
                snapshot.pop()
            if clicked:
                cap_path = circle(0, 0, cap_r)
                snapshot.push_fill(cap_path, Gsk.FillRule.WINDING)
                radial_fill(snapshot, cap_path, 0, 0, cap_r,
                            ((0.0, shade(accent, 1.15, 0.06)),
                             (0.66, shade(accent, 1.12, 0.18)),
                             (1.0, shade(accent, 1.32, 0.40))))
                snapshot.pop()
            snapshot.restore()

            # Vivid collar glow when clicked (L3/R3)
            if clicked:
                collar = circle(cx, cy, collar_r)
                snapshot.save()
                snapshot.push_blur(12.0)
                snapshot.append_stroke(collar, Gsk.Stroke.new(10.0), shade(accent, 1.05, 0.72))
                snapshot.pop()
                snapshot.restore()
                snapshot.save()
                snapshot.push_blur(1.4)
                snapshot.append_stroke(collar, Gsk.Stroke.new(3.2), shade(accent, 1.42, 0.88))
                snapshot.pop()
                snapshot.restore()

        snapshot.pop()
        snapshot.restore()


class MotionGraph(Gtk.Widget):
    """The last few seconds of tilt, roll and turn."""

    SPAN = 5.0
    SMOOTHING = 0.030  # seconds
    MAX_GAP = 0.15
    LINES = (("Tilt", "#3584e4"), ("Roll", "#2ec27e"), ("Turn", "#ff7800"))

    def __init__(self, driver, side):
        super().__init__(height_request=144, hexpand=True)
        self.driver, self.side, self.samples = driver, side, deque()
        self.last_raw = None
        self.extent = 180.0
        self.tick_id = None
        self.update_property([Gtk.AccessibleProperty.LABEL], ["Motion over the last five seconds"])

    def clear(self):
        self.samples.clear()
        self.last_raw = None
        self.extent = 180.0
        self.queue_draw()

    def refresh(self):
        jc = self.driver.joycons.get(self.side)
        if not jc:
            if self.samples:
                self.clear()
            return
        now = time.monotonic()
        raw = values = angles(jc["quat"])
        gap = True
        if self.samples:
            t, previous, _ = self.samples[-1]
            dt = now - t
            gap = dt > self.MAX_GAP
            if not gap:
                # Follow the shortest arc across ±180° before smoothing, so
                # e.g. 179° to -179° is drawn as a continuous two-degree turn.
                raw = tuple(a + math.remainder(b - a, 360) for a, b in zip(self.last_raw, raw))
                weight = 1 - math.exp(-dt / self.SMOOTHING)
                values = tuple(old + weight * ((a + b) / 2 - old)
                               for old, a, b in zip(previous, self.last_raw, raw))
            self.extent = max(180.0, self.extent - 90 * dt)
        self.last_raw = raw
        self.samples.append((now, values, gap))
        # Keep one point beyond the left edge so the trace scrolls out continuously.
        while len(self.samples) > 1 and now - self.samples[1][0] > self.SPAN:
            self.samples.popleft()
        # Expand to fit full turns, then ease back as peaks scroll off the left.
        self.extent = max(self.extent, max(abs(v) for _, point, _ in self.samples for v in point))
        if self.tick_id is None:
            self.tick_id = self.add_tick_callback(self.tick)

    def tick(self, widget, clock):
        # Scroll at the display's refresh rate, independently of the driver.
        self.queue_draw()
        if not self.samples or clock.get_frame_time() / 1e6 - self.samples[-1][0] > self.SPAN:
            self.tick_id = None
            return False
        return True

    def do_snapshot(self, snapshot):
        w, h = self.get_width(), self.get_height()
        w -= 4  # leave room for the live markers
        sx, sy = w / self.SPAN, (h / 2 - 5) / self.extent
        fg = self.get_color()
        for k in (-2, -1, 0, 1, 2):
            y = round(h / 2 + k * (h / 2 - 5) / 2)
            snapshot.append_color(faded(fg, 0.19 if k == 0 else 0.09), grect(0, y, w, 1))
        for second in range(1, int(self.SPAN)):
            snapshot.append_color(faded(fg, 0.055), grect(round(sx * second), 5, 1, h - 10))
        if len(self.samples) < 2:
            return
        now = max(self.get_frame_clock().get_frame_time() / 1e6, self.samples[-1][0])
        stroke = Gsk.Stroke.new(2)
        stroke.set_line_cap(Gsk.LineCap.ROUND)
        stroke.set_line_join(Gsk.LineJoin.ROUND)
        snapshot.push_clip(grect(0, 0, w + 4, h))
        for axis, (_, color) in enumerate(self.LINES):
            b = Gsk.PathBuilder()
            samples = iter(self.samples)
            t, values, _ = next(samples)
            px, py = w - (now - t) * sx, h / 2 - values[axis] * sy
            b.move_to(px, py)
            for t, values, gap in samples:
                x, y = w - (now - t) * sx, h / 2 - values[axis] * sy
                if gap:
                    b.line_to(px, py)
                    b.move_to(x, y)
                else:
                    # Joining at midpoints gives adjacent curves a common tangent.
                    b.quad_to(px, py, (px + x) / 2, (py + y) / 2)
                px, py = x, y
            b.line_to(px, py)
            if now - t <= self.MAX_GAP and px < w:
                b.line_to(w, py)
            ink = rgba(color)
            snapshot.append_stroke(b.to_path(), stroke, ink)
            if now - t <= self.MAX_GAP:
                snapshot.append_fill(circle(w, py, 3.5), Gsk.FillRule.WINDING, ink)
        snapshot.pop()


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
        self.auto_mouse = Adw.SwitchRow(title="Automatic Mouse Mode", visible=False)
        self.bind(self.auto_mouse, "active", lambda v: ("auto_mouse", {"enabled": v}))
        self.speed_row = Adw.ActionRow(title="Pointer Speed", visible=False)
        self.speed = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 10, 300, 5)
        self.speed.set_hexpand(True)
        self.speed.set_size_request(110, -1)
        self.speed.set_valign(Gtk.Align.CENTER)
        self.speed.set_round_digits(0)
        self.speed.set_value(50)
        self.speed.add_mark(50, Gtk.PositionType.BOTTOM, None)
        self.speed.update_property([Gtk.AccessibleProperty.LABEL], ["Pointer speed in percent"])
        self.speed_value = Gtk.Label(label="50%", width_chars=5, xalign=1, css_classes=["numeric"])
        self.speed.connect("value-changed", lambda scale: self.speed_value.set_label(f"{scale.get_value():.0f}%"))
        self.bind(self.speed.get_adjustment(), "value", lambda v: ("mouse_speed", {"percent": round(v)}))
        self.speed_row.add_suffix(self.speed)
        self.speed_row.add_suffix(self.speed_value)
        self.bind(self.mode, "selected", lambda v: ("mode", {"mode": "joycons" if v else "pro"}))
        self.bind(self.imu, "selected", lambda v: ("imu_source", {"source": "left" if v else "right"}))
        self.bind(self.drift, "active", lambda v: ("gyro_autocal", {"enabled": v}))
        self.users = property_row("In Use By")

        prefs = Adw.PreferencesPage()
        prefs.add(group(None, hero))
        prefs.add(group(None, self.auto_mouse, self.speed_row))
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
                put(label, "label", battery_label(jc))
            else:
                put(label, "label", "Connecting…" if jc else "Asleep" if d.known(side)[0] else "Not Paired")
        mouse = state.get("mouse_side")
        put(self.hint, "visible", len(d.joycons) < 2 and not mouse)
        put(self.auto_mouse, "visible", "auto_mouse" in state)
        self.sync(self.auto_mouse, "active", bool(state.get("auto_mouse")))
        put(self.speed_row, "visible", "mouse_speed" in state)
        put(self.speed_row, "sensitive", self.auto_mouse.get_active())
        self.sync(self.speed.get_adjustment(), "value", state.get("mouse_speed", 50))
        if mouse:
            click, secondary = ("L", "ZL") if mouse == "left" else ("R", "ZR")
            subtitle = (f"{NAMES[mouse]} active · {click} clicks and {secondary} right-clicks. "
                        "Move the stick to scroll or press it to middle-click.")
        elif len(d.joycons) > 1:
            subtitle = "Connect just one Joy-Con to use it as a mouse."
        else:
            subtitle = "Place a single Joy-Con on its rail to use it as a mouse. Lift it to play."
        put(self.auto_mouse, "subtitle", subtitle)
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
        self.last_legend = 0.0
        legend = Gtk.Box(homogeneous=True)
        self.legend = []
        for name, color in MotionGraph.LINES:
            label = Gtk.Label(use_markup=True, css_classes=["caption", "numeric"])
            legend.append(label)
            self.legend.append((label, name, color))
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=12,
                       margin_bottom=12, margin_start=12, margin_end=12)
        card.append(self.graph)
        card.append(legend)
        graph_row = Adw.PreferencesRow(child=card, activatable=False, focusable=False)

        self.serial, self.firmware, self.address = map(
            property_row, ("Serial Number", "Firmware", "Bluetooth Address"))
        disconnect = Adw.ActionRow(title="_Disconnect", use_underline=True, activatable=True)
        disconnect.connect("activated", self.disconnect_joycon)

        self.live_only = [
            group("Motion", graph_row,
                  button_row("Orientation", "Use the current direction as straight ahead", "Re-center",
                             self.recenter)),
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

    def recenter(self):
        self.driver.action("reset_orientation")
        self.graph.clear()
        self.last_legend = 0.0

    def fast(self):
        self.art.refresh()
        self.graph.refresh()
        if self.graph.samples:
            t, values, _ = self.graph.samples[-1]
            if t - self.last_legend >= 0.1:
                self.last_legend = t
                for (label, name, color), v in zip(self.legend, values):
                    put(label, "label", f'<span foreground="{color}">●</span> {name} <b>{round(v)}°</b>')

    def slow(self):
        d = self.driver
        jc = d.joycons.get(self.side)
        mac, known = d.known(self.side)
        info = jc["info"] if jc else known or {}
        for widget in (self.battery, self.input, *self.live_only, self.disconnect_group):
            put(widget, "visible", bool(jc))
        put(self.connection, "subtitle",
            "Connected · Mouse mode" if d.state.get("mouse_side") == self.side else
            ("Connected" if jc["ready"] else "Connecting…") if jc else
            "Asleep. Press any button on it to reconnect." if known else
            "Not paired. Press the small sync button on its rail.")
        put(self.serial, "subtitle", GLib.markup_escape_text(info.get("serial") or "Unknown"))
        put(self.firmware, "subtitle", GLib.markup_escape_text(info.get("firmware") or "Unknown"))
        put(self.address, "subtitle", (jc["mac"] if jc else mac) or "Unknown")
        if not jc:
            return
        charge = "Fully charged" if jc["charge"] == 0x20 else "Charging" if is_charging(jc) else "Not charging"
        mv = jc["battery_mv"]
        detail = f"{charge} · {mv / 1000:.2f} V reported" if 0 < mv < 5000 else charge
        put(self.battery, "subtitle", detail if jc["battery_pct"] is not None else "Waiting for a reading")
        put(self.battery_value, "label", battery_label(jc))
        put(self.battery_image, "icon-name", battery_icon(jc))
        slow = 0 < jc["rate_hz"] < 100
        put(self.input, "subtitle", "Slower than usual. Other Bluetooth devices may be busy." if slow
            else "Running at full speed" if jc["rate_hz"] else "Waiting for input")
        put(self.input_value, "label", f"{jc['rate_hz']:.0f} per second")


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
