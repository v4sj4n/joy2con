<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/joy2con-dark.png">
    <img alt="joy2con — Switch 2 Joy-Cons on Linux with GNOME and KDE Plasma" src="docs/joy2con-light.png" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/v4sj4n/joy2con/releases"><img alt="Latest release" src="https://img.shields.io/github/v/release/v4sj4n/joy2con?include_prereleases&label=release&color=ff8c5f"></a>
  <img alt="Status: beta" src="https://img.shields.io/badge/status-beta-9be1e6">
  <a href="https://github.com/v4sj4n/joy2con/actions/workflows/check.yml"><img alt="Checks" src="https://github.com/v4sj4n/joy2con/actions/workflows/check.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License: GPL-3.0-or-later" src="https://img.shields.io/badge/license-GPL--3.0--or--later-blue"></a>
  <img alt="Linux x64 and ARM64" src="https://img.shields.io/badge/Linux-x64%20%7C%20ARM64-informational?logo=linux&logoColor=white">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white">
</p>

joy2con is a Linux driver for the Nintendo Switch 2 Joy-Cons. It pairs with
them over Bluetooth and presents them to the system as original Switch
controllers, which the kernel, Steam, SDL games and Wine already understand.
Use both Joy-Cons as a gamepad or place one on its rail to control the mouse.
Run `joy2con` to open JoyCons2 on GNOME or the Kirigami app on KDE Plasma.
Both show live input, motion and battery levels. If the preferred interface
is unavailable, the launcher tries the other one.

