#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Renders the images in docs/:

- joycons2-dark.png, joycons2-light.png: README banners on a transparent
  background, for GitHub's dark and light themes
- social-preview.png: the card GitHub shows when the repository is linked
- joycons2-kde.png, kde-joycon.png: the app, rendered off-screen
  against tools/demo_daemon.py (needs KDE's platform theme for the styling)

    python3 tools/docs_images.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
sys.path.insert(0, str(ROOT))

from joy2con.branding import APP_NAME  # noqa: E402
from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QRadialGradient  # noqa: E402

THEMES = {
    "dark": {"text": "#f0f6fc", "muted": "#a8b3c1", "glow": 55},
    "light": {"text": "#1f2328", "muted": "#505d6b", "glow": 45},
}
SCALE = 2


def draw_joycon(p: QPainter, side: str, cx: float, cy: float, height: float, angle: float, theme: dict) -> None:
    sprite = QImage(str(ROOT / "gnome" / "assets" / f"joycon-{side}.png"))
    if sprite.isNull():
        raise ValueError(f"Missing Joy-Con artwork for {side}")
    width = height * sprite.width() / sprite.height()
    p.save()
    p.translate(cx, cy)
    p.rotate(angle)
    radius = height * 0.63
    gradient = QRadialGradient(QPointF(0, 0), radius)
    glow = QColor("#34c9ff" if side == "left" else "#ff714f")
    glow.setAlpha(theme["glow"])
    gradient.setColorAt(0.0, glow)
    glow.setAlpha(0)
    gradient.setColorAt(1.0, glow)
    p.fillRect(QRectF(-radius, -radius, 2 * radius, 2 * radius), gradient)
    p.drawImage(QRectF(-width / 2, -height / 2, width, height), sprite)
    p.restore()


def wordmark(p: QPainter, rect: QRectF, size: float, theme: dict) -> None:
    font = QFont(["Adwaita Sans", "Inter", "Sans Serif"])
    font.setPixelSize(round(size))
    font.setWeight(QFont.Weight.Bold)
    font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 97)
    p.setFont(font)
    p.setPen(QColor(theme["text"]))
    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, APP_NAME)


def caption(p: QPainter, rect: QRectF, size: float, text: str, color: str) -> None:
    font = QFont(["Adwaita Sans", "Inter", "Sans Serif"])
    font.setPixelSize(round(size))
    p.setFont(font)
    p.setPen(QColor(color))
    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)


def canvas(w: int, h: int, background: str | None, scale: int = SCALE) -> tuple[QImage, QPainter]:
    img = QImage(w * scale, h * scale, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor(background) if background else Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.scale(scale, scale)
    return img, p


def banner(theme_name: str) -> None:
    theme = THEMES[theme_name]
    w, h = 1280, 400
    img, p = canvas(w, h, None)
    draw_joycon(p, "left", 245, 200, 355, -9, theme)
    draw_joycon(p, "right", w - 245, 200, 355, 9, theme)
    wordmark(p, QRectF(0, 64, w, 160), 119, theme)
    caption(p, QRectF(0, 227, w, 48), 32, "Switch 2 Joy-Cons on Linux", theme["text"])
    caption(p, QRectF(0, 284, w, 40), 24, "GNOME   ·   KDE Plasma", theme["muted"])
    p.end()
    img.save(str(DOCS / f"joycons2-{theme_name}.png"))


def social_preview() -> None:
    theme = THEMES["dark"]
    w, h = 1280, 640
    img, p = canvas(w, h, "#0d1117", scale=1)
    draw_joycon(p, "left", 215, 320, 500, -9, theme)
    draw_joycon(p, "right", w - 215, 320, 500, 9, theme)
    wordmark(p, QRectF(0, 195, w, 170), 124, theme)
    caption(p, QRectF(0, 360, w, 50), 34, "Switch 2 Joy-Cons on Linux", theme["muted"])
    caption(p, QRectF(0, 420, w, 40), 24, "GNOME   ·   KDE Plasma", theme["muted"])
    p.end()
    img.save(str(DOCS / "social-preview.png"))


def screenshots() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        sock = os.path.join(tmp, "demo.sock")
        demo = subprocess.Popen([sys.executable, str(ROOT / "tools" / "demo_daemon.py"), sock])
        try:
            for _ in range(50):
                if os.path.exists(sock):
                    break
                time.sleep(0.1)
            env = dict(os.environ, JOY2CON_SOCKET=sock, QT_QPA_PLATFORM="offscreen",
                       QT_QPA_PLATFORMTHEME="kde", QT_SCALE_FACTOR=str(SCALE), JOY2CON_SHOT_MS="6000")
            shots = (("joycons2-kde.png", []), ("kde-joycon.png", ["--page", "right"]))
            for name, extra in shots:
                subprocess.run([sys.executable, "-m", "joy2con", "--screenshot", str(DOCS / name),
                                "--size", "540x1080", *extra], cwd=ROOT, env=env, check=True)
        finally:
            demo.terminate()


if __name__ == "__main__":
    DOCS.mkdir(exist_ok=True)
    app = QGuiApplication([sys.argv[0], "-platform", "offscreen"])
    banner("dark")
    banner("light")
    social_preview()
    screenshots()
    print("wrote", ", ".join(sorted(f.name for f in DOCS.glob("*.png"))))
