import struct, sys
HEADER_FMT = "<4sIIIIII8s16s8s"
d = open(sys.argv[1], "rb").read()
pos, offs = 0, []
while True:
    pos = d.find(b"FSB5", pos)
    if pos < 0:
        break
    v, num, hdrsz, namesz, datasz, mode = struct.unpack_from("<IIIIII", d, pos + 4)
    if v in (0, 1) and 0 < num < 100000:
        offs.append((pos, num))
    pos += 1
crcs = set()
for pos, num in offs:
    off = pos + 60
    for _ in range(num):
        raw = struct.unpack_from("<Q", d, off)[0]
        off += 8
        nxt = raw & 1
        while nxt:
            ch = struct.unpack_from("<I", d, off)[0]
            off += 4
            nxt = ch & 1
            csize = (ch >> 1) & 0xFFFFFF
            ctype = (ch >> 25) & 0x7F
            if ctype == 11 and csize >= 4:
                crcs.add(struct.unpack_from("<I", d, off)[0])
            off += csize
print("crc32s:", " ".join("%08X" % c for c in sorted(crcs)))