> [!WARNING]
> joy2con is in beta and has been tested on one PC so far (details under
> [Compatibility](#compatibility)). If something doesn't work on yours, please
> [open an issue](https://github.com/jacc/joy2con/issues/new?template=bug_report.yml)
> with your Bluetooth adapter and distribution.

## Why it's needed

The Switch 2 Joy-Cons don't use Bluetooth Classic like the originals, and they
skip standard Bluetooth LE pairing. Your desktop's Bluetooth settings can see
them but never finish pairing, and no kernel driver exists for them yet.
joy2con speaks their protocol directly, so nothing else on your system has to
change to use them.

## Features

- Both Joy-Cons as one Pro Controller, or each as its own Joy-Con, switchable at any time
- Gyro and accelerometer at the controller's full rate, calibrated from each
  Joy-Con's factory data, with drift corrected whenever it lies still
- Rumble from games, converted for the Joy-Con 2's motors
- Player lights set by the game, and battery level reported to the system
- Pairing from the PC, after which a button press wakes the Joy-Con and it reconnects
- Automatic mouse mode with adjustable pointer speed for a single Joy-Con
- JoyCons2 for GNOME and a KDE app with a tray icon

### GNOME and KDE Plasma

JoyCons2 on GNOME (left) and joy2con on KDE Plasma (right) share the same
driver and mouse settings. The screenshots use simulated controller data.

<p align="center">
  <img alt="GNOME showing both Joy-Cons and pointer speed set to 50%" src="gnome/screenshot-home.png" width="48%">
  &nbsp;
  <img alt="KDE showing both Joy-Cons and pointer speed set to 50%" src="docs/kde-home.png" width="48%">
</p>

<details>
<summary>Battery, input rate and motion graphs on both desktops</summary>

<p align="center">
  <img alt="Right Joy-Con details in JoyCons2" src="gnome/screenshot-joycon.png" width="48%">
  &nbsp;
  <img alt="Right Joy-Con details in the KDE app" src="docs/kde-joycon.png" width="48%">
</p>

</details>

## Automatic mouse mode

Connect just one Joy-Con and place its rail on a desk. Moving it controls the
desktop pointer. Lifting it or connecting the second Joy-Con restores normal
gamepad controls. Mouse mode runs in the driver, even with both apps closed.

| Action | Left Joy-Con | Right Joy-Con |
|---|---|---|
| Click | L | R |
| Right-click | ZL | ZR |
| Middle-click | Press stick | Press stick |
| Scroll | Move stick up or down | Move stick up or down |

On either home page, use **Automatic Mouse Mode** to turn this off or
**Pointer Speed** to adjust movement from 10% to 300%. The default is 50%.
Changes apply immediately and persist across restarts.

<p align="center">
  <img alt="Right Joy-Con active in mouse mode with the Pointer Speed slider at 50%" src="gnome/screenshot-mouse.png" width="480">
</p>

## Motion and battery in JoyCons2

This fork adds [JoyCons2](gnome), a GTK 4 and libadwaita app for the
[joy2con driver](https://github.com/jacc/joy2con). The motion graph follows
rotations past ±180°. Re-center resets the graph and sets the current direction
as straight ahead.

Battery percentages estimate remaining play time using a
[measured Joy-Con 2 discharge curve](https://github.com/JoeGeC/joycon2android/blob/main/docs/protocol.md#battery).
JoyCons2 includes the same calculation as this fork's driver and smooths brief
voltage dips. Older drivers may show different percentages outside JoyCons2.

The [Linux packages](#linux-releases) include JoyCons2. To install just the
GNOME app from source, first install the [driver](#install), PyGObject, GTK 4
and libadwaita.

```sh
git clone https://github.com/v4sj4n/joy2con.git
cd joy2con
./gnome/install.sh        # no root; ./gnome/install.sh --uninstall removes the app
```

## Compatibility

| Controller | Status |
|---|---|
| Joy-Con 2 (L) and (R) | Supported |
| Switch 2 Pro Controller | Not yet |
| Nintendo Switch Online GameCube controller | Not yet |

| Used through | Status |
|---|---|
| Kernel `hid-nintendo` driver (evdev, `/dev/input`) | Tested |
| SDL games | Tested |
| Steam and Steam Input | Should work (Steam supports the original controllers); not tested yet |
| Wine and Proton | Should work through SDL; not tested yet |

Tested on CachyOS with Linux 7.3, BlueZ 5.87, KDE Plasma 6, Python 3.14 and
PySide6 6.12, a UGREEN BT 6.0 USB adapter, and Joy-Cons on firmware 2.1.4.

**Got it working on your distribution?** Please file a
[compatibility report](https://github.com/jacc/joy2con/issues/new?template=compatibility.yml)
with your distribution, Bluetooth adapter and the programs you used, plus
anything that didn't work. Reports are collected under the
[compatibility label](https://github.com/jacc/joy2con/issues?q=label%3Acompatibility)
and fill in the tables above.

## Linux releases

Starting with v0.1.0b3, packages on [GitHub Releases](https://github.com/v4sj4n/joy2con/releases)
include the driver, both desktop apps, a user service, an icon and a device rule.
Run `uname -m` and pick the corresponding architecture.

| Distribution | x64 (`x86_64`) | ARM64 (`aarch64`) |
|---|---|---|
| Debian / Ubuntu | `*_amd64.deb` | `*_arm64.deb` |
| Fedora | `*.x86_64.rpm` | `*.aarch64.rpm` |
| Arch Linux / Arch Linux ARM | `*-x86_64.pkg.tar.zst` | `*-aarch64.pkg.tar.zst` |

Install the downloaded file with `sudo apt install ./<file>.deb`,
`sudo dnf install ./<file>.rpm` or `sudo pacman -U ./<file>.pkg.tar.zst`.
The packages require Python 3.11+, GTK 4.14+, libadwaita 1.5+ and BlueZ 5.66+.
For the native Plasma interface, also install the [KDE dependencies](#install).
Follow [Setup](#setup) after installing. The separate `.tar.gz` downloads
contain the standalone driver and the GNOME installer.

To build packages locally with pip and nFPM 2.49.2 on Linux, run
`./packaging/packages.sh x86_64` or `./packaging/packages.sh aarch64`.
The files appear in `dist/packages/`. The Release workflow builds both
architectures on native runners. A tag matching the project version, such
as `v0.1.0b3`, publishes the packages and SHA256SUMS. Manual runs only
upload workflow artifacts.

## Install

The driver needs Python 3.11+ and BlueZ 5.66+. For a desktop interface,
install the corresponding libraries from your distribution.

- **GNOME** uses PyGObject, GTK 4.14+ and libadwaita 1.5+.
- **KDE Plasma** uses PySide6, Kirigami 6, Kirigami Addons and qqc2-desktop-style.

<details>
<summary>Install KDE dependencies</summary>

```sh
# Arch Linux
sudo pacman -S --needed pyside6 kirigami kirigami-addons qqc2-desktop-style

# Fedora
sudo dnf install python3-pyside6 kf6-kirigami kf6-kirigami-addons kf6-qqc2-desktop-style

# Debian 13
sudo apt install python3-pyside6.qtwidgets python3-pyside6.qtnetwork python3-pyside6.qtqml \
  python3-pyside6.qtquick python3-pyside6.qtquickcontrols2 qml6-module-org-kde-kirigami \
  qml6-module-org-kde-kirigamiaddons-formcard qml6-module-org-kde-desktop
```

</details>

To install from source on either desktop, run

```sh
git clone https://github.com/v4sj4n/joy2con.git
cd joy2con
./install.sh        # into your home folder, no root; ./install.sh --uninstall removes it
```

The script tells you if it needs anything it can't do itself, such as
permission to create controllers through `/dev/uhid`. Steam's device rules,
installed with Steam on most distributions, already grant that.

## Setup

```sh
joy2con setup                          # one-time Bluetooth settings; asks for your password
systemctl --user enable --now joy2con  # start the driver now and at every login
joy2con                                # open the app
```

Then press the small sync button on a Joy-Con's rail. joy2con pairs it,
flashes the player lights and plays a click. From then on, pressing any
button wakes it and it reconnects by itself.

`joy2con setup` edits `/etc/bluetooth/main.conf` (keeping the original as
`main.conf.joy2con.bak`) and restarts Bluetooth, which briefly disconnects
your other Bluetooth devices. It sets:

- the connection interval to 7.5 ms, the shortest Bluetooth allows. The
  Joy-Con 2 uses whatever interval the PC offers, and BlueZ's default of
  30 to 50 ms would limit it to about 20 updates a second.
- BlueZ's experimental features, which provide the low-power scan joy2con
  uses to notice a Joy-Con waking up.

To keep the KDE tray icon at login, copy `joy2con-tray.desktop` (in
`/usr/share/joy2con/` for the Linux packages, `data/` in the source) to
`~/.config/autostart/`.

## Usage

| Command | What it does |
|---|---|
| `joy2con` | Opens the app for the current desktop. Closing the window leaves the driver running. |
| `joy2con gnome` | Opens JoyCons2 using GTK and libadwaita. |
| `joy2con kde` | Opens the Kirigami app with a tray icon where supported. |
| `joy2con status` | Prints the connected Joy-Cons, their report rates and battery, and which programs use them. |
| `joy2con daemon [-v]` | Runs the driver in the foreground, normally done by the systemd service. |
| `joy2con setup` | Applies the Bluetooth settings above. |

In the app, "Appear as" switches between one Pro Controller and two separate
Joy-Cons. In Pro Controller mode, "Motion controls from" picks which Joy-Con
supplies the gyro.

## Troubleshooting

**A Joy-Con won't connect, or input stutters.** Close your desktop's
Bluetooth "Add device" window if it's open. While it searches for devices the
radio has little time left, so Joy-Cons fail to connect and connected ones
lose input. The app shows a warning while this is happening.

**With both Joy-Cons connected, each reports about 65 times a second instead of 133.**
Some Bluetooth adapters serve only one connection per 7.5 ms, so two Joy-Cons
take turns. On the tested UGREEN adapter one Joy-Con alone reaches 126 reports
a second and two reach about 64 each; changing the radio mode and packet sizes
made no difference. The app says so on each Joy-Con's page when it happens.
That's still the rate original Joy-Cons use, but if you know an adapter that
does better, please share it in an issue.

**A Joy-Con is "paired with a Switch".** joy2con leaves Joy-Cons paired to a
console alone until you choose "Use with this PC" in the app. Pairing with the
PC may replace the console pairing; attaching the Joy-Con to the console pairs
it there again.

**Where are the logs?** `journalctl --user -u joy2con`, and the Diagnostics
page in the app.

## How it works

```
Joy-Con 2 ──BLE──► joy2con daemon ──/dev/uhid──► "Nintendo Switch Pro Controller"
                    (GATT over a raw          ──► hid-nintendo, Steam, SDL, Wine
                     L2CAP socket)
                         │ Unix socket, readable only by you
                         ▼
                    joy2con app and tray
```

The daemon talks to each Joy-Con's GATT service over a raw L2CAP socket, which
keeps BlueZ's pairing attempts out of the way. It decodes the input reports
and creates a virtual original Switch controller through `/dev/uhid`, answering
the host exactly as the real one would: subcommands, SPI flash reads for
calibration, full report mode with three motion samples per report, and
rumble. The daemon runs as your user and needs no root; the app is only a
client of it.

## Development

```sh
python3 -m joy2con daemon -v               # the driver in the foreground, with debug logging
python3 tools/demo_daemon.py /tmp/demo.sock &
JOY2CON_SOCKET=/tmp/demo.sock python3 -m joy2con   # the app against sample data, no Joy-Cons needed
python3 tools/docs_images.py               # regenerate the images in docs/
```

## Not done yet

- Switch 2 Pro Controller and GameCube controller support
- One Joy-Con per Bluetooth adapter, for full rate on adapters that share
- A Flatpak, for Steam Deck and other systems with a read-only root

## Credits

The Joy-Con 2 protocol comes from the community documentation in
[ndeadly/switch2_controller_research](https://github.com/ndeadly/switch2_controller_research).
The optical mouse uses [common-report measurements](https://github.com/JoeGeC/joycon2android/blob/main/docs/protocol.md)
and [surface detection notes](https://github.com/novakpetya/linux-switch2/blob/main/PROTOCOL.md).
SDL's HIDAPI drivers and the kernel's `hid-nintendo` driver were read to see
how hosts drive the original Switch controllers. joy2con contains no code
from these projects.

## License

joy2con is free software under the [GNU General Public License v3.0 or later](LICENSE).

Nintendo Switch and Joy-Con are trademarks of Nintendo. joy2con is not
affiliated with or endorsed by Nintendo. The controller drawings are original
artwork.
