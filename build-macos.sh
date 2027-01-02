#!/usr/bin/env bash
# Lokaler macOS-Build (Apple Silicon) fuer SPICA — Ersatz fuer den
# GitHub-Actions-Workflow macos-build.yml, falls dort kein arm64-Runner
# verfuegbar ist.
#
# Ausfuehrung im Repo-Root auf einem Apple-Silicon-Mac:
#   ./build-macos.sh              # Tag = v<Version aus spica/__init__.py>
#   ./build-macos.sh v0.8.0       # Tag explizit angeben
#   SKIP_UPLOAD=1 ./build-macos.sh   # nur bauen, nicht ans Release haengen
#
# Voraussetzungen:
#   - Python 3.12 mit pip (python.org oder Homebrew)
#   - gh CLI, authentifiziert (gh auth login) — fuer Katalog-Download + Upload
#   - Abhaengigkeiten: python3 -m pip install -r requirements.txt pyinstaller
#
# Erzeugt:
#   dist/SPICA.app, dist/SPICA-CLI
#   installer/SPICA-<Version>-macos-arm64.dmg
# und haengt das DMG an das GitHub-Release <Tag> (unless SKIP_UPLOAD=1).

set -euo pipefail

cd "$(dirname "$0")"

TAG="${1:-}"
SKIP_UPLOAD="${SKIP_UPLOAD:-0}"

# --- Voraussetzungen pruefen ------------------------------------------------

if [ "$(uname -m)" != "arm64" ]; then
  echo "FEHLER: Dieser Build benoetigt einen Apple-Silicon-Mac (arm64)." >&2
  exit 1
fi

for cmd in python3 gh sips iconutil hdiutil; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "FEHLER: '$cmd' nicht gefunden." >&2
    exit 1
  fi
done

if ! gh auth status >/dev/null 2>&1; then
  echo "FEHLER: gh ist nicht authentifiziert. Bitte 'gh auth login' ausfuehren." >&2
  exit 1
fi

# Version aus spica/__init__.py lesen (eine Quelle der Wahrheit)
VERSION=$(python3 -c "import re;print(re.search(r'__version__\s*=\s*\"([^\"]+)\"', open('spica/__init__.py').read()).group(1))")
if [ -z "$TAG" ]; then
  TAG="v${VERSION}"
fi
echo "Version: ${VERSION}, Release-Tag: ${TAG}"

# --- 1. Tycho-2-Katalog aus dem Release laden -------------------------------

echo "==> Lade Tycho-2-Katalog aus Release ${TAG} ..."
mkdir -p data
gh release download "${TAG}" \
  --pattern 'tycho2.csv.gz' --output data/ --clobber

# --- 2. macOS-Icon (.icns) aus den PNG-Assets erzeugen ----------------------

echo "==> Erzeuge assets/spica_icon.icns ..."
rm -rf /tmp/spica.iconset
mkdir -p /tmp/spica.iconset
sips -z 16 16 assets/spica_icon_32.png --out /tmp/spica.iconset/icon_16x16.png >/dev/null
cp assets/spica_icon_32.png   /tmp/spica.iconset/icon_16x16@2x.png
cp assets/spica_icon_32.png   /tmp/spica.iconset/icon_32x32.png
cp assets/spica_icon_64.png   /tmp/spica.iconset/icon_32x32@2x.png
cp assets/spica_icon_128.png  /tmp/spica.iconset/icon_128x128.png
cp assets/spica_icon_256.png  /tmp/spica.iconset/icon_128x128@2x.png
cp assets/spica_icon_256.png  /tmp/spica.iconset/icon_256x256.png
cp assets/spica_icon_512.png  /tmp/spica.iconset/icon_256x256@2x.png
cp assets/spica_icon_512.png  /tmp/spica.iconset/icon_512x512.png
cp assets/spica_icon_1024.png /tmp/spica.iconset/icon_512x512@2x.png
iconutil -c icns /tmp/spica.iconset -o assets/spica_icon.icns

# --- 3. PyInstaller-Build (GUI .app + CLI) ----------------------------------

echo "==> PyInstaller-Build ..."
python3 -m PyInstaller --noconfirm --clean SPICA-macOS.spec

# --- 4. DMG erzeugen ---------------------------------------------------------

echo "==> Erzeuge DMG ..."
DMG="installer/SPICA-${VERSION}-macos-arm64.dmg"
rm -rf installer/dmg-src
mkdir -p installer/dmg-src
cp -R dist/SPICA.app installer/dmg-src/
cp -R dist/SPICA-CLI installer/dmg-src/
hdiutil create -volname "SPICA ${VERSION}" \
  -srcfolder installer/dmg-src -ov -format UDZO \
  "${DMG}"
rm -rf installer/dmg-src
ls -la "${DMG}"

# --- 5. DMG an das Release haengen ------------------------------------------

if [ "${SKIP_UPLOAD}" = "1" ]; then
  echo "==> SKIP_UPLOAD=1 — DMG liegt unter ${DMG}, kein Upload."
else
  echo "==> Lade DMG zu Release ${TAG} hoch ..."
  gh release upload "${TAG}" "${DMG}" --clobber
  echo "Fertig: ${DMG} ist an Release ${TAG} angehaengt."
fi
