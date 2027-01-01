# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller-Spec fuer SPICA unter macOS (Apple Silicon, Onedir).

Erzeugt:
  dist/SPICA.app     - GUI als macOS-App-Bundle (windowed)
  dist/SPICA-CLI/    - Kommandozeile (console, Onedir-Ordner)

Build auf macOS (arm64):
  python3 -m PyInstaller --noconfirm --clean SPICA-macOS.spec

Voraussetzungen:
  - assets/spica_icon.icns (wird im CI-Workflow aus den PNG-Assets per
    iconutil erzeugt; fehlt die Datei, wird ohne Icon gebaut)
  - data/tycho2.csv.gz (wird im CI-Workflow aus dem Release-Asset geladen;
    fehlt die Datei, wird ohne Tycho-2 gebaut)
"""

from PyInstaller.utils.hooks import collect_data_files
import os
import re

# Version aus spica/__init__.py lesen (eine Quelle der Wahrheit)
_src = open('spica/__init__.py', encoding='utf-8').read()
VERSION = re.search(r'__version__\s*=\s*"([^"]+)"', _src).group(1)


def _datas():
    datas = [('assets', 'assets')]
    datas += collect_data_files('customtkinter')
    datas += collect_data_files('astroquery')
    datas += collect_data_files('pyvo')
    # Tycho-2-Katalog (komprimiert, ~42 MB) ins Bundle aufnehmen.
    _tycho_gz = 'data/tycho2.csv.gz'
    if os.path.exists(_tycho_gz):
        datas.append((_tycho_gz, 'data'))
    else:
        print('WARNUNG: data/tycho2.csv.gz nicht gefunden - Tycho-2 nicht im Bundle!')
    return datas


# Das Icon liegt auf macOS als .icns vor (im Workflow aus den PNGs erzeugt).
_icon = 'assets/spica_icon.icns' if os.path.exists('assets/spica_icon.icns') else None


def _analysis(skript):
    # matplotlib wird fuer Lichtkurven, Farb-Diagramme und SDSS-Spektren benutzt
    # und MUSS im Bundle bleiben. scipy MUSS ebenfalls bleiben: astropy
    # match_to_catalog_sky nutzt bei realistischen Kataloggroessen den
    # scipy-KDTree-Pfad (match_coordinates_3d).
    return Analysis(
        [skript],
        pathex=[],
        binaries=[],
        datas=_datas(),
        hiddenimports=[],
        hookspath=[],
        hooksconfig={},
        runtime_hooks=[],
        excludes=[],
        noarchive=False,
        optimize=0,
    )


# --- GUI als .app-Bundle -------------------------------------------------
a_gui = _analysis('spica_gui.py')
pyz_gui = PYZ(a_gui.pure)

exe_gui = EXE(
    pyz_gui,
    a_gui.scripts,
    [],
    exclude_binaries=True,
    name='SPICA',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=_icon,
)

coll_gui = COLLECT(
    exe_gui,
    a_gui.binaries,
    a_gui.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='SPICA',
)

app = BUNDLE(
    coll_gui,
    name='SPICA.app',
    icon=_icon,
    bundle_identifier='de.chfdev.spica',
    info_plist={
        'CFBundleName': 'SPICA',
        'CFBundleDisplayName': 'SPICA',
        'CFBundleShortVersionString': VERSION,
        'CFBundleVersion': VERSION,
        'NSHighResolutionCapable': 'True',
        'NSHumanReadableCopyright':
            'Copyright (C) 2026 CHFDev - Christian Franke. GNU GPL v3',
    },
)

# --- Kommandozeile (Onedir-Ordner) ---------------------------------------
a_cli = _analysis('run_spica.py')
pyz_cli = PYZ(a_cli.pure)

exe_cli = EXE(
    pyz_cli,
    a_cli.scripts,
    [],
    exclude_binaries=True,
    name='SPICA-CLI',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=_icon,
)

coll_cli = COLLECT(
    exe_cli,
    a_cli.binaries,
    a_cli.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='SPICA-CLI',
)
