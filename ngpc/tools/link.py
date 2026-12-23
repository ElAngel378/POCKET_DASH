"""The cartridge: puts the units' data, functions and the ready blobs in their places. ROM 0x200000 ... (2 MB), RAM from 0x4000"""
import re

from translate import Err, Fn, encode

ROM, RAM, STACK = 0x200000, 0x4000, 0x6C00
JR = {"": 0x68, "z": 0x66, "nz": 0x6E, "c": 0x67, "nc": 0x6F, "lt": 0x61, "ge": 0x69, "le": 0x62, "gt": 0x6A, "ult": 0x67, "ule": 0x63, "ugt": 0x6B, "mi": 0x65, "pl": 0x6D}


class Link:
    def __init__(self, header=0x40):
        self.sym, self.rom, self.ram = {}, bytearray(b"\xff" * header), RAM
        self.fix, self.code = [], []

    def name(self, u, n):
        return n if n in u.glob or u is None else u.name + ":" + n

    def find(self, u, n):
        k = u.name + ":" + n
        if k in self.sym:
            return self.sym[k]
        if n in self.sym:
            return self.sym[n]
        raise Err("%s: no %s" % (u.name, n))

    def place(self, n, d, align=2):
        """n bytes that do not cross 64 KB"""
        while len(self.rom) % align:
            self.rom.append(0xFF)
        if len(d) <= 65536 and (len(self.rom) & 0xFFFF) + len(d) > 65536:
            self.rom += b"\xff" * (-len(self.rom) & 0xFFFF)
        self.sym[n] = ROM + len(self.rom)
        self.rom += d

    def bss(self, n, size, align=2):
        self.ram += -self.ram % max(align, 2 if size > 1 else 1)
        self.sym[n] = self.ram
        self.ram += size

    def units(self, us):
        self.us = us
        self.init = []
        for u in us:
            for n, sec, d, rel in u.data:
                if "farrodata" in sec:            # (the rest of the constants: near ones, read in the RAM)
                    self.place(self.name(u, n), d)
                    self.fix += [(self.sym[self.name(u, n)] - ROM + o, k, s, u) for o, k, s in rel]
                else:
                    self.bss(self.name(u, n), len(d))
                    if any(d) or rel:
                        self.init.append((self.name(u, n), d, rel, u))
            for n, size, al in u.bss:
                k = self.name(u, n)
                if k not in self.sym:
                    self.bss(k, size, al)

    def functions(self, asm=()):
        """asm: (name, items) written by hand"""
        fs, errs = [], []
        for u in self.us:
            for n, l in u.funcs:
                try:
                    fs.append((u, self.name(u, n), Fn(u, n, l).out))
                except Err as e:
                    errs.append(str(e))
        fs += [(None, n, l) for n, l in asm]
        if errs:
            raise SystemExit("\n".join(errs[:40]))
        while len(self.rom) % 2:
            self.rom.append(0xFF)
        base = ROM + len(self.rom)
        items = []                      # [kind, data, unit, scope, size]
        for k, (u, n, out) in enumerate(fs):
            items.append(["sym", n, u, k, 0])
            for x in out:
                if x[0] == "text":
                    items.append(["text", x[1], u, k, 0])
                elif x[0] == "br":
                    items.append(["br", x[1:], u, k, 2])
                elif x[0] in ("call", "jp"):
                    items.append([x[0], x[1], u, k, 4])
                elif x[0] == "label":
                    items.append(["label", x[1], u, k, 0])
                elif x[0] == "bytes":
                    items.append(["bytes", x[1], u, k, len(x[1])])
        dummy = lambda m: str({"hi:": 0x4567, "lo:": 0x4567}.get(m[1], 0x204567)) if not re.match(r"\w", m[2]) else self.value(m, None, True)
        # sizes of what names a symbol: the symbols of data are known already, those of functions are above 64 KB
        for it in items:
            if it[0] == "text":
                it[4] = len(encode(self.text(it[1], it[2], early=True)))
        while True:
            pc, lab = base, {}
            for it in items:
                if it[0] == "sym":
                    self.sym[it[1]] = pc
                elif it[0] == "label":
                    lab[it[3], it[1]] = pc
                pc += it[4]
            pc, grew = base, False
            for it in items:
                if it[0] == "br" and it[4] == 2:
                    d = lab[it[3], it[1][1]] - pc - 2
                    if not -128 <= d <= 127:
                        it[4], grew = 3, True
                elif it[0] in ("call", "jp") and it[4] == 4:
                    d = self.target(it) - pc - 3
                    if -32768 <= d <= 32767:
                        pass
                pc += it[4]
            if not grew:
                break
        pc = base
        self.lines = []
        for it in items:
            k = it[0]
            if k == "text":
                b = encode(self.text(it[1], it[2]))
                if len(b) != it[4]:
                    raise Err("size of %s" % it[1])
            elif k == "br":
                d = lab[it[3], it[1][1]] - pc - it[4]
                c = JR[it[1][0]]
                b = bytes([c, d & 255]) if it[4] == 2 else bytes([c + 0x10]) + (d & 0xFFFF).to_bytes(2, "little")
            elif k in ("call", "jp"):
                b = bytes([0x1D if k == "call" else 0x1B]) + self.target(it).to_bytes(3, "little")
            elif k == "bytes":
                b = it[1]
            else:
                b = b""
            if b:
                self.lines.append((pc, it[1] if k == "text" else "%s %s" % (k, it[1])))
            self.rom += b
            pc += it[4]
        self.code_size = pc - base

    def target(self, it):
        return self.find(it[2], it[1]) if it[2] else self.sym[it[1]]

    def text(self, s, u, early=False):
        def f(m):
            n, k = re.match(r"(.*)([+-]\d+)$", m[2]).groups()
            try:
                v = (self.find(u, n) if u else self.sym[n]) + int(k)
            except (Err, KeyError):
                if not early:
                    raise
                v = 0x204567            # a function's
            if m[1] == "hi:":
                return "0x%x" % (0x4567 if early else v >> 16)
            if m[1] == "lo:":
                return "0x%x" % (0x4567 if early else v & 0xFFFF)
            return "0x%x" % v
        s = re.sub(r"<(\w\w:)?([^>]*)>", f, s)
        # an array in the ROM through a segment: only the lower half is added
        m = re.match(r"(add r\w+,|lda \w+,\w+\+)0x(\w+)$", s)
        if m and "<" not in s:
            s = m[1] + "0x%x" % (int(m[2], 16) & 0xFFFF)
        return s

    def done(self):
        for o, k, s, u in self.fix:
            n, _, p = s.partition("+")
            v = self.find(u, n) + (int(p) if p else 0)
            self.rom[o:o + 2] = (v >> 16 if k == "seg" else v & 0xFFFF).to_bytes(2, "little")
