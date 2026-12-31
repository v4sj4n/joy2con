#!/usr/bin/env bash
# Adds the JoyCons2 app to your app menu (no root). ./install.sh --uninstall removes it.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
data=${XDG_DATA_HOME:-$HOME/.local/share}
app=$data/joycons-gnome
desktop=$data/applications/local.joycons.App.desktop
if [[ ${1:-} == --uninstall ]]; then
    rm -f "$app/joycons.py" "$app/joy2con/battery.py" "$app/joy2con/branding.py" "$app/joy2con/geometry.py" "$app/assets/joycon-left.png" "$app/assets/joycon-right.png" \
          "$app/assets/cap-left.png" "$app/assets/cap-right.png" "$desktop"
    rmdir "$app/assets" "$app/joy2con" "$app" 2>/dev/null || true
    echo "Removed."
    exit 0
fi
install -Dm644 "$here/../joy2con/battery.py" "$app/joy2con/battery.py"
install -Dm644 "$here/../joy2con/branding.py" "$app/joy2con/branding.py"
install -Dm644 "$here/../joy2con/geometry.py" "$app/joy2con/geometry.py"
install -Dm755 "$here/joycons.py" "$app/joycons.py"
install -Dm644 "$here/assets/joycon-left.png" "$app/assets/joycon-left.png"
install -Dm644 "$here/assets/joycon-right.png" "$app/assets/joycon-right.png"
install -Dm644 "$here/assets/cap-left.png" "$app/assets/cap-left.png"
install -Dm644 "$here/assets/cap-right.png" "$app/assets/cap-right.png"
mkdir -p "$(dirname "$desktop")"
sed "s|@DIR@|$app|" "$here/local.joycons.App.desktop" > "$desktop"
echo "Installed. Open \"JoyCons2\" from your app menu."
