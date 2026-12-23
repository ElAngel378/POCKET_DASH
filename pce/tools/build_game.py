#!/usr/bin/env python3
"""Builds pce/bin/POCKETDASH.pce, the game.

    python pce/tools/build_game.py [level ...]          # only these levels (default: all that work)

Banks of 8 KB: 0 the code that is always there (engine.s, music.s, the C library), then the C code (game.c,
menu.c: a pair of banks each), the tables of page 6, the background's strips, pictures, songs, levels.
"""
import re
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import level_art as A
import level_compile as C
import level_pack as L
import screens
import sprites as S
from build_jukebox import CC65, OUT, PAGE, PCE, SONGS, byte_lines, pack_songs

NAME = "POCKETDASH"
LIB = CC65.parent / "LIB/nes.lib"               # cc65's own C runtime (multiply, stack ...), nothing of the console
V_SLOTS, V_SKY, V_GROUND, V_SATB = 0x1000, 0x2000, 0x2300, 0x2700
V_SPRITES = 0x2800
GAME_BANK, MENU_BANK, DATA_BANK, FIRST = 1, 3, 5, 6
C_STACK = 0x2140              # (under it: the processor's own, $2140-$21FF)
FLAG_SAWS = 128
SAW_IDS = [4, 8, 9, 10, 11, *range(0x74, 0x7E), 0x7F]
SAW_CORE = {4: (8, 0, 4), 8: (16, 16, 10), 9: (0, 16, 10), 10: (16, 0, 10), 11: (0, 0, 10),
            **{0x74 + i: (24 - 16 * (i % 3), 24 - 16 * (i // 3), 15) for i in range(9)}, 0x7D: (8, 8, 4), 0x7F: (8, 16, 4)}
COL_DEATH_PIT, KIND_SAW = 0x17, 0x40

CFG = """
MEMORY {
    ZP:    start = $00, size = $100, type = rw;
    RAM:   start = $2200, size = $1E00, type = rw;
    ROM:   start = $E000, size = $1FF6, fill = yes, fillval = $FF, file = "%(o)s/game_0.bin";
    VEC:   start = $FFF6, size = $0A, fill = yes, file = "%(o)s/game_0.bin";
    GAMEB: start = $8000, size = $4000, fill = yes, fillval = $FF, file = "%(o)s/game_1.bin";
    MENUB: start = $8000, size = $4000, fill = yes, fillval = $FF, file = "%(o)s/game_2.bin";
    DATAB: start = $C000, size = $2000, fill = yes, fillval = $FF, file = "%(o)s/game_3.bin";
}
SEGMENTS {
    ZEROPAGE: load = ZP, type = zp;
    PIECES:   load = RAM, type = bss, align = $100;
    BSS:      load = RAM, type = bss, define = yes;
    CODE:     load = ROM, type = ro;
    RODATA:   load = ROM, type = ro;
    DATA:     load = ROM, type = ro, optional = yes;
    GAME:     load = GAMEB, type = ro;
    MENU:     load = MENUB, type = ro;
    TABLES:   load = DATAB, type = ro;
    VECTORS:  load = VEC, type = ro;
}
SYMBOLS { __WAVE_BANK__: type = export, value = %(wave)d; }
"""


class Rom:
    def __init__(self):
        self.data = bytearray()

    def at(self):
        return FIRST + len(self.data) // PAGE, len(self.data) % PAGE

    def align(self, n=PAGE):
        self.data += bytes(-len(self.data) % n)

    def add(self, data, align=1, within=None):
        """-> (bank, offset in it); `within`: must end at most this many bytes after its bank's start"""
        self.align(align)
        if within and len(self.data) % PAGE + len(data) > within:
            self.align()
        if within and len(data) > within:
            raise SystemExit(f"{len(data)} bytes, more than {within}")
        where = self.at()
        self.data += data
        return where


saw_kinds = {}


def level_kinds(p):
    """a byte a cell: its collision type, or KIND_SAW + the number of a pair (saw part, collision type)"""
    out = []
    for col, mt in p["kinds"]:
        if mt in L.PITS:
            out.append(COL_DEATH_PIT)
        elif mt in L.SAWS and mt in SAW_IDS:
            out.append(KIND_SAW + saw_kinds.setdefault((mt, col), len(saw_kinds)))
            assert out[-1] < 256
        else:
            out.append(col)
    return bytes(out)


def properties(name):
    root = A.ET.parse(A.TMX / f"{name}.tmx").getroot()
    return {p.get("name"): p.get("value") for p in root.findall("properties/property")}, root


def song_file(name):
    key = lambda s: re.sub(r"\W|_", "", s).lower()
    return next((f for f in sorted(SONGS.glob("*.fur")) if key(f.stem) == key(name)), None)


def song_title(f):
    """as in the Game Boy version's music test: the name written in full, else the file's"""
    t = {"menuloop": "MENU THEME", "toe": "THEORY OF EVERYTHING", "toe2": "THEORY OF EVERYTHING 2", "ultimate": "ULTIMATE DESTRUCTION",
         "timemachine": "TIME MACHINE", "xstep": "XSTEP"}.get(f.stem.lower())
    return t or re.sub(r"(?<=[a-z])(?=[A-Z])|_", " ", f.stem).upper()


def share_tiles(packs):
    """levels whose tiles don't turn use common sets of at most 1023 tiles: many are the same"""
    pools = []
    for p in sorted((p for p in packs if not p["spin"]), key=lambda p: -p["count"]):
        d = p["parts"]["tiles"]
        mine = [d[i:i + 16] for i in range(0, len(d), 16)]
        fit = [q for q in pools if len(q[0].keys() | set(mine)) <= 1023]
        if not fit:
            fit = [({}, [])]
            pools += fit
        ids, users = max(fit, key=lambda q: len(q[0].keys() & set(mine)))
        for t in mine:
            ids.setdefault(t, len(ids) + 1)
        users.append(p)
        cells = np.frombuffer(p["parts"]["cells"], "<u2").copy()
        own = (cells & L.FIXED == 0) & (cells & 1023 > 0)
        new = np.array([0] + [ids[t] for t in mine], "<u2")
        cells[own] = cells[own] & ~np.uint16(1023) | new[cells[own] & 1023]
        p["parts"]["cells"] = cells.tobytes()
    for ids, users in pools:
        for p in users:
            p["parts"]["tiles"] = b"".join(ids)


tile_places = {}


def add_level(rom, p, songs):
    """puts a level's parts into the ROM -> its header (engine.s lv_...)"""
    d, h, w = p["parts"], p["h"], p["w"]
    rom.align(16)
    start = len(rom.data)
    rom.data += d["columns"]
    # the tiles that turn, all tiles, how many different columns * 2; which of them each column is, * 2; then for those the
    # parts of rows 0-7, 8-15, ...: the address in page 2 (a multiple of 8) + how many banks further on
    columns = list(zip(*(p["refs"][i:i + w] for i in range(0, len(p["refs"]), w))))
    number = {}
    which = [number.setdefault(c, len(number)) for c in columns]
    index = b"".join((2 * v).to_bytes(2, "little") for v in [0, 0, 0, 0] + which)
    index = p["spin"].to_bytes(2, "little") + p["count"].to_bytes(2, "little") + (2 * len(number)).to_bytes(2, "little") + index[6:]
    for r in (c[k] for k in range(len(columns[0])) for c in number):
        at = start % PAGE + r
        assert at // PAGE < 8
        index += (0x4000 + at % PAGE + at // PAGE).to_bytes(2, "little")
    where = [rom.add(index, within=2 * PAGE), rom.add(d["cells"], within=2 * PAGE), rom.add(level_kinds(p), within=2 * PAGE),
             tile_places.get(d["tiles"]) or tile_places.setdefault(d["tiles"], rom.add(d["tiles"], 16)), rom.add(d["colours"]), rom.add(d["palettes"], within=2 * PAGE), rom.add(d["objects"], within=2 * PAGE)]
    props, root = properties(p["name"])
    sys.path.insert(0, str(A.REPO / "tools"))
    import build_levels as BL
    flags = (1 if props.get("Max fall") == "7" else 0) | (2 if BL.orbs_without_rings(root) else 0) | (
        FLAG_SAWS if any(k >= KIND_SAW for k in level_kinds(p)) else 0)
    f = song_file(props.get("Song") or "")
    song = 255 if f is None else songs.setdefault(f, len(songs))
    head = w.to_bytes(2, "little") + bytes([h, 2 * h, p["wide"], flags, song, FIRST + start // PAGE]) + (2 * p["places"]).to_bytes(2, "little")
    head += bytes([len(p["sets"]) << 4]) + b"".join(bytes([b, o & 255, o >> 8]) for b, o in where)
    assert len(head) == 32
    return head


def tables(names, heads, sheet, objs, song_text, slots):
    lo = lambda n, v: f"{n}_lo:\n        .lobytes " + "\n        .lobytes ".join(", ".join(v[i:i + 8]) for i in range(0, len(v), 8)) + "\n"
    both = lambda n, v: lo(n, v) + lo(n, v).replace("lobytes", "hibytes").replace("_lo:", "_hi:")
    t = song_text.replace('"RODATA"', '"TABLES"') + '.segment "RODATA"\n'       # (engine.s _song has them there)
    t += ".export slot_lo, slot_hi, block_lo, block_hi, strip_lo, strip_hi, group_at, row6, reverse\n.import pass\n"
    t += both("slot", [str(V_SLOTS + 16 * i) for i in range(256)])
    t += both("block", [f"pass + {i * 15 + i // 32}" for i in range(256)])
    t += both("strip", [str(0x4000 + 192 * i) for i in range(64)])
    t += "group_at: .word " + ", ".join(f"pass + {i * 481}" for i in range(8)) + "\n"
    t += "row6:\n" + byte_lines([i % 6 for i in range(160)]) + "\n"
    t += "reverse:\n" + byte_lines([int(f"{i:08b}"[::-1], 2) for i in range(256)]) + "\n"
    t += '.segment "TABLES"\n.export levels, pic_lo, pic_hi, obj_kind, obj_pic\n'
    t += "levels:\n" + "".join(byte_lines(h) + "\n" for h in heads)
    t += both("pic", [f"pic{i}" for i in range(len(sheet.pictures))])
    base = V_SPRITES >> 5
    for i, pieces in enumerate(sheet.pictures):
        b = [len(pieces)]
        for x, y, n, pal, turn in pieces:
            w = base + 2 * n
            b += [x & 255, y & 255, w & 255, w >> 8, 0x80 | pal, (8 if turn & S.FX else 0) | (0x80 if turn & S.FY else 0)]
        t += f"pic{i}:\n{byte_lines(b)}\n"
    kind = {i: objs.get(i, (255, 0)) for i in range(256)}
    t += ".export _sprite_colours\n_sprite_colours:\n" + byte_lines(b"".join(c.to_bytes(2, "little") for c in S.colours() + screens.fx_colours())) + "\n"
    t += ".export _save_slot\n_save_slot:\n" + byte_lines(slots) + "\n"
    t += "obj_kind:\n" + byte_lines([5 if i in (5, 6, 11) else kind[i][0] for i in range(256)]) + "\n"
    t += ".export _obj_pic = obj_pic\nobj_pic:\n" + byte_lines([kind[i][1] for i in range(256)]) + "\n"
    return t


def icon_tables(at, half, mini_of):
    t = ""
    for name, v in (("bank", [b for b, _ in at]), ("half", [int(h) for h in half]), ("from", sum(([o & 255, o >> 8] for _, o in at), []))):
        t += f".export _icon_{name}\n_icon_{name}:\n{byte_lines(v)}\n"
    return t + f".export _mini_of\n_mini_of:\n{byte_lines(mini_of)}\n"


FRAME_HZ = 7159090.9 / 1365 / 263 * 3      # (21.477 MHz / 1365 / 263)


def beat_tables(rom, files, hzs):
    """the Game Boy songs' beats (src/furnace/furnace_beats_*.c: ticks, code) in frames: 0 nothing, 1 weak, 2 strong,
    3 a beat while the drums rest, 254 end, 255 loop"""
    text = "".join(f.read_text() for f in sorted((A.REPO / "src/furnace").glob("furnace_beats_*.c")))
    all_ = {n: list(map(int, re.findall(r"\d+", b))) for n, b in re.findall(r"fbeats_(\w+)\[\] = \{(.*?)\};", text, re.S)}
    loops = {n: int(o) for n, o in re.findall(r"\{ fbeats_(\w+), fbeats_\w+ \+ (\d+) \}", text)}
    key = lambda s: re.sub(r"\W|_", "", s).lower()
    rows = []
    for f, hz in zip(files, hzs):
        d = all_.get(key(f.stem))
        if d is None:
            print("no beats:", f.stem)
            d = [0, 254]
        loop, out, tick, at, frame = loops.get(key(f.stem)), b"", 0, 0, 0
        for i in range(0, len(d), 2):
            if i == loop:
                at = len(out)
            tick += d[i]
            n = round(tick * FRAME_HZ / hz) - frame
            frame += n
            while n > 255:
                out += bytes([255, 0])
                n -= 255
            out += bytes([n, d[i + 1]])
        b, o = rom.add(out, within=2 * PAGE)
        rows.append((b, o + 0x4000, o + 0x4000 + at))
    t = '.segment "TABLES"\n'
    for name, v in (("bank", [r[0] for r in rows]), ("from", sum(([r[1] & 255, r[1] >> 8] for r in rows), [])), ("loop", sum(([r[2] & 255, r[2] >> 8] for r in rows), []))):
        t += f".export _beat_{name}\n_beat_{name}:\n{byte_lines(v)}\n"
    return t


SAMPLES = [("sfx_data", "play_sound_data"), ("sfx_data", "quit_sound_data"), ("level_complete_sfx", "level_complete_sfx_data")]


def samples(rom):
    """the Game Boy's sounds (4 bits, 8192 Hz) at the timer's fastest rate -> C tables"""
    from scipy.signal import resample
    at = []
    for f, n in SAMPLES:
        t = (A.REPO / f"src/sfx/{f}.c").read_text()
        d = [int(v, 16) for v in re.findall(r"0x(\w\w)", re.search(n + r"\[\w+\] = \{(.*?)\};", t, re.S)[1])]
        v = np.array([x for b in d for x in (b >> 4, b & 15)], float) - 7.5
        pad = 512
        v = np.concatenate([np.zeros(pad), v, np.zeros(pad)])
        rate = 7159090.9 / 1024 / 8192
        v = resample(v, round(len(v) * rate))[round(pad * rate):-round(pad * rate)]
        v = np.clip(np.round(v * 7 / 7.5 + 8), 1, 15).astype(int).tolist()
        v += [0] * (2 - len(v) % 2)
        at.append(rom.add(bytes(a << 4 | b for a, b in zip(v[::2], v[1::2]))))
    return "#define SAMPLE_BANKS { %s }\n#define SAMPLE_AT { %s }\n" % (", ".join(str(b) for b, _ in at), ", ".join(str(0x4000 + o) for _, o in at))


def compile_c(src):
    s = OUT / f"{src.stem}_c.s"
    subprocess.run([CC65 / "cc65.exe", "-Oirs", "-Cl", "--cpu", "huc6280", "-t", "none", "-g", "-I", OUT, "-I", PCE / "src", src, "-o", s], check=True)
    return s


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    names = sys.argv[1:] or [n for n in L.level_names() if song_file(properties(n)[0].get("Song") or "")]     # (the test levels have no song)
    with ProcessPoolExecutor(8) as ex:
        packs = list(ex.map(L.try_pack, names))
    for p in [p for p in packs if isinstance(p, str)]:
        print("left out:", p)
    packs = [p for p in packs if not isinstance(p, str)]

    rom, songs = Rom(), {}
    inc = {"GAME_BANK": GAME_BANK, "MENU_BANK": MENU_BANK, "DATA_BANK": DATA_BANK, "C_STACK": C_STACK,
           "V_SLOTS": V_SLOTS, "V_SKY": V_SKY, "V_GROUND": V_GROUND, "V_SATB": V_SATB}
    inc["STRIP_BANK"] = rom.add(C.back_strips(), PAGE)[0]
    sheet = S.Sheet()
    objs = S.objects(sheet)
    inc["RING_PIC"] = S.ring(sheet)
    if len(sheet.pictures) > 256:
        raise SystemExit("more than 256 pictures")
    v_player = V_SPRITES + 64 * len(sheet.patterns)
    player = S.Sheet()
    player.patterns = S.player()
    sys.path.insert(0, str(A.REPO / "tools"))
    import build_levels as BL
    # the songs, in the order they get their numbers: the menus', then the levels'
    if song_file("menuloop"):
        songs[song_file("menuloop")] = 0
    for p in packs:
        f = song_file(properties(p["name"])[0].get("Song") or "")
        if f:
            songs.setdefault(f, len(songs))
    practice = song_file("stayinsideme")
    songs.setdefault(practice, len(songs))
    mtiles, msprites, menu_tables = screens.menu([BL.level_info(p["name"]) for p in packs], [song_title(f) for f in songs])
    (OUT / "menu_tables.h").write_text(menu_tables)
    fx = S.Sheet()
    fx.patterns, fx_at, fx_tables = screens.fx()
    h = {"PLAYER_PATTERN": v_player >> 5, "FLAG_SAWS": FLAG_SAWS, "V_SLOTS": V_SLOTS, "V_GROUND": V_GROUND, "V_SPRITES": V_SPRITES, "V_PLAYER": v_player,
         "P_CUBE": S.CUBE, "P_SHIP": S.SHIP, "P_BALL": S.BALL, "P_UFO": S.UFO, "P_MINI": S.MINI, "P_MINI_CUBE": S.MINI_CUBE,
         "V_FX": v_player + 64 * len(player.patterns), "FX_PATTERN": (v_player >> 5) + 2 * len(player.patterns),
         "V_FREE": v_player + 64 * (len(player.patterns) + len(fx.patterns)), "LEVELS": len(packs)}
    for n, d in (("GROUND", C.ground_tiles()[0]), ("GROUND_REV", C.ground_tiles(True)[0]), ("SPRITES", sheet.data()), ("PLAYER", player.data()), ("FX", fx.data()), ("MTILES", mtiles), ("MSPRITES", msprites)):
        b, o = rom.add(d)
        h |= {f"R_{n}_BANK": b, f"R_{n}": o, f"R_{n}_SIZE": len(d)}
    h |= {"V_MTILES": 0x2800, "V_MSPRITES": 0x2800 + -(-len(mtiles) // 512) * 256}
    h["V_MICONS"] = h["V_MSPRITES"] + len(msprites) // 2
    if h["V_MICONS"] + 64 * 46 > 0x8000:
        raise SystemExit("no room for the menus' sprites")
    h |= {"SONGS": len(songs), "PRACTICE_SONG": songs[practice]}
    h["MENU_SONG"] = songs.setdefault(song_file("menuloop"), len(songs)) if song_file("menuloop") else 255
    icon_data, half, minis, mini_of = S.icons()
    icon_at = [rom.add(d) for d in icon_data]
    b, o = rom.add(minis)
    h |= {"ICONS": len(icon_data), "R_MINIS_BANK": b, "R_MINIS": o}
    if h["V_FREE"] > 0x8000:
        raise SystemExit("no room for the sprites")
    (OUT / "levels.txt").write_text("\n".join(p["name"] for p in packs))
    share_tiles(packs)
    size = len(rom.data)
    heads = [add_level(rom, p, songs) for p in packs]
    size = len(rom.data) - size
    sample_text = samples(rom)
    rom.align()
    text = "/* made by build_game.py */\n" + "".join(f"#define {k} {v}u\n" for k, v in h.items())
    text += "".join(f"#define {k} {v}u\n" for k, v in fx_at.items())
    text += sample_text
    text += "#define ICON_COLOURS { %s }\n" % ", ".join(map(str, screens.icon_colours()))
    pairs = list(saw_kinds) or [(4, 0)]
    text += "#define SAW_COL { %s }\n" % ", ".join(str(c) for _, c in pairs)
    text += "#define SAW_PART { %s }\n" % ", ".join(str(SAW_IDS.index(m)) for m, _ in pairs)
    text += "#define SAW_CORE { %s }\n" % ", ".join("{ %d, %d, %d }" % SAW_CORE[m] for m in SAW_IDS)
    (OUT / "vram.h").write_text(text)
    (OUT / "fx_tables.h").write_text(fx_tables)
    (OUT / "game.inc").write_text("".join(f"{k} = {v}\n" for k, v in inc.items()))
    song_banks, song_text, wave_bank, _ = pack_songs(list(songs), FIRST + len(rom.data) // PAGE)
    rom.data += song_banks
    beat_text = beat_tables(rom, list(songs), pack_songs.hz)
    (OUT / "game_tables.s").write_text(tables(names, heads, sheet, objs, song_text, [BL.level_info(p["name"])["save"] for p in packs]) + icon_tables(icon_at, half, mini_of) + beat_text)
    (OUT / "game.cfg").write_text(CFG % {"o": OUT.as_posix(), "wave": wave_bank})
    objs_ = []
    for src in (PCE / "src/engine.s", PCE / "src/music.s", OUT / "game_tables.s", compile_c(PCE / "src/game.c"), compile_c(PCE / "src/effects.c"), compile_c(PCE / "src/sfx.c"), compile_c(PCE / "src/save.c"), compile_c(PCE / "src/icon.c"), compile_c(PCE / "src/menu.c")):
        objs_.append(OUT / f"game_{src.stem}.o")
        subprocess.run([CC65 / "ca65.exe", "-g", "--cpu", "huc6280", "-I", OUT, "-I", PCE / "src", "-l", OUT / f"game_{src.stem}.lst", src, "-o", objs_[-1]], check=True)
    subprocess.run([CC65 / "ld65.exe", "-C", OUT / "game.cfg", *objs_, LIB, "-o", OUT / "game_x.bin", "-m", OUT / "game.map", "-Ln", OUT / "game.lbl"], check=True)
    # ca65 takes a zero page variable that is used before its line in the file for an absolute one: $00xx, the video chip
    zp = {l.split()[2][1:] for l in (OUT / "game.lbl").read_text().splitlines() if int(l.split()[1], 16) < 256}
    for lst in OUT.glob("game_*.lst"):
        for l in lst.read_text(errors="replace").splitlines():
            m = re.match(r"[0-9A-F]{6}r \d+ +([0-9A-F]{2}) rr rr +(?:@?\w*:)? *\w{3} +(\w+)", l)
            if m and m[2] in zp and m[1] not in ("20", "4C"):
                raise SystemExit(f"{lst.name}: zero page variable used before it is declared: {l.strip()}")
    out = b"".join((OUT / f"game_{i}.bin").read_bytes() for i in range(4)) + rom.data
    card = 1 << 18
    while card < len(out):
        card *= 2
    (PCE / f"bin/{NAME}.pce").write_bytes(out + bytes([255]) * (card - len(out)))
    print(f"{len(packs)} levels, {len(songs)} songs, {len(out) // 1024} KB of a {card // 1024} KB card; "
          f"levels {size // 1024} KB, songs {len(song_banks) // 1024} KB; "
          f"sprites up to ${h['V_FREE']:X}")
    m = (OUT / "game.map").read_text()
    for s in ("ZEROPAGE", "BSS", "PIECES", "CODE", "RODATA", "GAME", "MENU", "TABLES"):
        r = re.search(rf"^{s}\s+(\w+)\s+(\w+)\s+(\w+)", m, re.M)
        if r:
            print(f"  {s} {r[1]}-{r[2]} {int(r[3], 16)}", end="")
    print()


if __name__ == "__main__":
    main()
