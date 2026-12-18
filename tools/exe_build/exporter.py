"""
One-click FSB5/FMOD bank exporter for the FEV .bytes files ("to extract" folder).

Built as frozen exes (PyInstaller): the exe name determines the mode.
  - extract_fsb5.exe -> splits into individual single-sample banks, saved as .fsb
  - extract_ogg.exe  -> decodes to .ogg  (vorbis header rebuild via bundled fsb5lib)
  - extract_wav.exe  -> decodes to .wav  (via bundled vgmstream-cli)

Finds "<base>/to extract" next to the exe (or its parent folder), else opens a
folder picker. Writes to "<base>/extracted/<mode>/<bank>/". No Python required.
"""
import os
import struct
import subprocess
import sys
import tempfile

HEADER_FMT = "<4sIIIIII8s16s8s"
HEADER_SIZE = struct.calcsize(HEADER_FMT)  # 60


# ---------------------------------------------------------------- helpers ----
def bundle_dir():
    """Dir where runtime assets (dlls, vgmstream) live after freezing."""
    if getattr(sys, "frozen", False):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))


def project_base():
    """The folder that should contain 'to extract' (next to the exe, or one up)."""
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(sys.executable)
    else:
        exe_dir = os.path.dirname(os.path.abspath(__file__))
    for cand in (exe_dir, os.path.dirname(exe_dir)):
        if os.path.isdir(os.path.join(cand, "to extract")):
            return cand
    return exe_dir


def pick_input_dir():
    for cand in (os.path.join(project_base(), "to extract"), project_base()):
        if os.path.isdir(cand) and any(f.lower().endswith(".bytes")
                                       for f in os.listdir(cand)):
            return cand
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        d = filedialog.askdirectory(title="Select the folder containing the .bytes bank files")
        root.destroy()
        if d:
            return d
    except Exception:
        pass
    sys.exit("Could not find 'to extract' - run this exe next to that folder, "
             "or drop .bytes files next to it.")


def locate_vgmstream():
    cands = [
        os.path.join(bundle_dir(), "vgmstream", "vgmstream-cli.exe"),
        os.path.join(project_base(), "tools", "vgm stream", "vgmstream-cli.exe"),
    ]
    for c in cands:
        if os.path.isfile(c):
            return c
    sys.exit("vgmstream-cli.exe not found - this exe bundles it and must not be "
             "modified; rebuild the exe.")


def load_ogg_lib():
    """Import the bundled python-fsb5 package; chdir so libogg/libvorbis resolve."""
    if getattr(sys, "frozen", False):
        os.chdir(bundle_dir())  # bundled dlls sit at the bundle root
    else:
        lib = os.path.join(bundle_dir(), "..", "fsb5lib")
        lib = os.path.abspath(lib)
        os.chdir(lib)           # dlls copied there in dev layout
        sys.path.insert(0, os.path.dirname(lib))
    import fsb5lib
    return fsb5lib


# ------------------------------------------------------- FSB5 bank parsing ---
def unpack_header(data, off):
    (ident, version, num, hdrsz, namesz, datasz,
     mode, zero, hash_, dummy) = struct.unpack_from(HEADER_FMT, data, off)
    if ident != b"FSB5" or version not in (0, 1) or not 0 < num < 100000:
        return None
    base = HEADER_SIZE + (28 if version == 0 else 0)
    total = base + hdrsz + namesz + datasz
    if off + total > len(data):
        return None
    return dict(version=version, num=num, mode=mode, total=total,
                hdrsz=hdrsz, namesz=namesz, datasz=datasz, base=base,
                zero=zero, hash=hash_, dummy=dummy)


def find_banks(data):
    offs, pos, step = [], 0, 0
    while step < 64:  # banks may be concatenated; a few magic hits can be noise
        pos = data.find(b"FSB5", pos)
        if pos < 0:
            break
        hdr = unpack_header(data, pos)
        if hdr:
            offs.append((pos, hdr))
            pos += hdr["total"]
            step += 1
        else:
            pos += 1
    return offs


def split_bank_blobs(data, bank_off, hdr):
    """Return [(sample_header_bytes_zeroed, name, sample_data), ...] for one bank."""
    base, num, hdrsz, namesz, datasz = hdr["base"], hdr["num"], hdr["hdrsz"], hdr["namesz"], hdr["datasz"]
    spans, data_offsets, off = [], [], bank_off + base
    for _ in range(num):
        start = off
        raw = struct.unpack_from("<Q", data, off)[0]
        off += 8
        data_offsets.append(((raw >> 6) & 0x3FFFFFF) * 16)
        nxt = raw & 1
        while nxt:
            ch = struct.unpack_from("<I", data, off)[0]
            off += 4
            nxt = ch & 1
            off += (ch >> 1) & 0xFFFFFF
        spans.append((start, off - start))

    nt_off = off
    if namesz:
        name_offs = struct.unpack_from("<%dI" % num, data, nt_off)
        names = []
        for j, no in enumerate(name_offs):
            s = nt_off + no
            lim = nt_off + (name_offs[j + 1] if j + 1 < num else namesz)
            e = s
            while e < lim and data[e] != 0:
                e += 1
            names.append(data[s:e].decode("utf-8", "replace").strip("\x00"))
    else:
        names = [""] * num

    data_start = bank_off + base + hdrsz + namesz
    out = []
    for i in range(num):
        d0 = data_offsets[i]
        d1 = data_offsets[i + 1] if i + 1 < num else datasz
        raw = bytearray(data[spans[i][0]: spans[i][0] + spans[i][1]])
        rawq = struct.unpack_from("<Q", raw, 0)[0]
        struct.pack_into("<Q", raw, 0, rawq & ~((0x3FFFFFF) << 6))  # dataOffset=0
        # single-sample bank: header + sample header + name table + data
        name_bytes = names[i].encode("utf-8")
        name_tbl = struct.pack("<I", 4) + name_bytes + b"\x00"
        blob = dict(hdrsz=len(raw), namesz=len(name_tbl), datasz=d1 - d0,
                    raw=bytes(raw), data=data[data_start + d0: data_start + d1])
        out.append((blob, names[i]))
    return out


