# SPDX-License-Identifier: GPL-3.0-or-later
"""joy2con command line.

  joy2con            open JoyCons2 for the current desktop
  joy2con gnome      open JoyCons2 (GTK and libadwaita)
  joy2con kde        open JoyCons2 (Kirigami and tray icon)
  joy2con daemon     run the driver (normally started by systemd --user)
  joy2con setup      one-time Bluetooth configuration (asks for your password)
  joy2con status     print what the driver sees
"""

import importlib
import json
import os
import socket
import subprocess
import sys
from pathlib import Path


def status() -> int:
    from .daemon import socket_path
    try:
        s = socket.socket(socket.AF_UNIX)
        s.connect(str(socket_path()))
    except OSError:
        print("joy2con driver is not running (systemctl --user start joy2con)")
        return 1
    f = s.makefile("rb")
    for line in f:
        msg = json.loads(line)
        if msg.get("type") == "state":
            st = msg["state"]
            print(f"mode: {st['mode']}, scanning: {st['scanning']}")
            for side, j in st["joycons"].items():
                print(f"  {side}: {j['mac']} {j['rate_hz']:.0f} Hz, battery {j['battery_pct']}%, "
                      f"{'paired' if j['info'].get('paired') else 'not paired'}")
            for e in st["emulated"].values():
                users = ", ".join(c["name"] for c in e["consumers"]) or "nobody"
                print(f"  emulated {e['name']}: used by {users}")
            return 0
    return 1


def desktop_order(cmd: str, args: list[str]) -> tuple[str, ...]:
    if cmd in ("kde", "gnome"):
        return (cmd,)
    if "--hidden" in args or "--screenshot" in args:
        return ("kde",)
    desktops = os.environ.get("XDG_CURRENT_DESKTOP") or os.environ.get("XDG_SESSION_DESKTOP", "")
    for name in desktops.lower().split(":"):
        if name in ("kde", "plasma"):
            return ("kde", "gnome")
        if name == "gnome":
            break
    return ("gnome", "kde")


def launch(cmd: str, args: list[str]) -> int:
    errors = []
    for desktop in desktop_order(cmd, args):
        if desktop == "gnome":
            # The wheel and native packages include the GTK client under
            # joy2con. In a source checkout it lives alongside the driver.
            module = "joy2con.gnome.joycons" if Path(__file__).with_name("gnome").is_dir() else "gnome.joycons"
        else:
            module = "joy2con.app"
        try:
            ui = importlib.import_module(module)
        except (ImportError, ValueError) as exc:
            errors.append(f"{desktop}: {exc}")
            continue
        result = ui.main(args)
        if result != 1 or desktop != "kde":
            return result
        errors.append("kde: could not load Kirigami and Kirigami Addons")
    print("Could not start JoyCons2 (" + ", ".join(errors) + ").", file=sys.stderr)
    print("Install PyGObject, GTK 4 and libadwaita for GNOME or PySide6, Kirigami, "
          "Kirigami Addons and qqc2-desktop-style for KDE.", file=sys.stderr)
    return 1


def main() -> int:
    args = sys.argv[1:]
    if args and args[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd = args[0] if args and not args[0].startswith("-") else "app"
    rest = args[1:] if args and not args[0].startswith("-") else args
    if cmd == "daemon":
        from . import daemon
        daemon.main(rest)
        return 0
    if cmd == "setup":
        script = Path(__file__).parent / "data" / "setup-bluetooth.sh"
        return subprocess.call(["pkexec", "bash", str(script)])
    if cmd == "status":
        return status()
    if cmd in ("app", "ui", "gnome", "kde"):
        return launch(cmd, rest)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
