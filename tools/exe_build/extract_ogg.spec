# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['S:/temp/ollama agents/tools/exe_build/exporter.py'],
    pathex=['S:/temp/ollama agents/tools'],
    binaries=[('S:/temp/ollama agents/tools/fsb5lib/libogg.dll', '.'), ('S:/temp/ollama agents/tools/fsb5lib/libvorbis.dll', '.')],
    datas=[],
    hiddenimports=[],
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
    a.binaries,
    a.datas,
    [],
    name='extract_ogg',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
