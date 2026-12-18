# Bytes to Music Extractor

A set of Windows tools for extracting music and sound tracks from compressed `.bytes` sound bank files, converting them to playable **OGG** or **WAV** audio (or leaving them as raw **FSB**).

## What it does

`.bytes` files — as used in this context — are compressed FMOD sample banks (`.fsb`, **FSB5** format), commonly found packaged inside Unity games. The extractors parse the FSB5 container, split out the embedded sounds, and convert them to a standard audio format.

## Usage

1. Place your `.bytes` files into the `to extract` folder. Only the files themselves must be placed there — subfolder organization is not picked up.
2. Run one of the extractors from the repo root, depending on the output format you want:

   | Executable          | Output           |
   | ------------------- | ---------------- |
   | `extract_fsb5.exe`  | Raw FSB (`.fsb`) |
   | `extract_ogg.exe`   | OGG (`.ogg`)     |
   | `extract_wav.exe`   | WAV (`.wav`)     |
3. Extracted files land in the matching subfolder under `extracted/` (`fsb5/`, `ogg/`, or `wav/`).

## Repository layout

```
├── extract_fsb5.exe / extract_ogg.exe / extract_wav.exe   # ready-to-run extractors
├── to extract/          # drop your .bytes files here
├── extracted/           # output goes here (fsb5/, ogg/, wav/)
└── tools/
    ├── exe_build/       # PyInstaller sources (.spec, exporter.py) used to build the exes
    ├── fsb5lib/         # FSB5 parsing library
    ├── vgm stream/      # vgmstream-cli.exe and its DLLs (wav conversion)
    ├── check_crcs.py
    └── split_fsb5.py
```

## Dependencies / credits

- WAV conversion is handled by [vgmstream](https://vgmstream.org) (`vgmstream-cli.exe`, included under `tools/vgm stream/`) — all credit to the vgmstream team.
- FSB5 parsing uses a bundled `fsb5lib` library.

## Disclaimer

This software was vibe coded with AI and is provided "as is", with no warranty, license, or support. User beware.