def build_one_fsb5(hdr, blob, name, name_tbl):
    header = struct.pack(HEADER_FMT, b"FSB5", hdr["version"], 1, blob["hdrsz"],
                         blob["namesz"], blob["datasz"], hdr["mode"],
                         hdr["zero"], hdr["hash"], hdr["dummy"])
    return header + blob["raw"] + name_tbl + blob["data"]


# ------------------------------------------------------------- conversions ---
def convert_wav(vgmstream, blob, wav_path):
    """vgmstream needs a known extension: stage the single-sample bank as .fsb.
    -i: ignore loop points, decode the whole stream exactly once."""
    with tempfile.TemporaryDirectory(prefix="vgmstream_") as tmp:
        tmp_in = os.path.join(tmp, "bank.fsb")
        with open(tmp_in, "wb") as f:
            f.write(blob)
        r = subprocess.run([vgmstream, "-i", "-o", wav_path, tmp_in],
                           cwd=os.path.dirname(vgmstream), capture_output=True, text=True)
    if r.returncode != 0 or not os.path.isfile(wav_path):
        print("    wav FAILED: %s" % ((r.stderr or r.stdout).strip()[:300]))
        return False
    return True


def safe_name(used, name, idx):
    cand = "%04d_%s" % (idx, name) if name else "%04d" % idx
    cand = "".join(c for c in cand if c not in '\\/:*?"<>|')
    k, n = cand, 0
    while k in used:
        n += 1
        k = "%s#%d" % (cand, n)
    used.add(k)
    return k


# ------------------------------------------------------------------- main ----
def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    name = os.path.basename(sys.argv[0]).lower()
    if "fsb5" in name:
        mode = "fsb5"
    elif "ogg" in name:
        mode = "ogg"
    else:
        mode = "wav"

    in_dir = args[0] if len(args) >= 1 else pick_input_dir()
    base = args[1] if len(args) >= 2 else project_base()
    out_dir = os.path.join(base, "extracted", mode)
    os.makedirs(out_dir, exist_ok=True)

    fsb, vgmstream, ext = None, None, ".wav"
    if mode == "ogg":
        fsb = load_ogg_lib()
        ext = ".ogg"
        print("Extracting .ogg (vorbis rebuild)")
    elif mode == "wav":
        vgmstream = locate_vgmstream()
        print("Extracting .wav (vgmstream)")
    else:
        ext = ".fsb5"
        print("Extracting .fsb5 (split banks, one sample per file)")

    files = sorted(f for f in os.listdir(in_dir) if f.lower().endswith(".bytes"))
    if not files:
        sys.exit("No .bytes files found in %s" % in_dir)
    total, ok = 0, 0
    for fn in files:
        data = open(os.path.join(in_dir, fn), "rb").read()
        banks = find_banks(data)
        print("\n%s: %d FSB5 bank(s)" % (fn, len(banks)))
        for bi, (boff, hdr) in enumerate(banks):
            if hdr["num"] == 0:
                continue
            stem = fn if len(banks) == 1 else "%s_%02d" % (fn, bi)
            stem = os.path.splitext(stem)[0]
            out_bank = os.path.join(out_dir, stem)
            os.makedirs(out_bank, exist_ok=True)
            used = set()
            if mode == "ogg":
                # the original bank slice holds every sample; rebuild each to ogg
                bank_blob = data[boff: boff + hdr["total"]]
                parsed = fsb.FSB5(bank_blob)
                for i, sample in enumerate(parsed.samples):
                    outname = safe_name(used, sample.name, i)
                    try:
                        raw_ogg = parsed.rebuild_sample(sample)
                    except Exception as e:
                        print("    ogg FAILED (%s): %s" % (outname, e))
                        total += 1
                        continue
                    with open(os.path.join(out_bank, outname + ".ogg"), "wb") as f:
                        f.write(raw_ogg)
                    ok += 1
                    total += 1
                    print("    %s.ogg" % outname)
            elif mode == "fsb5":
                for i, (blob, name) in enumerate(split_bank_blobs(data, boff, hdr)):
                    outname = safe_name(used, name, i)
                    name_tbl = struct.pack("<I", 4) + name.encode("utf-8") + b"\x00"
                    with open(os.path.join(out_bank, outname + ".fsb"), "wb") as f:
                        f.write(build_one_fsb5(hdr, blob, name, name_tbl))
                    ok += 1
                    total += 1
                    print("    %s.fsb" % outname)
            else:
                for i, (blob, name) in enumerate(split_bank_blobs(data, boff, hdr)):
                    outname = safe_name(used, name, i)
                    name_tbl = struct.pack("<I", 4) + name.encode("utf-8") + b"\x00"
                    fsb5_blob = build_one_fsb5(hdr, blob, name, name_tbl)
                    wav_path = os.path.join(out_bank, outname + ".wav")
                    total += 1
                    if convert_wav(vgmstream, fsb5_blob, wav_path):
                        ok += 1
                        print("    %s.wav" % outname)
            print("  -> %s" % out_bank)
    print("\nDone: %d/%d sample(s) written to %s" % (ok, total, out_dir))
    try:
        input("Press Enter to close...")
    except EOFError:
        pass


if __name__ == "__main__":
    main()
