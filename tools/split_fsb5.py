"""
Split multi-sample FSB5 banks (embedded in FEV .bytes files) into
individual single-sample FSB5 files, then convert each sample:
  - .wav  via vgmstream-cli (full stream, looping info ignored)
  - .ogg  via python-fsb5 (tools/fsb5lib) vorbis-header rebuild

Splitter core is pure Python stdlib. FSB5 layout reference: FMOD sample bank
header { id, version, numSamples, sampleHeaderSize, nameTableSize, dataSize,
mode, zero[8], hash[16], dummy[8] }, followed by numSamples variable-length
sample headers, a name table, then shared sample data. Each sample header is
a uint64 bitfield (has-chunks:1, freq:4, channels:1, dataOffset:28 [x16],
numSamples:30) plus an optional chain of metadata chunks (uint32 header:
more:1, size:24, type:7) — e.g. VORBISDATA with a codebook crc32 + seek table.

Usage: python -I split_fsb5.py <input_dir_or_file> <output_dir> [--no-wav] [--no-ogg]
Output:
  <output_dir>/fsb5_split/<bank>/<name>.fsb5
  <output_dir>/wav/<bank>/<name>.wav        (vgmstream full-stream decode)
  <output_dir>/ogg/<bank>/<name>.ogg        (rebuilt standard vorbis ogg)
"""
import os
import struct
import subprocess
import sys
import tempfile

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
VGMSTREAM = os.path.join(TOOLS_DIR, "vgm stream", "vgmstream-cli.exe")
LIB_DIR = os.path.join(TOOLS_DIR, "fsb5lib")

HEADER_FMT = "<4sIIIIII8s16s8s"
HEADER_SIZE = struct.calcsize(HEADER_FMT)  # 60

MODES = {0: "NONE", 1: "PCM8", 2: "PCM16", 3: "PCM24", 4: "PCM32", 5: "PCMFLOAT",
         6: "GCADPCM", 7: "IMAADPCM", 8: "VAG", 9: "HEVAG", 10: "XMA",
         11: "MPEG", 12: "CELT", 13: "AT9", 14: "XWMA", 15: "VORBIS"}


def load_ogg_lib():
    """Load python-fsb5 (chdir first so it finds libogg/libvorbis dlls in fsb5lib)."""
    if not os.path.isdir(LIB_DIR):
        raise OSError("fsb5lib not found at %s" % LIB_DIR)
    os.chdir(LIB_DIR)
    sys.path.insert(0, TOOLS_DIR)  # parent dir, so `import fsb5lib` resolves
    import fsb5lib
    return fsb5lib


def unpack_header(data, off):
    (ident, version, num, hdrsz, namesz, datasz,
     mode, zero, hash_, dummy) = struct.unpack_from(HEADER_FMT, data, off)
    if ident != b"FSB5" or version not in (0, 1) or not 0 < num < 100000:
        return None
    base = HEADER_SIZE + (28 if version == 0 else 0)
    total = base + hdrsz + namesz + datasz
    if off + total > len(data):
        return None
    return dict(version=version, num=num, hdrsz=hdrsz, namesz=namesz,
                datasz=datasz, mode=mode, zero=zero, hash=hash_, dummy=dummy,
                base=base, total=total)


def parse_bank(data, off, hdr):
    """Return (spans, data_offsets, names) for each sample."""
    base, num, hdrsz, namesz = hdr["base"], hdr["num"], hdr["hdrsz"], hdr["namesz"]
    spans, data_offsets = [], []
    off = off + base
    for _ in range(num):
        start = off
        raw = struct.unpack_from("<Q", data, off)[0]
        off += 8
        data_offsets.append(((raw >> 6) & 0x3FFFFFF) * 16)
        next_chunk = raw & 1
        while next_chunk:
            ch = struct.unpack_from("<I", data, off)[0]
            off += 4
            next_chunk = ch & 1
            csize = (ch >> 1) & 0xFFFFFF
            off += csize
        spans.append((start, off - start))

    nt_off = off  # == bank_start + base + hdrsz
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
        if nt_off + namesz != off + namesz:  # noqa (self-check below)
            pass
    else:
        names = [""] * num
    return spans, data_offsets, names


def split_bank(data, bank_off, hdr):
    """Yield single-sample FSB5 byte strings."""
    spans, data_offsets, names = parse_bank(data, bank_off, hdr)
    num, hdrsz, namesz, datasz, base = hdr["num"], hdr["hdrsz"], hdr["namesz"], hdr["datasz"], hdr["base"]
    data_start = bank_off + base + hdrsz + namesz
    out = []
    for i in range(num):
        d0 = data_offsets[i]
        d1 = data_offsets[i + 1] if i + 1 < num else datasz
        raw = bytearray(data[spans[i][0]: spans[i][0] + spans[i][1]])
        rawq = struct.unpack_from("<Q", raw, 0)[0]
        # zero out dataOffset bits: a single-sample bank's data starts at 0
        struct.pack_into("<Q", raw, 0, rawq & ~((0x3FFFFFF) << 6))
        name_bytes = names[i].encode("utf-8")
        name_tbl = struct.pack("<I", 4) + name_bytes + b"\x00"
        header = struct.pack(HEADER_FMT, b"FSB5", hdr["version"], 1,
                             len(raw), len(name_tbl), d1 - d0,
                             hdr["mode"], hdr["zero"], hdr["hash"], hdr["dummy"])
        if hdr["version"] == 0:
            header += data[bank_off + HEADER_SIZE: bank_off + base]
        out.append(bytes(header) + bytes(raw) + name_tbl
                   + data[data_start + d0: data_start + d1])
    return out


