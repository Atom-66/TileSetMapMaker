# -*- mode: python ; coding: utf-8 -*-
import os

_native_binaries = []
for _fname in ('tmm_native.so', 'tmm_native.pyd'):
    _candidate = os.path.join('tileset_map_maker', _fname)
    if os.path.isfile(_candidate):
        _native_binaries.append((_candidate, 'tileset_map_maker'))

a = Analysis(
    ['run_app.py'],
    pathex=[],
    binaries=_native_binaries,
    datas=[
        ('icons', 'icons'),
        ('LICENSE', '.'),
        ('THIRD_PARTY_NOTICES.md', '.'),
        ('AUTHORS.md', '.'),
    ],
    hiddenimports=['tileset_map_maker.tmm_native'] if _native_binaries else [],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='TileSetMapMaker',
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
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='TileSetMapMaker',
)
