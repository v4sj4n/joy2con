#!/usr/bin/env bash
# Adds the JoyCons2 app to your app menu (no root). ./install.sh --uninstall removes it.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
data=${XDG_DATA_HOME:-$HOME/.local/share}
app=$data/joycons-gnome
desktop=$data/applications/local.joycons.App.desktop
if [[ ${1:-} == --uninstall ]]; then
    rm -f "$app/joycons.py" "$desktop"
    rmdir "$app" 2>/dev/null || true
    echo "Removed."
    exit 0
fi
install -Dm755 "$here/joycons.py" "$app/joycons.py"
mkdir -p "$(dirname "$desktop")"
sed "s|@DIR@|$app|" "$here/local.joycons.App.desktop" > "$desktop"
echo "Installed. Open \"JoyCons2\" from your app menu."
