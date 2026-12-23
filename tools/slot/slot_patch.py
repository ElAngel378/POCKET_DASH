"""Writes a level into the ROM with one level slot, without compiling anything.

    python tools/slot/slot_patch.py kit.zip level.tmx out.gb

The kit (tools/slot/make_kit.py) has that ROM, its symbols and the converter. The converter's
output is C files with nothing but data: assemble() turns them into the bytes the compiler would,
each in its place: the level's own banks, or the fixed tables next to the code (slot_gen.py)."""
import re
import sys
import tempfile
import zipfile
from pathlib import Path

BANK = 0x4000
# (bytes, "p" a pointer) of the structs in the generated files
STRUCTS = {
    "uint8_t": [1], "char": [1], "uint16_t": [2], "SpDef": [2, 2, 1], "level_colour_t": [2, 1],
    "BsSkip": [2, 2, 2, 2, 1, 1], "BgLevelInfo": [2, 2, 2, 1, 1, 1, 1, 1],
    "Level": [2, 2, 2, 2, 2, 2, 2, 1, 1, 1, 2, 1, 2, 1, 1, 1, 1],
}
ARRAY = re.compile(r"^(static )?const (\w+)((?: ?\* ?(?:const ?)?)?)\s*(\w+)((?:\[[^\]]*\])?) = (.*?);[^\n]*$", re.S | re.M)


def clean(text):
    return re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)


class Rom:
    def __init__(self, data, symbols):
        self.data = bytearray(data)
        self.symbols = dict(symbols)      # name -> place in the ROM file
        self.written = []                 # (start, end)

    def cpu(self, name):
        at = self.symbols[name]
        return at if at < BANK else BANK + at % BANK

    def bank(self, name):
        return self.symbols[name] // BANK

    def put(self, at, data, room=None, what=""):
        if room is not None and len(data) > room:
            raise ValueError("%s: %d bytes, %d fit" % (what, len(data), room))
        self.data[at:at + len(data)] = data
        self.written.append((at, at + len(data)))

    def checksum(self):
        self.data[0x14E:0x150] = b"\0\0"
        self.data[0x14E:0x150] = (sum(self.data) & 0xFFFF).to_bytes(2, "big")


