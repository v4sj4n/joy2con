# SPDX-License-Identifier: GPL-3.0-or-later
"""Desktop selection must work without importing either GUI in the driver."""

import configparser
import io
import os
import tomllib
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from joy2con import __main__ as cli
from joy2con.branding import APP_NAME, APP_VERSION


class DesktopTests(unittest.TestCase):
    def test_app_identity(self):
        root = Path(__file__).resolve().parents[1]
        project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
        self.assertEqual(APP_VERSION, project["version"])
        self.assertEqual(APP_NAME, "JoyCons2")
        for path in ("data/joy2con.desktop", "data/joy2con-tray.desktop", "gnome/local.joycons.App.desktop"):
            with self.subTest(path=path):
                desktop = configparser.ConfigParser(interpolation=None)
                desktop.read(root / path)
                self.assertEqual(desktop["Desktop Entry"]["Name"], APP_NAME)

    def test_desktop_names_and_session_fallback(self):
        for name, preferred in (("KDE", "kde"), ("plasma", "kde"), ("ubuntu:GNOME", "gnome"),
                                ("GNOME:KDE", "gnome"), ("", "gnome")):
            with self.subTest(name=name), patch.dict(os.environ, XDG_CURRENT_DESKTOP=name,
                                                    XDG_SESSION_DESKTOP=""):
                self.assertEqual(cli.desktop_order("app", [])[0], preferred)
        with patch.dict(os.environ, XDG_CURRENT_DESKTOP="", XDG_SESSION_DESKTOP="plasma"):
            self.assertEqual(cli.desktop_order("app", []), ("kde", "gnome"))

    def test_explicit_choice_and_tray(self):
        for choice in ("gnome", "kde"):
            self.assertEqual(cli.desktop_order(choice, []), (choice,))
        for args in (["--hidden"], ["--screenshot", "test.png"]):
            self.assertEqual(cli.desktop_order("app", args), ("kde",))

    def test_missing_preferred_toolkit(self):
        for desktop, error in (("KDE", ImportError("PySide6")), ("GNOME", ValueError("Adw"))):
            other = Mock()
            other.main.return_value = 0
            with self.subTest(desktop=desktop), patch.dict(os.environ, XDG_CURRENT_DESKTOP=desktop), \
                    patch.object(cli.importlib, "import_module", side_effect=[error, other]) as load:
                self.assertEqual(cli.launch("app", []), 0)
                self.assertEqual(len(set(call.args[0] for call in load.call_args_list)), 2)
                other.main.assert_called_once_with([])

    @patch.dict(os.environ, XDG_CURRENT_DESKTOP="KDE")
    def test_missing_kirigami_uses_gtk(self):
        kde, gtk = Mock(), Mock()
        kde.main.return_value = 1
        gtk.main.return_value = 0
        with patch.object(cli.importlib, "import_module", side_effect=[kde, gtk]):
            self.assertEqual(cli.launch("app", []), 0)
        gtk.main.assert_called_once_with([])

    def test_explicit_missing_toolkit_reports_error(self):
        with patch("sys.stderr", new_callable=io.StringIO) as err, \
                patch.object(cli.importlib, "import_module", side_effect=ImportError("PySide6")) as load:
            self.assertEqual(cli.launch("kde", []), 1)
            load.assert_called_once_with("joy2con.app")
            self.assertIn("PySide6", err.getvalue())
