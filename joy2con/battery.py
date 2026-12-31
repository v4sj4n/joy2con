# SPDX-License-Identifier: GPL-3.0-or-later
"""Estimate Joy-Con 2 run time remaining from common BLE report 0x05."""

# The voltage in bytes 0x1f–0x20 is lower than the cell voltage. Interpolate
# measurements of remaining play time from a full discharge of two Joy-Con 2s.
# https://github.com/JoeGeC/joycon2android/blob/main/docs/protocol.md#battery
_DISCHARGE = ((2390, 0), (2804, 1), (2997, 3), (3090, 5), (3127, 8),
              (3135, 12), (3178, 20), (3212, 30), (3242, 40), (3279, 50),
              (3345, 60), (3423, 70), (3503, 80), (3592, 90), (3685, 100))


def battery_percent(mv: float, charge: int = 0) -> int:
    """Estimate percent from reported millivolts, honoring the full-charge flag."""
    if charge == 0x20:
        return 100
    if mv <= _DISCHARGE[0][0]:
        return 0
    for (v0, p0), (v1, p1) in zip(_DISCHARGE, _DISCHARGE[1:]):
        if mv <= v1:
            return round(p0 + (p1 - p0) * (mv - v0) / (v1 - v0))
    return 100