def unique_name(used, name, idx):
    cand = "%04d_%s" % (idx, name) if name else "%04d" % idx
    k = cand
    n = 0
    while k in used:
        n += 1
        k = "%s#%d" % (cand, n)
    used.add(k)
    return k


def convert_wav(vgmstream, blob, wav_path):
    """Full-stream wav via vgmstream (-i: ignore loop points, play everything once).
    vgmstream only opens files with a known extension, so the blob is staged as .fsb."""
    with tempfile.TemporaryDirectory(prefix="vgmstream_") as tmp:
        tmp_in = os.path.join(tmp, "bank.fsb")
        with open(tmp_in, "wb") as f:
            f.write(blob)
        r = subprocess.run([vgmstream, "-i", "-o", wav_path, tmp_in],
                           cwd=os.path.dirname(vgmstream), capture_output=True, text=True)
    if r.returncode != 0 or not os.path.isfile(wav_path):
        print("    wav FAILED (%s): %s" % (os.path.basename(wav_path),
                                           (r.stderr or r.stdout).strip()[:300]))
        return False
    return True


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    do_wav = "--no-wav" not in sys.argv[1:]
    do_ogg = "--no-ogg" not in sys.argv[1:]
    if len(args) < 2:
        sys.exit(__doc__)
    in_path, out_dir = args[0], args[1]

    fs5lib = None
    if do_ogg:
        try:
            fs5lib = load_ogg_lib()
        except Exception as e:
            print("ogg: fsb5lib unavailable (%s) - skipping ogg output" % e)
            do_ogg = False

    files = []
    if os.path.isdir(in_path):
        for fn in sorted(os.listdir(in_path)):
            if fn.lower().endswith(".bytes"):
                files.append((fn, os.path.join(in_path, fn)))
    else:
        files.append((os.path.basename(in_path), in_path))

    split_dir = os.path.join(out_dir, "fsb5_split")
    wav_dir = os.path.join(out_dir, "wav")
    ogg_dir = os.path.join(out_dir, "ogg")
    os.makedirs(split_dir, exist_ok=True)

    total_samples = wav_ok = ogg_ok = 0
    for fn, path in files:
        data = open(path, "rb").read()
        bank_offs, pos = [], 0
        while True:
            pos = data.find(b"FSB5", pos)
            if pos < 0:
                break
            hdr = unpack_header(data, pos)
            if hdr:
                bank_offs.append((pos, hdr))
                pos += hdr["total"]
            else:
                pos += 1
        print("%s: %d FSB5 bank(s)" % (fn, len(bank_offs)))
        for bi, (boff, hdr) in enumerate(bank_offs):
            if hdr["num"] == 0:
                continue
            bank_name = fn if len(bank_offs) == 1 else "%s_%02d" % (fn, bi)
            stem = os.path.splitext(bank_name)[0]
            bank_dir = os.path.join(split_dir, stem)
            ogg_bank_dir = os.path.join(ogg_dir, stem)
            os.makedirs(bank_dir, exist_ok=True)
            if do_wav:
                os.makedirs(wav_dir, exist_ok=True)
            if do_ogg:
                os.makedirs(ogg_bank_dir, exist_ok=True)
            built = split_bank(data, boff, hdr)
            names = split_bank_names(data, boff, hdr)

            # validate every built bank by re-parsing it
            for i, blob in enumerate(built):
                vh = unpack_header(blob, 0)
                assert vh and vh["num"] == 1, "rebuilt bank invalid: %s" % blob[:4]
                spans, doffs, names2 = parse_bank(blob, 0, vh)
                assert doffs[0] == 0
                assert vh["datasz"] == len(blob) - (vh["base"] + vh["hdrsz"] + vh["namesz"])

            used = set()
            for i, blob in enumerate(built):
                outname = unique_name(used, names[i], i)
                fsb5_path = os.path.join(bank_dir, outname + ".fsb5")
                with open(fsb5_path, "wb") as f:
                    f.write(blob)
                total_samples += 1
                if do_wav:
                    wav_path = os.path.join(wav_dir, stem, outname + ".wav")
                    os.makedirs(os.path.dirname(wav_path), exist_ok=True)
                    wav_ok += convert_wav(VGMSTREAM, blob, wav_path)

            if do_ogg and hdr["mode"] == 15:  # VORBIS only
                for i, blob in enumerate(built):
                    outname = names[i] if names[i] else "%04d" % i
                    # rebuild ogg from the split bank (data slice is identical to source)
                    try:
                        sb = fs5lib.FSB5(blob)
                        oggdata = sb.rebuild_sample(sb.samples[0])
                    except Exception as e:
                        print("    ogg FAILED (%s): %s" % (outname, e))
                        continue
                    with open(os.path.join(ogg_bank_dir, "%04d_%s.ogg" % (i, outname)), "wb") as f:
                        f.write(oggdata)
                    ogg_ok += 1
            elif do_ogg:
                print("  skipping ogg: format=%s not vorbis" % MODES.get(hdr["mode"], "?"))

            mode_name = MODES.get(hdr["mode"], "?")
            print("  bank @ %6d: version=%d samples=%d headers=%d names=%d data=%d format=%s"
                  % (boff, hdr["version"], hdr["num"], hdr["hdrsz"], hdr["namesz"],
                     hdr["datasz"], mode_name))
    print("\nDone. fsb5=%d wav=%d ogg=%d in %s" % (total_samples, wav_ok, ogg_ok, out_dir))


def split_bank_names(data, bank_off, hdr):
    return parse_bank(data, bank_off, hdr)[2]


if __name__ == "__main__":
    main()