class Item:
    """One array or struct of a generated file"""
    def __init__(self, name, kind, pointer, count, body):
        self.name, self.body = name, body.strip()
        self.sizes = [2] if pointer else STRUCTS[kind]
        self.text = kind == "char"
        self.count = count
        if self.text:
            self.values = None
        else:
            body = self.body.replace("(const uint8_t *)", "")
            self.values = [v.strip() for v in re.sub(r"[{}]", " ", re.sub(r"\}\s*,", ",", body)).split(",") if v.strip()]
            assert len(self.values) % len(self.sizes) == 0 or count, "%s: %d values" % (name, len(self.values))
        self.size = (count or (len(self.values) // len(self.sizes))) * sum(self.sizes)

    def bytes(self, rom, constants):
        if self.text:
            return self.body.strip('"').encode("ascii").ljust(self.size, b"\0")
        out = bytearray()
        for i, v in enumerate(self.values):
            out += value(v, rom, constants).to_bytes(self.sizes[i % len(self.sizes)], "little")
        assert len(out) <= self.size, self.name
        return bytes(out.ljust(self.size, b"\0"))


def value(v, rom, constants):
    total = 0
    for sign, term in re.findall(r"([+-]?)\s*(BANK\(\w+\)|\w+)", v):
        if re.fullmatch(r"(0x[0-9A-Fa-f]+|\d+)[uU]?", term):
            n = int(term.rstrip("uU"), 0)
        elif term.startswith("BANK("):
            n = rom.bank(term[5:-1])
        else:
            n = constants[term] if term in constants else rom.cpu(term)
        total += -n if sign == "-" else n
    return total


def items(text, constants):
    for _, kind, star, name, dims, body in ARRAY.findall(clean(text)):
        if kind not in STRUCTS or "sizeof" in body:       # (MAX_LEVELS: always 1)
            continue
        count = 1 if not dims else None
        if dims.strip("[] "):
            count = eval(dims.strip("[] "), {}, constants)     # (ours: BS_LEVEL_COUNT * 2)
        yield Item(name, kind, star, count, body)


def assemble(tree, rom):
    """The converted level (tree/src) into the ROM"""
    from slot_gen import FIRST_SLOT_BANK, NAME
    src, gfx = tree / "src", tree / "src" / "graphics"
    constants = {}
    for h in (tree / "include" / "bg_tiles.h", gfx / "bg_stream_tables.h", tree / "include" / "furnace_songs.h"):
        for n, v in re.findall(r"^#define (\w+) (\d+|0x[0-9A-Fa-f]+)\b", h.read_text(encoding="utf-8"), re.M):
            constants[n] = int(v, 0)

    # the slot's banks start empty: nothing of the last level stays
    fixed = {int(b) for b in (tree / "used_banks.txt").read_text().split()}
    for b in range(FIRST_SLOT_BANK, 255):
        if b not in fixed:
            rom.data[b * BANK:(b + 1) * BANK] = bytes([0xFF]) * BANK

    # the level's own banks: a file a bank, from its start
    todo = []
    files = sorted((src / "levels").glob("level_*.c")) + sorted(gfx.glob("bg_stream_*.c")) + [src / "sprites" / (NAME + "_sprites.c")]
    seen = {}
    for path in files:
        text = path.read_text(encoding="utf-8")
        bank = int(re.search(r"^#pragma bank (\d+)", text, re.M).group(1))
        assert bank not in seen and bank not in fixed and bank >= FIRST_SLOT_BANK, "%s: bank %d is taken" % (path.name, bank)
        seen[bank] = path
        at = start = bank * BANK
        for name, binary in re.findall(r'^INCBIN\((\w+), "([^"]+)"\)', text, re.M):
            data = (tree / binary).read_bytes()
            rom.symbols[name] = at
            rom.put(at, data)
            at += len(data)
        for item in items(text, constants):
            rom.symbols[item.name] = at
            todo.append((at, item))
            at += item.size
        assert at - start <= BANK, "%s: %d bytes in a bank" % (path.name, at - start)

    # the tables next to the code: where the ROM has them
    for path in (src / "assets.c", src / "level_colours.c", src / "level_collision.c", gfx / "bg_level_lists.c",
                 gfx / "bg_stream_tables.h", gfx / "quarter_pals_tables.h"):
        for item in items(path.read_text(encoding="utf-8"), constants):
            if item.name in rom.symbols:
                todo.append((rom.symbols[item.name], item))
            else:
                assert item.name in ("mixed_pals",), "%s: %s has no place in the ROM" % (path.name, item.name)
    songs = re.search(r"#define FUR_LEVEL_SONGS \{ (\w+) \}", (tree / "include" / "furnace_songs.h").read_text()).group(1)
    todo.append((rom.symbols["level_fur"], Item("level_fur", "uint8_t", "", 1, songs)))
    for at, item in todo:
        rom.put(at, item.bytes(rom, constants))


def patch(kit, tmx, start=True, log=None):
    """The ROM with the level in it (bytes). start: it opens straight in the level"""
    import contextlib
    import io
    with tempfile.TemporaryDirectory() as folder:
        tree = Path(folder).resolve()
        with zipfile.ZipFile(kit) as z:
            z.extractall(tree)
        return patch_tree(tree, tmx, start, log if log is not None else io.StringIO())


def patch_tree(tree, tmx, start=True, log=None):
    import contextlib
    sys.path.insert(0, str(tree / "tools" / "slot"))
    import slot_gen
    with contextlib.redirect_stdout(log or sys.stdout):
        slot_gen.generate(tree, tmx)
    symbols = {n: int(a, 16) for n, a in (l.split() for l in (tree / "symbols.txt").read_text().splitlines())}
    # (a symbol of a bank is 0xBBAAAA: bank and address)
    symbols = {n: (a & 0xFFFF) if a < 0x10000 else (a >> 16) * BANK + (a & 0x3FFF) for n, a in symbols.items()}
    rom = Rom((tree / "slot.gb").read_bytes(), symbols)
    assemble(tree, rom)
    if start:
        rom.put(rom.symbols["boot_level"], b"\0")
    rom.checksum()
    return bytes(rom.data)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    try:
        data = patch(sys.argv[1], sys.argv[2])
    except Exception as e:
        if type(e).__name__ != "SlotError":
            raise
        sys.exit(str(e))
    Path(sys.argv[3]).write_bytes(data)
    print("%s: %s" % (sys.argv[3], Path(sys.argv[2]).name))
