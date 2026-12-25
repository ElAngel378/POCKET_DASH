"""Read a one-chip Furnace TIA song (format 228-239), as make_dryout.py and Furnace 0.6.8 write it."""
import struct
import zlib
from pathlib import Path

from furfile_gb import cstr, read_ins, read_pattern


class TiaSong:
    def __init__(self, path):
        d = Path(path).read_bytes()
        d = d if d[:16] == b"-Furnace module-" else zlib.decompress(d)
        self.ver = struct.unpack_from("<H", d, 16)[0]
        p = struct.unpack_from("<I", d, 20)[0] + 8
        end = p + struct.unpack_from("<I", d, p - 4)[0]
        self.speeds = d[p:p + 4]
        self.hz, self.plen, self.olen = struct.unpack_from("<fHH", d, p + 4)
        ni, nw, ns, np = struct.unpack_from("<HHHI", d, p + 14)
        assert d[p + 24] == 0x84 and not d[p + 25], "not a single TIA song"
        self.chipvol = d[p + 24 + 32:p + 24 + 96]
        q = p + 24 + 96 + 128
        self.name, q = cstr(d, q)
        self.author, q = cstr(d, q)
        self.tuning = struct.unpack_from("<f", d, q)[0]
        self.flags = d[q + 4:q + 24]
        q += 24
        ptr = struct.unpack_from(f"<{ni + nw + ns + np}I", d, q)
        q += 4 * len(ptr)
        self.orders = [list(d[q + c * self.olen:q + (c + 1) * self.olen]) for c in range(2)]
        q += 2 * self.olen
        self.after = d[q:end - 12]                       # names, volume, tempo, flags (no pointers)
        self.ins = [read_ins(d, x) for x in ptr[:ni]]
        self.pats = {}
        for x in ptr[ni + nw + ns:]:
            ch, idx, rows = read_pattern(d, x, self.plen)
            self.pats[ch, idx] = rows
        self.chipflags = d[struct.unpack_from("<I", d, p + 24 + 96)[0] + 8:][:80].split(b"\0")[0] \
            if struct.unpack_from("<I", d, p + 24 + 96)[0] else b""
