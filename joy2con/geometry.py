# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared Joy-Con 2 sprite layout for GTK and Qt, in original image coordinates."""

import math

# Native dimensions of gnome/assets/joycon-{left,right}.png
JC_W, JC_H = 293.0, 776.0

# Exact pixel-measured button cap coordinates (inset inside each dark slot) in 293 x 776 sprite space:
# name -> (shape, cx, cy, w, h, r)
BUTTONS = {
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

STICKS = {
    "left": (131.5, 203.0, 52.0, 60.5, 9.5),    # cx, cy, cap_r, collar_r, max_travel
    "right": (160.5, 392.0, 52.0, 59.0, 9.5),
}
CAP_HALF = 58.0  # half-width of cap-{left,right}.png (116 x 116)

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

LEDS = {
    "left": (262.0, (348.0, 374.5, 400.5, 427.5)),
    "right": (30.1, (348.0, 374.5, 400.5, 427.5)),
}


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


def bumper_points(side):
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
    return outer + inner[::-1]


def bumper_edge_points(side):
    """Outer lip stroke path of L/R (L1/R1) for soft edge highlight."""
    return [(x, y) if side == "left" else (JC_W - x, y) for x, y in _BUMPER_OUTER_LEFT]


def trigger_points(side):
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
    return outer + inner[::-1]
