#!/usr/bin/env bash
# Construye dist/tvhub_<versión>_all.deb. Necesita dpkg-deb (Debian/Raspberry Pi OS).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/tvhub/__init__.py")"
[ -n "$VERSION" ] || { echo "No encontré __version__" >&2; exit 1; }

BUILD="$(mktemp -d)"
trap 'rm -rf "$BUILD"' EXIT
PKG="$BUILD/tvhub"

install -d "$PKG/DEBIAN" "$PKG/usr/bin" "$PKG/usr/lib/systemd/user" \
  "$PKG/usr/lib/python3/dist-packages" "$PKG/usr/share/doc/tvhub"

# Código (sin cachés)
rsync -a --exclude '__pycache__' --exclude '*.pyc' "$ROOT/tvhub" "$PKG/usr/lib/python3/dist-packages/"

cat > "$PKG/usr/bin/tvhub" <<'EOF'
#!/bin/sh
exec /usr/bin/python3 -m tvhub.server "$@"
EOF
install -m 755 "$ROOT/packaging/tvhub-setup" "$PKG/usr/bin/tvhub-setup"
chmod 755 "$PKG/usr/bin/tvhub"
install -m 644 "$ROOT/packaging/tvhub.service" "$PKG/usr/lib/systemd/user/tvhub.service"
install -m 644 "$ROOT/README.md" "$PKG/usr/share/doc/tvhub/README.md"

INSTALLED_KB=$(du -sk "$PKG/usr" | cut -f1)
cat > "$PKG/DEBIAN/control" <<EOF
Package: tvhub
Version: $VERSION
Section: video
Priority: optional
Architecture: all
Depends: python3 (>= 3.11), python3-aiohttp, chromium, wireplumber, systemd
Recommends: labwc, wlrctl
Installed-Size: $INSTALLED_KB
Maintainer: victalejo <victalejo@users.noreply.github.com>
Homepage: https://github.com/victalejo/tvhub
Description: Smart TV casero para Raspberry Pi
 Muestra una pantalla de inicio (YouTube, Netflix) en la TV conectada por HDMI
 y la controla desde el celular: cruceta, trackpad, teclado y volumen.
EOF

install -m 755 "$ROOT/packaging/postinst" "$PKG/DEBIAN/postinst"

mkdir -p "$ROOT/dist"
OUT="$ROOT/dist/tvhub_${VERSION}_all.deb"
dpkg-deb --root-owner-group --build "$PKG" "$OUT" >/dev/null
echo "$OUT"
