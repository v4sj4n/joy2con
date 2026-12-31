# Changelog

## 0.1.0b4

- The app now appears as **JoyCons2** in the GNOME and KDE Plasma launchers, window titles and KDE tray.
- The `joy2con` command, package name and driver service are unchanged. Existing settings carry over.

## 0.1.0b3

- The launcher selects GNOME or KDE Plasma automatically. Both apps now show live controller artwork and pointer controls.
- Added automatic desktop mouse mode for one Joy-Con with adjustable pointer speed. The default is 50%.
- Smoothed the JoyCons2 motion graph and kept rotations continuous across ±180°.
- Updated the battery estimate using measured Joy-Con 2 discharge data.
- Added Debian, RPM and Arch Linux packages for x64 and ARM64.

## 0.1.0b1 (first beta)

- Pairs Switch 2 Joy-Cons (L and R) over Bluetooth LE and reconnects them on a button press
- Presents them as one Pro Controller or two original Joy-Cons through `/dev/uhid`,
  for the kernel's `hid-nintendo` driver, Steam, SDL and Wine
- Motion at the full report rate with factory calibration and drift correction at rest
- Rumble, player lights and battery level
- KDE app and tray icon with live buttons, sticks, motion, battery and link statistics
- `install.sh` for a per-user install on any distribution, and an Arch package
