# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller-Spec fuer SPICA 0.5.3 (Onedir-Build).

Erzeugt dist/SPICA/ mit:
  SPICA.exe      - GUI (windowed)
  SPICA-CLI.exe  - Kommandozeile (console)

Build:  py -m PyInstaller --noconfirm --clean SPICA.spec
"""

from PyInstaller.utils.hooks import collect_data_files
import os

datas = [('assets', 'assets')]
datas += collect_data_files('customtkinter')
datas += collect_data_files('astroquery')
datas += collect_data_files('pyvo')

# Tycho-2-Katalog (komprimiert, ~42 MB) ins Bundle aufnehmen.
# Der Loader sucht in _internal/data/ und neben der EXE.
_tycho_gz = 'data/tycho2.csv.gz'
if os.path.exists(_tycho_gz):
    datas.append((_tycho_gz, 'data'))
else:
    print('WARNUNG: data/tycho2.csv.gz nicht gefunden - Tycho-2 nicht im Bundle!')


a = Analysis(
    ['spica_gui.py', 'run_spica.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # matplotlib wird fuer Lichtkurven, Farb-Diagramme und SDSS-Spektren benutzt
    # und MUSS im Bundle bleiben. scipy MUSS ebenfalls bleiben: astropy
    # match_to_catalog_sky nutzt bei realistischen Kataloggroessen den
    # scipy-KDTree-Pfad (match_coordinates_3d).
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)


def _script_eintrag(dateiname):
    """Findet den TOC-Eintrag eines Programm-Skripts in a.scripts.

    a.scripts enthaelt zuerst die Runtime-Hooks, danach die Programm-Skripte;
    jeder Eintrag ist ein Tupel (name, quellpfad, typecode).
    """
    for eintrag in a.scripts:
        if eintrag[1].endswith(dateiname):
            return eintrag
    raise KeyError(f"Skript nicht in Analysis gefunden: {dateiname}")


gui_eintrag = _script_eintrag('spica_gui.py')
cli_eintrag = _script_eintrag('run_spica.py')
# Runtime-Hooks sind alle Eintraege ausser den beiden Programm-Skripten
rthooks = [e for e in a.scripts if e not in (gui_eintrag, cli_eintrag)]

exe_gui = EXE(
    pyz,
    rthooks + [gui_eintrag],
    [],
    exclude_binaries=True,
    name='SPICA',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['assets/spica_icon.ico'],
    version='version_info.txt',
)

exe_cli = EXE(
    pyz,
    rthooks + [cli_eintrag],
    [],
    exclude_binaries=True,
    name='SPICA-CLI',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['assets/spica_icon.ico'],
    version='version_info.txt',
)

coll = COLLECT(
    exe_gui,
    exe_cli,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='SPICA-Test',
)
