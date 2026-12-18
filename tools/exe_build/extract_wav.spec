# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['S:/temp/ollama agents/tools/exe_build/exporter.py'],
    pathex=[],
    binaries=[('S:/temp/ollama agents/tools/vgm stream/vgmstream-cli.exe', 'vgmstream'), ('S:/temp/ollama agents/tools/vgm stream/avcodec-vgmstream-59.dll', 'vgmstream'), ('S:/temp/ollama agents/tools/vgm stream/avformat-vgmstream-59.dll', 'vgmstream'), ('S:/temp/ollama agents/tools/vgm stream/avutil-vgmstream-57.dll', 'vgmstream'), ('S:/temp/ollama agents/tools/vgm stream/in_vgmstream.dll', 'vgmstream'), ('S:/temp/ollama agents/tools/vgm stream/libatrac9.dll', 'vgmstream'), ('S:/temp/ollama agents/tools/vgm stream/libcelt-0061.dll', 'vgmstream'), ('S:/temp/ollama agents/tools/vgm stream/libcelt-0110.dll', 'vgmstream'), ('S:/temp/ollama agents/tools/vgm stream/libg719_decode.dll', 'vgmstream'), ('S:/temp/ollama agents/tools/vgm stream/libmpg123-0.dll', 'vgmstream'), ('S:/temp/ollama agents/tools/vgm stream/libspeex-1.dll', 'vgmstream'), ('S:/temp/ollama agents/tools/vgm stream/libvorbis.dll', 'vgmstream'), ('S:/temp/ollama agents/tools/vgm stream/swresample-vgmstream-4.dll', 'vgmstream'), ('S:/temp/ollama agents/tools/vgm stream/xmp-vgmstream.dll', 'vgmstream')],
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
    name='extract_wav',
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
