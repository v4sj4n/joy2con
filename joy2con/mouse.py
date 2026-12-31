# SPDX-License-Identifier: GPL-3.0-or-later
"""Optical desktop mouse for a single Joy-Con 2."""

import math
import struct

from .uhid import BUS_USB, UHIDDevice

DEFAULT_SPEED = 50

# Unnumbered relative mouse report: three buttons, signed 16-bit X/Y, wheel.
DESCRIPTOR = bytes.fromhex("""
    05 01 09 02 a1 01 09 01 a1 00
    05 09 19 01 29 03 15 00 25 01 75 01 95 03 81 02
    75 05 95 01 81 03
    05 01 09 30 09 31 16 01 80 26 ff 7f 75 10 95 02 81 06
    09 38 15 81 25 7f 75 08 95 01 81 06
    c0 c0
""")
REPORT = struct.Struct("<Bhhb")


def delta(current, previous):
    """Common report 0x05 has cumulative 16-bit counters on both sides."""
    return ((current - previous + 32768) & 0xffff) - 32768


class OpticalMouse:
    def __init__(self, side):
        self.side = side
        self.device = UHIDDevice(name="Joy-Con 2 Mouse", phys="joy2con/mouse", uniq="",
                                 bus=BUS_USB, vendor=0, product=0, version=1,
                                 descriptor=DESCRIPTOR, on_output=lambda _: None)
        self.buttons = 0
        self.reset()

    def reset(self):
        if self.buttons:
            self.device.send_input(REPORT.pack(0, 0, 0, 0))
        self.buttons = 0
        self.active = False
        self.previous = None
        self.scroll = 0.0
        self.remainder_x = self.remainder_y = 0

    def close(self):
        try:
            self.reset()
        finally:
            self.device.close()

    def update(self, state, speed=DEFAULT_SPEED):
        x, y, quality, distance = state.mouse
        # Lifted sensors typically read 0xff in the low byte and ~3100 in
        # the last word. Require two desk readings, with some lift hysteresis.
        limit = 0xfa if self.active else 0xf0
        if not (0 < distance < 1000 and (quality & 0xff) < limit):
            if self.previous is not None:
                self.reset()
            return

        shoulder = state.b6 if self.side == "left" else state.b4
        stick_click = 0x08 if self.side == "left" else 0x04
        buttons = ((shoulder >> 6) & 3) | (4 if state.b5 & stick_click else 0)
        prev = self.previous
        if prev is None or state.t - prev.t > 0.1:
            self.reset()
            # A gamepad button held during placement must not click the desktop.
            self.held = buttons
            self.previous = state
            return
        self.held &= buttons
        buttons &= ~self.held
        self.previous = state
        self.active = True
        dx, dy = delta(x, prev.mouse[0]), delta(y, prev.mouse[1])
        # Reject counter resets and corrupt packets. Each axis saturates
        # at about 2047 counts per optical report.
        if abs(dx) > 4096 or abs(dy) > 4096:
            dx = dy = 0
        # Keep fractions of a count so slow movement works at low speeds.
        x_scaled = dx * speed + self.remainder_x
        y_scaled = dy * speed + self.remainder_y
        dx, dy = int(x_scaled / 100), int(y_scaled / 100)
        self.remainder_x = x_scaled - 100 * dx
        self.remainder_y = y_scaled - 100 * dy

        # Integrate the calibrated stick over time, independent of link rate.
        vertical = max(-1, min(1, state.stick[1]))
        if abs(vertical) < 0.25 or self.scroll * vertical < 0:
            self.scroll = 0.0
        if abs(vertical) >= 0.25:
            speed = (abs(vertical) - 0.25) / 0.75
            self.scroll += math.copysign(16 * speed, vertical) * min(state.t - prev.t, 0.05)
        wheel = int(self.scroll)
        self.scroll -= wheel
        if dx or dy or wheel or buttons != self.buttons:
            self.device.send_input(REPORT.pack(buttons, dx, dy, wheel))
            self.buttons = buttons

    def mask_gamepad(self, inputs):
        """Keep the physical state intact for diagnostics and the GNOME UI."""
        if self.side == "left":
            inputs.left &= ~0xc0
            inputs.shared &= ~0x08
            inputs.lstick = (0.0, 0.0)
        else:
            inputs.right &= ~0xc0
            inputs.shared &= ~0x04
            inputs.rstick = (0.0, 0.0)
