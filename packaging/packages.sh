#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Build the GNOME app and driver for Linux using Python 3.11+, pip and nFPM.
set -euo pipefail
cd "$(dirname "$0")/.."
case ${1:-$(uname -m)} in
    x86_64|amd64) arch=x86_64; export PACKAGE_ARCH=amd64 ;;
    aarch64|arm64) arch=aarch64; export PACKAGE_ARCH=arm64 ;;
    *) echo "Expected x86_64 or aarch64" >&2; exit 2 ;;
esac
export VERSION=${2:-$(python3 -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')}
[[ $VERSION =~ ^[0-9][0-9A-Za-z.]*$ ]] || { echo "Invalid release version" >&2; exit 2; }
STAGE=$(mktemp -d)
root=$PWD
trap 'rm -rf "$STAGE"' EXIT
usr=$STAGE/usr
app=$usr/lib/joy2con
mkdir -p "$app/joy2con" "$usr/bin" dist/packages

# Private dependencies leave the distro's Python and GTK stack untouched.
# Use dbus-fast's pure Python build and a target-specific CPython stable ABI
# wheel for Crypto. Both architectures can be packaged on the same machine.
SKIP_CYTHON=1 python3 -m pip install -q --disable-pip-version-check --no-compile \
    --target "$app" --no-deps --no-binary dbus-fast \
    bleak==3.1.0 dbus-fast==5.2.0 typing-extensions==4.15.0
python3 -m pip install -q --disable-pip-version-check --no-compile \
    --target "$app" --no-deps --only-binary=:all: --platform "manylinux2014_$arch" \
    --implementation cp --python-version 311 --abi abi3 pycryptodome==4.8.1

install -m644 joy2con/*.py "$app/joy2con/"
cp -r joy2con/data joy2con/qml "$app/joy2con/"
install -m644 packaging/pyinstaller_entry.py "$app/cli.py"
install -m755 gnome/joycons.py "$app/"
cp -r gnome/assets "$app/"
cat > "$usr/bin/joy2con" <<'EOF'
#!/bin/sh
if [ "$#" -eq 0 ]; then
    exec /usr/bin/python3 /usr/lib/joy2con/joycons.py
fi
exec /usr/bin/python3 /usr/lib/joy2con/cli.py "$@"
EOF
chmod 755 "$usr/bin/joy2con"
install -Dm644 data/joy2con.service "$usr/lib/systemd/user/joy2con.service"
install -Dm644 data/70-joy2con.rules "$usr/lib/udev/rules.d/70-joy2con.rules"
install -Dm644 joy2con/data/joy2con.svg "$usr/share/icons/hicolor/scalable/apps/joy2con.svg"
install -Dm644 LICENSE "$usr/share/licenses/joy2con/LICENSE"
install -Dm644 README.md "$usr/share/doc/joy2con/README.md"
mkdir -p "$usr/share/applications"
sed 's|@DIR@|/usr/lib/joy2con|' gnome/local.joycons.App.desktop > "$usr/share/applications/local.joycons.App.desktop"

if [[ $(uname -m) == "$arch" ]]; then
    python3 -B -S "$app/cli.py" daemon --help >/dev/null
fi
for format in deb rpm archlinux; do
    (cd "$STAGE" && nfpm package --config "$root/packaging/nfpm.yaml" --packager "$format" --target "$root/dist/packages/")
done
