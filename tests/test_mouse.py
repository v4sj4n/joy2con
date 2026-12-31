# SPDX-License-Identifier: GPL-3.0-or-later
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from joy2con.mouse import DEFAULT_SPEED, OpticalMouse, REPORT
from joy2con.switch1 import Inputs


class MouseTests(unittest.TestCase):
    def setUp(self):
        device = patch("joy2con.mouse.UHIDDevice")
        self.dev = device.start().return_value
        self.addCleanup(device.stop)
        self.mouse = OpticalMouse("right")
        self.t = 0

    def feed(self, x=0, y=0, *, surface=(2365, 151), right=0, left=0, shared=0, stick=0, dt=0.01,
             speed=DEFAULT_SPEED):
        self.t += dt
        self.mouse.update(SimpleNamespace(t=self.t, mouse=(x, y, *surface), b4=right,
                                          b5=shared, b6=left, stick=(0, stick)), speed)

    def reports(self):
        return [REPORT.unpack(call.args[0]) for call in self.dev.send_input.call_args_list]

    def test_surface_and_wrapping_counters(self):
        self.feed(surface=(0, 0))
        self.feed(surface=(4607, 3080))
        self.feed(65534, 1)
        self.assertFalse(self.mouse.active)
        self.feed(2, 65535)
        self.assertTrue(self.mouse.active)
        self.feed(2, 65535)
        self.assertEqual(self.reports(), [(0, 2, -1, 0)])  # 50% default

    def test_lift_and_resume_never_jump(self):
        self.feed()
        self.feed(right=64)
        self.feed(100, 50, surface=(4607, 3080), right=64)
        self.assertFalse(self.mouse.active)
        self.feed(500, 900, right=64)
        self.feed(500, 900, right=64)
        self.feed(600, 600, dt=0.2)
        self.feed(600, 600)
        self.assertEqual(self.reports(), [(1, 0, 0, 0), (0, 0, 0, 0)])

    def test_speed_preserves_slow_motion_and_changes_live(self):
        self.feed(10, 10)
        for i in range(1, 5):
            self.feed(10 + i, 10 - i, speed=25)
        self.feed(16, 5, speed=200)
        self.assertEqual(self.reports(), [(0, 1, -1, 0), (0, 4, -2, 0)])

    def test_buttons_and_gamepad_mask(self):
        for side, click in (("right", 4), ("left", 8)):
            with self.subTest(side=side):
                self.mouse = OpticalMouse(side)
                self.dev.reset_mock()
                self.feed()
                self.feed(**{side: 64})
                self.feed(**{side: 128})
                self.feed(shared=click)
                inputs = Inputs()
                inputs.right = inputs.left = inputs.shared = 255
                inputs.rstick = inputs.lstick = (1, 1)
                self.mouse.mask_gamepad(inputs)
                self.assertEqual(getattr(inputs, side), 63)
                self.assertEqual(inputs.shared, 255 ^ click)
                self.assertEqual(getattr(inputs, side[0] + "stick"), (0, 0))
                self.mouse.close()
                self.assertEqual([r[0] for r in self.reports()], [1, 2, 4, 0])

    def test_wheel_deadzone_and_rate(self):
        self.feed()
        for _ in range(100):
            self.feed(stick=0.18)
        self.assertFalse(self.reports())
        for _ in range(100):
            self.feed(stick=1)
        for _ in range(50):
            self.feed(stick=-1, dt=0.02)
        wheel = [r[3] for r in self.reports()]
        self.assertAlmostEqual(wheel.count(1), 16, delta=1)
        self.assertAlmostEqual(wheel.count(-1), 16, delta=1)
