# SPDX-License-Identifier: GPL-3.0-or-later
import unittest

from joy2con.battery import battery_percent
from joy2con.switch1 import battery_nibble


class BatteryTests(unittest.TestCase):
    def test_reported_voltages(self):
        for mv, expected in ((2390, 0), (2804, 1), (3131, 10), (3222, 33),
                             (3279, 50), (3406, 68), (3685, 100)):
            with self.subTest(mv=mv):
                self.assertEqual(battery_percent(mv), expected)

    def test_range_and_order(self):
        readings = [battery_percent(mv) for mv in range(0, 4501)]
        self.assertEqual(readings[0], 0)
        self.assertEqual(readings[-1], 100)
        self.assertEqual(readings, sorted(readings))

    def test_charge_status(self):
        self.assertEqual(battery_percent(3503, 0x20), 100)
        self.assertEqual(battery_percent(3503, 0x34), 80)
        self.assertEqual(battery_nibble(3222, False), 4)
        self.assertEqual(battery_nibble(3222, True), 5)
