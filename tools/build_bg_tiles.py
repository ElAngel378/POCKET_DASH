"""Builds the gameplay background tile data from ONE image: levels/chr_data/game_art/bg_tiles.png.

    python tools/build_bg_tiles.py

bg_tiles.png is 16 tiles (128 px) wide; the colour of a pixel is its Game Boy colour index
(white = 0, light grey = 1, dark grey = 2, black = 3). Edit the art there and rerun this.

Sections (first tile row, tile count). Tile rows are 8 px:
    row  0  BASE          160  the level tile sheet every level loads (VRAM tiles 0..159);
                               include/famidash_metatiles_dmg.c indexes into it
    row 10  BLACK_FILL      1  CGB: replaces tile 26 (Famidash BLACK_* fill: black is
                               colour 2 on CGB, colour 3 on DMG)
    row 11  SAWS_0         52  sawblades, animation frame 0 (rows 11..14; rows 15, 16 are unused)
                               CGB: VRAM bank 1 tiles 64..115 (all levels); DMG: loaded into free
                               slots of levels with saws. Colours: 2 = black, 1 = ring, 3 = hub
                               (the DMG copy gets a colour 3 outline, see dmg_saw_outline)
    row 22  SAWS_1         52  sawblades, animation frame 1 (rotated anticlockwise)
    row 26  SAWS_2         52  sawblades, animation frame 2
    row 17  BLOCKS_B_CGB   20  Famidash block set B (CGB), replaces BLOCKS_B_SLOTS
    row 19  BLOCKS_B_DMG   20  Famidash block set B (DMG), replaces BLOCKS_B_SLOTS
    row 21  SPIKES_B_CGB    8  Famidash spike set B background spikes (CGB and DMG: the
                               gameplay BGP keeps the CGB colour order), replaces SPIKES_B_SLOTS
    row 30  SPIKES_C        4  Famidash spike set C pit spikes (CGB and DMG, tools/make_spikes_c.py),
                               replaces SPIKES_C_SLOTS
    row 31  BLOCKS_B2_CGB  20  the rest of block set B: plain blocks as bricks (CGB,
                               tools/make_blocks_b2.py), replaces BLOCKS_B2_SLOTS
    row 33  BLOCKS_B2_DMG  20  the same for DMG


Outputs:
    levels/chr_data/game_art/bg_base_tiles.bin          BASE, and the mirrored copy
    levels/chr_data/game_art/bg_base_tiles_flipped.bin  (mirror mode loads the flipped sheet)
    levels/chr_data/game_art/bg_extra_tiles.bin         every other section, per tile: normal + mirrored
    levels/chr_data/game_art/sgb_saw_tiles.bin          the same for the SGB (src/sgb_level.c)
    levels/chr_data/game_art/saw_anim_tiles.bin         the 3 saw frames, contiguous (CGB streams them)
    src/graphics/bg_level_tables.h             saw metatile tables, per level flags
    src/graphics/bg_level_lists.c              per level load lists (own bank)
    levels/chr_data/game_art/bg_sheet_<level>.bin       DMG levels with mirror portals: their whole sheet,
    src/graphics/bg_sheet_<level>.c            normal then mirrored (see BAKED SHEETS below)
    include/bg_tiles.h                         BG_BASE_TILE_COUNT

Per level and platform the load list says: extra tiles to load (VRAM bank, slot, count,
first extra tile), sheet tiles to move (DMG), fake spike tiles to make (DMG), and metatile tiles
to override.

FAKE SPIKES (DMG): CGB draws the fake spike metatiles (FAKE_SPIKE_MTS) with the real spikes'
tiles in palette 5, whose colour 3 (the white outline) is black like colour 2. DMG has one BGP,
so a level with fake spikes copies their sheet tiles to free slots one shade lighter
(fake_tile) and points the fake metatiles there. On DMG, BG
tiles 144..159 share VRAM with the coin sprite tiles, so tiles a level uses there move to
slots it leaves free, and its saw tiles go to free slots too.

BAKED SHEETS: a DMG mirror portal turns the display off and reloads the sheet mirrored. Loading a
level's extra tiles and moves one by one on top of it took up to 3 frames (Electroman: ~200
tiles), so a DMG level with a mirror portal and extra tiles or moves gets its sheet ready-made
(BASE with them applied, slots 0..159, both orientations): the flip is one copy, and only the
extra tiles outside it (saws in sprite slots) are still loaded one by one.
"""
import re
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
PNG = ROOT / "levels" / "chr_data" / "game_art" / "bg_tiles.png"

SAW_FRAMES = 3
SAW_TILES = 52   # saw tiles per animation frame: 0x00..0x2F (see SAW_METATILES) + 4 centre tiles

SECTIONS = [  # name, first row, tile count
    ("BASE", 0, 160),
    ("BLACK_FILL", 10, 1),
    ("SAWS_0", 11, SAW_TILES),
    ("BLOCKS_B_CGB", 17, 20),
    ("BLOCKS_B_DMG", 19, 20),
    ("SPIKES_B_CGB", 21, 8),
    ("SAWS_1", 22, SAW_TILES),
    ("SAWS_2", 26, SAW_TILES),
    ("SPIKES_C", 30, 4),
    ("BLOCKS_B2_CGB", 31, 20),
    ("BLOCKS_B2_DMG", 33, 20),
    ("SPIKES_A_EXTRA", 35, 2),
]
BLOCKS_B_SLOTS = [82, 83, 84, 85, 86, 87, 98, 99, 100, 101, 102, 103, 110, 111, 112, 113, 122, 123, 124, 125]
# plain blocks (NES $40..$49, $50..$59): Theory of Everything's bricks
BLOCKS_B2_SLOTS = list(range(72, 82)) + list(range(88, 98))
SPIKES_B_SLOTS = [0, 1, 23, 24, 25, 37, 38, 39]
# Metatiles 12 / 13 (background spikes) have the transparent tile 12 where spike set B has
# art: on CGB those quarters use tiles 0 / 1 of SPIKES_B_SLOTS.
SPIKES_B_OVERRIDES = [(12, 0, 0), (13, 2, 1)]
# The same for the default set (tools/make_spikes_a.py), and the half spikes on top of them: tile of SPIKES_A_EXTRA
SPIKES_A_OVERRIDES = [(12, 0, 0), (13, 2, 1), (19, 0, 0), (20, 2, 1)]
SPIKES_C_SLOTS = [19, 20, 33, 34]   # pit spikes left / right (NES $08, $09, $18, $19)
BLACK_FILL_SLOT = 26

# Famidash tile sets per level (by level map name), defaults: spikes A, blocks A
# Fake spike metatiles (CGB palette 5, see FAKE SPIKES above)
FAKE_SPIKE_MTS = [197, 198] + list(range(203, 211))
BLANK_TILE = 12

SAW_CENTER_MT = 120
BIG_SAW_PARTS = {116, 117, 118, 119, 121, 122, 123, 124}
SAW_VRAM_BASE = 64           # CGB VRAM bank 1
DMG_BG_SLOTS = 144           # DMG BG tiles 0..143 (144..159 = coin sprite tiles)
# blank, black fill (used by code). The ground strip tiles 48..53 are CGB VRAM bank 1 tiles: on DMG
# their bank 0 slots are only taken when the level's metatiles use them.
DMG_RESERVED_TILES = [12, 26]
# DMG BG tiles 128..255 are sprite tiles 128..255. Some of those sprites are never drawn on DMG, so
# a level short of slots (Theory of Everything: block set B, spike set C and every saw) puts saw
# tiles there: 224..237 (CGB-only mirror exit art; 238, 239 are the UFO badge) and, in levels
# without mirror portals, 208..223 (the mirror portal art). Only saw tiles (reloaded from ROM after
# the sprite tiles by reapply_bg_shared_slots), never moved sheet tiles (copied from VRAM).
# The DMG draws no object as a sprite but the coins (the others are in its background,
# tools/dmg_deco.py), so the level's tiles take the sprite tiles from 160 too, all but the coin's
# (192..195, 246, 247: include/famidash_sprites.h)
DMG_OBJECT_SLOTS = [t for t in range(160, 256) if t not in (192, 193, 194, 195, 246, 247)]
DMG_SHARED_SLOTS = list(range(224, 238))
DMG_MIRROR_SLOTS = list(range(208, 224))

# Sawblade metatiles: metatile id -> its 4 saw tiles (0..47, None = keep the sheet tile)
SAW_METATILES = {
    4: (0x1A, 0x1F, None, None),    # SMALL_SAW_BOTTOM_HALF
    8: (0x20, 0x21, 0x24, 0x25),    # MED_SAW_TOP_LEFT
    9: (0x22, 0x23, 0x26, 0x27),    # MED_SAW_TOP_RIGHT
    10: (0x28, 0x29, 0x2C, 0x2D),   # MED_SAW_BOTTOM_LEFT
    11: (0x2A, 0x2B, 0x2E, 0x2F),   # MED_SAW_BOTTOM_RIGHT
    116: (None, 0x01, 0x10, 0x11),  # BIG_SAW_TOP_LEFT
    117: (0x02, 0x03, 0x12, 0x13),  # BIG_SAW_TOP_MIDDLE
    118: (0x04, None, 0x14, 0x15),  # BIG_SAW_TOP_RIGHT
    119: (0x06, 0x07, 0x16, 0x17),  # BIG_SAW_MIDDLE_LEFT
    121: (0x08, 0x09, 0x18, 0x19),  # BIG_SAW_MIDDLE_RIGHT
    122: (0x0A, 0x0B, None, 0x1B),  # BIG_SAW_BOTTOM_LEFT
    123: (0x0C, 0x0D, 0x1C, 0x1D),  # BIG_SAW_BOTTOM_MIDDLE
    124: (0x0E, 0x0F, 0x1E, None),  # BIG_SAW_BOTTOM_RIGHT
    120: (0x30, 0x31, 0x32, 0x33),  # BIG_SAW_CENTER
    125: (0x00, 0x05, 0x1A, 0x1F),  # SMALL_SAW
    127: (None, None, 0x00, 0x05),  # SMALL_SAW_TOP_HALF
}


def read_png():
    img = Image.open(PNG).convert("L")
    w, h = img.size
    assert w == 128 and h % 8 == 0, "bg_tiles.png must be 128 px wide"
    px = img.load()
    # nearest of the 4 greys: 255 -> 0, 170 -> 1, 85 -> 2, 0 -> 3
    idx = lambda v: min(range(4), key=lambda i: abs(v - (255 - 85 * i)))
    tiles = []
    for ty in range(h // 8):
        for tx in range(16):
            rows = [[idx(px[tx * 8 + x, ty * 8 + r]) for x in range(8)] for r in range(8)]
            tiles.append(rows)
    return tiles


def dmg_saw_outline(rows):
    """DMG saws: the art only uses colours 1 and 2, which the dark DMG background palettes
    map to black like the dark sky. Saw pixels next to a sky pixel (colour 0) in the same
    tile become colour 3, which those palettes map to white (and the normal one to black)."""
    out = [r[:] for r in rows]
    for y in range(8):
        for x in range(8):
            if rows[y][x] == 0:
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < 8 and 0 <= ny < 8 and rows[ny][nx] == 0:
                    out[y][x] = 3
                    break
    return out


# the whole saws, in metatiles: [(metatiles, metatiles a row)]
SAW_SHAPES = [((125,), 1), ((8, 9, 10, 11), 2), ((116, 117, 118, 119, 120, 121, 122, 123, 124), 3)]
SAW_EDGE = 4


def sgb_saws(tiles):
    """One frame's saw tiles (rows of colours) for the SGB: the art as on CGB, with the pixels next to
    the sky around the saw marked SAW_EDGE (white: there are no bricks behind to set a black saw off).
    Found on the whole saw, so it is closed across the tiles; the hole in its middle gets none"""
    out = [[list(r) for r in t] for t in tiles]
    for mts, w in SAW_SHAPES:
        at = {}                         # pixel -> (tile, x, y)
        for i, m in enumerate(mts):
            for q, t in enumerate(SAW_METATILES[m]):
                if t is not None:
                    at.update({(i % w * 16 + q % 2 * 8 + x, i // w * 16 + q // 2 * 8 + y): (t, x, y)
                               for y in range(8) for x in range(8)})
        n = 16 * w
        solid = {p for p, (t, x, y) in at.items() if tiles[t][y][x]}
        sky, todo = {(-1, -1)}, [(-1, -1)]
        while todo:
            x, y = todo.pop()
            for p in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if p in solid:
                    t, px, py = at[p]
                    out[t][py][px] = SAW_EDGE
                elif p not in sky and -1 <= p[0] <= n and -1 <= p[1] <= n:
                    sky.add(p)
                    todo.append(p)
    return out


def gb_bytes(rows):
    out = bytearray()
    for row in rows:
        lo = hi = 0
        for v in row:
            lo = (lo << 1) | (v & 1)
            hi = (hi << 1) | (v >> 1)
        out += bytes([lo, hi])
    return bytes(out)


def fake_tile(data):
    """DMG fake spike tile: only its black outline (colour 3), hollow"""
    return bytes(data[i] & data[i + 1] if i % 2 == 0 else data[i - 1] & data[i] for i in range(16))


def mirrored(rows):
    return [row[::-1] for row in rows]


def runs(slots, first_src, only=None):
    """[(dst, count, src)] for runs of consecutive slots (only: the slots to load, default all)"""
    out = []
    for i, s in enumerate(slots):
        if only is not None and s not in only:
            continue
        if out and out[-1][0] + out[-1][1] == s and out[-1][2] + out[-1][1] == first_src + i:
            out[-1] = (out[-1][0], out[-1][1] + 1, out[-1][2])
        else:
            out.append((s, 1, first_src + i))
    return out


def main():
    all_tiles = read_png()
    section = {}
    for name, row, count in SECTIONS:
        section[name] = all_tiles[row * 16: row * 16 + count]
        assert len(section[name]) == count, name

    # The saws in bg_extra_tiles are only shown on DMG (CGB streams saw_anim_tiles.bin):
    # give them an outline there, see dmg_saw_outline.
    cgb_saws = [section["SAWS_%d" % f] for f in range(SAW_FRAMES)]
    for f in range(SAW_FRAMES):
        section["SAWS_%d" % f] = [dmg_saw_outline(t) for t in cgb_saws[f]]

    out_dir = ROOT / "levels" / "chr_data" / "game_art"
    (out_dir / "bg_base_tiles.bin").write_bytes(b"".join(gb_bytes(t) for t in section["BASE"]))
    (out_dir / "bg_base_tiles_flipped.bin").write_bytes(b"".join(gb_bytes(mirrored(t)) for t in section["BASE"]))

    # extra tiles: every section but BASE, in SECTIONS order; first index of each section
    extra = bytearray()
    first = {}
    k = 0
    for name, _, count in SECTIONS[1:]:
        first[name] = k
        for t in section[name]:
            extra += gb_bytes(t) + gb_bytes(mirrored(t))
        k += count
    assert k < 256
    (out_dir / "bg_extra_tiles.bin").write_bytes(extra)
    # the SGB's saws in the same places (src/sgb_level.c): white edge, black, no ring (colour 1: its
    # bright colour)
    sgb = bytearray(extra)
    for f in range(SAW_FRAMES):
        a = first["SAWS_%d" % f] * 32
        for t in sgb_saws(cgb_saws[f]):
            t = [[{SAW_EDGE: 3, 1: 0}.get(v, v) for v in r] for r in t]
            sgb[a:a + 32] = gb_bytes(t) + gb_bytes(mirrored(t))
            a += 32
    (out_dir / "sgb_saw_tiles.bin").write_bytes(sgb)
    # saw animation frames for the CGB VBlank handler: contiguous 16 byte tiles, 3 frames
    # (the art as drawn: bg_extra_tiles has the DMG version, see dmg_saw_outline)
    # then the same 3 frames striped (STRIPES setting: colour 0 on odd pixel columns becomes colour 1,
    # the darker sky; tools/bg_stream.py STRIPE_BIT)
    (out_dir / "saw_anim_tiles.bin").write_bytes(b"".join(
        gb_bytes(t) for f in range(SAW_FRAMES) for t in cgb_saws[f]) + b"".join(
        gb_bytes([[1 if v == 0 and x & 1 else v for x, v in enumerate(r)] for r in t])
        for f in range(SAW_FRAMES) for t in cgb_saws[f]))

    # levels in game_levels order
    assets = (ROOT / "src" / "assets.c").read_text()
    order = re.findall(r'&(level_\w+)', assets.split("game_levels[] = {")[1].split("};")[0])
    ident = {lv: lv[len("level_"):] for lv in order}
    src = (ROOT / "include" / "famidash_metatiles_dmg.c").read_text()
    a = src.index("const uint8_t metatiles[FAMIDASH_NUM_METATILES][4]")
    sheet_mt = [list(map(int, m)) for m in re.findall(r'\{ (\d+), (\d+), (\d+), (\d+) \}', src[a:src.index("};", a)])]

    def stream(loads, moves, fakes, overrides):
        data = [len(loads)] + [v for l in loads for v in l]
        data += [len(moves)] + [v for m in moves for v in m]
        data += [len(fakes)] + [v for f in fakes for v in f]
        data += [len(overrides)] + [v for o in overrides for v in o]
        return data

    def has_mirror_portal(name):
        sp = (ROOT / "src" / "sprites" / ("%s_sprites.c" % name)).read_text()
        return re.search(r"\{\s*\d+,\s*\d+,\s*(121|126)\s*\}", sp) is not None

    base = [gb_bytes(t) for t in section["BASE"]]
    base_rev = [gb_bytes(mirrored(t)) for t in section["BASE"]]

    def bake(loads, moves, fakes, rev):
        """The DMG sheet (slots 0..159) after apply_level_bg_tiles: BASE, the loads, the moves,
        the fake spike tiles"""
        vram = list(base_rev if rev else base)
        for bank, dst, count, first_tile in loads:
            for j in range(count):
                if dst + j < len(vram):
                    o = (first_tile + j) * 32 + (16 if rev and not bank & 0x80 else 0)
                    vram[dst + j] = bytes(extra[o:o + 16])
        for dst, src_ in moves:
            vram[dst] = vram[src_]
        for dst, src_ in fakes:
            vram[dst] = fake_tile(vram[src_])
        return b"".join(vram)

    streams = []   # (level var, cgb data, dmg data)
    sheets = {}    # level name -> baked DMG sheets (normal + mirrored): none since the streaming
    sheet_rest = {}
    pools = []     # (level name, metatile columns, CGB slots, DMG slots, own metatiles): tools/bg_stream.py
    col_tabs = {}  # level name -> its collision table (levels with metatiles of their own)
    import json
    import bg_stream
    fsrc = (ROOT / "include" / "famidash_metatiles_dmg.c").read_text()
    a = fsrc.index("famidash_metatile_collision[FAMIDASH_NUM_METATILES] =")
    fd_col = list(map(int, re.findall(r'\d+', fsrc[fsrc.index("{", a):fsrc.index("};", a)])))
    csrc = (ROOT / "include" / "famidash_metatiles.c").read_text()
    a = csrc.index("famidash_metatile_palettes[FAMIDASH_NUM_METATILES] =")
    fd_pal = list(map(int, re.findall(r'\d+', csrc[csrc.index("{", a):csrc.index("};", a)])))
    pal_tabs = {}  # level name -> its CGB palette table (the same levels)
    mixed_pals = {}  # level name -> its palettes per quarter (bg_stream.py), its list's number is its place
    for lv in order:
        name = ident[lv]
        level_map = (ROOT / "levels" / "level_data" / ("%s.bin" % name)).read_bytes()
        # the level's own metatiles (tools/compose.py, written by build_levels.py)
        side = ROOT / "levels" / "level_data" / ("%s_novel.json" % name)
        novel = {int(k): v for k, v in json.loads(side.read_text()).items()} if side.exists() else {}
        bold, sgb = ({tuple(map(int, a)): tuple(map(int, b)) for a, b in json.loads(side.read_text())} if side.exists() else {}
                     for side in (ROOT / "levels" / "level_data" / ("%s_%s.json" % (name, kind)) for kind in ("bold", "sgb")))
        if novel:
            col_tabs[name] = [novel[m]["col"] if m in novel else fd_col[m] for m in range(256)]
            pal_tabs[name] = list(fd_pal[:256])    # (its own ids: below)
        level_mts = set(level_map)
        fd_mts = level_mts - set(novel)     # Famidash metatiles: a level's own cells may use saw ids
        # metatile 120 is also Xstep's diamond: it is the big saw's centre only where big saws are
        big_saw = bool(fd_mts & BIG_SAW_PARTS)
        saw_mts = {m: t for m, t in SAW_METATILES.items() if m != SAW_CENTER_MT or big_saw}

        # The level's other tiles (its metatiles, its Famidash tile sets, DMG fake spikes) are
        # streamed (tools/bg_stream.py): the lists only hold what stays put.
        # CGB: the saws (bank bit 7: never load mirrored, CGB mirrors them with the X flip
        # attribute) and the black fill code uses
        # (a level without saws: none, their tiles stream the level's, bg_stream.py BANK1_SAW_SLOTS)
        saws = any(m in saw_mts for m in fd_mts)
        cgb = stream(([(0x81, SAW_VRAM_BASE, SAW_TILES, first["SAWS_0"])] if saws else []) +
                     [(0, BLACK_FILL_SLOT, 1, first["BLACK_FILL"])], [], [],
                     [])

        # DMG: the saw tiles the level shows, in sprite tiles DMG never draws (DMG_SHARED_SLOTS,
        # and DMG_MIRROR_SLOTS without mirror portals), then BG slots from the top
        mirror = has_mirror_portal(name)
        saw_k = sorted({saw_mts[m][q] for m in fd_mts if m in saw_mts for q in range(4)
                        if saw_mts[m][q] is not None})
        cands = DMG_SHARED_SLOTS + ([] if mirror else DMG_MIRROR_SLOTS) +             [t for t in range(DMG_BG_SLOTS - 1, -1, -1) if t not in DMG_RESERVED_TILES]
        saw_slot = dict(zip(saw_k, cands))
        loads = [(0, saw_slot[k_], 1, first["SAWS_0"] + k_) for k_ in saw_k]
        overrides = [(m, q, saw_slot[saw_mts[m][q]]) for m in sorted(fd_mts) if m in saw_mts
                     for q in range(4) if saw_mts[m][q] is not None]
        dmg = stream(loads, [], [], overrides)
        streams.append((lv, name, cgb, dmg, big_saw, saws))
        pools.append((name, [level_map[x * 64:(x + 1) * 64] for x in range(len(level_map) // 64)],
                      [t for t in range(160) if t not in (12, BLACK_FILL_SLOT)],
                      [t for t in list(range(DMG_BG_SLOTS)) + DMG_OBJECT_SLOTS
                       if t not in DMG_RESERVED_TILES and t not in saw_slot.values()],
                      novel, ([] if saws else bg_stream.BANK1_SAW_SLOTS) + bg_stream.BANK1_SLOTS, bold, sgb))

    import bg_stream
    for name, (ids, mixed) in bg_stream.write(pools).items():
        for m, v in ids.items():
            pal_tabs[name][m] = v     # (VRAM bank 1: the attribute's bank bit, bg_stream.py BANK1_SLOTS)
        if mixed:
            mixed_pals[name] = mixed

    # What the renderer needs per level, and the collision and palette tables of the levels with
    # metatiles of their own; the others use Famidash's (include/bg_level_info.h)
    C = ["/* Generated by tools/build_bg_tiles.py - do not edit */", "#pragma bank 16",
         "#include <gbdk/platform.h>", "#include <stdint.h>", '#include "bg_level_info.h"', "",
         "extern const uint8_t famidash_metatile_collision[256];", "extern const uint8_t famidash_metatile_palettes[256];"]
    for name in sheets:
        C += ["BANKREF_EXTERN(bg_sheet_%s)" % name, "extern const uint8_t bg_sheet_%s[];" % name]
    C += ["", "// levels with metatiles of their own (tools/compose.py)"]
    for name in col_tabs:
        for kind, t in (("col", col_tabs[name]), ("pal", pal_tabs[name])):
            C.append("const uint8_t level_%s_%s[256] = {" % (kind, name))
            C += ["    " + ", ".join(str(v) for v in t[i:i + 16]) + "," for i in range(0, 256, 16)]
            C.append("};")
    rest_of = {name: i + 1 for i, name in enumerate(sheets)}
    C += ["", "// game_levels order", "const BgLevelInfo bg_level_info[] = {"]
    for s in streams:
        own, sheet = s[1] in col_tabs, s[1] in sheets
        C.append("    { %s, %s, %s, %s, %d, %d, %d, %d }," % (
            ("level_col_%s" % s[1]) if own else "famidash_metatile_collision",
            ("level_pal_%s" % s[1]) if own else "famidash_metatile_palettes",
            ("bg_sheet_%s" % s[1]) if sheet else "0",
            ("BANK(bg_sheet_%s)" % s[1]) if sheet else "0",
            int(s[5]), int(s[4]), rest_of.get(s[1], 0), list(mixed_pals).index(s[1]) + 1 if s[1] in mixed_pals else 0))
    C.append("};")
    (ROOT / "src" / "level_collision.c").write_text("\n".join(C) + "\n", encoding="utf-8")
    M = ["/* Generated by tools/build_bg_tiles.py - do not edit (quarter_pals.c includes it) */",
         "// Palettes per quarter: a level's list, 4 palettes each (top left, top right, bottom left, bottom right)"]
    for name, codes in mixed_pals.items():
        M += ["static const uint8_t mixed_%s[] = {" % name] + [
            "    " + " ".join("%d," % (c >> (4 * q) & 15) for q in range(4)) for c in codes] + ["};"]
    M += ["// by BgLevelInfo.mixed - 1", "static const uint8_t *const mixed_pals[] = {"] + [
        "    mixed_%s," % name for name in mixed_pals] + ["    0", "};"]
    (ROOT / "src" / "graphics" / "quarter_pals_tables.h").write_text("\n".join(M) + "\n", encoding="utf-8")

    # baked DMG sheets: one file each, packed into free banks from the top down (the #pragma bank
    # numbers here are real banks; tools/build_levels.py allocates the level maps from bank 30 up)
    gfx = ROOT / "src" / "graphics"
    for old in list(out_dir.glob("bg_sheet_*.bin")) + list(gfx.glob("bg_sheet_*.c")):
        if old.stem[len("bg_sheet_"):] not in sheets:
            old.unlink()
    used = set()
    for f in (ROOT / "src").rglob("*.c"):
        if f.parent == gfx and f.name.startswith("bg_sheet_"):
            continue
        m = re.search(r'^#pragma\s+bank\s+(\d+)', f.read_text(errors="ignore"), re.M)
        if m:
            used.add(int(m.group(1)))
    bank, room = None, 0
    for name, data in sheets.items():
        if len(data) > room:
            bank = max(b for b in range(2, 255) if b not in used)
            used.add(bank)
            room = 16384
        room -= len(data)
        (out_dir / ("bg_sheet_%s.bin" % name)).write_bytes(data)
        (gfx / ("bg_sheet_%s.c" % name)).write_text("\n".join([
            "/* Generated by tools/build_bg_tiles.py - do not edit */",
            "#pragma bank %d" % bank, "#include <gbdk/platform.h>", "#include <gbdk/incbin.h>", "",
            "INCBIN(bg_sheet_%s, \"levels/chr_data/game_art/bg_sheet_%s.bin\")" % (name, name), ""]), encoding="utf-8")
        print("DMG %-20s baked sheet (mirror portals), bank %d" % (name, bank))

    # header
    idx = [0] * 256
    saw_rows = []
    for i, (m, tl) in enumerate(sorted(SAW_METATILES.items())):
        idx[m] = i + 1
        saw_rows.append("    { %s }, /* metatile %d */" % (", ".join(
            "0xFF" if t is None else "0x%02X" % (SAW_VRAM_BASE + t) for t in tl), m))
    L = ["/* Generated by tools/build_bg_tiles.py from levels/chr_data/game_art/bg_tiles.png - do not edit */",
         "#ifndef BG_LEVEL_TABLES_H", "#define BG_LEVEL_TABLES_H", "",
         "#define SAW_VRAM_BASE %d" % SAW_VRAM_BASE,
         "#define SAW_MT_COUNT %d" % len(SAW_METATILES), "",
         "// CGB saw metatiles: saw_mt_index[metatile] = row in saw_mt_tiles + 1 (0 = not a saw);",
         "// the 4 tiles are in VRAM bank 1 (0xFF = keep the sheet tile)",
         "static const uint8_t saw_mt_index[256] = {"]
    for r in range(0, 256, 16):
        L.append("    " + ", ".join(str(v) for v in idx[r:r + 16]) + ",")
    L += ["};", "static const uint8_t saw_mt_tiles[SAW_MT_COUNT][4] = {"] + saw_rows + ["};", "",
          "// Per level load lists: in bg_level_lists.c (their own bank: they are only read when a",
          "// level loads, through scratch_buf). Entry 2 * level is the CGB list, 2 * level + 1 the DMG one.",
          "#include <gbdk/platform.h>",
          "BANKREF_EXTERN(bg_level_lists)",
          "extern const uint8_t * const bg_level_lists[];",
          "extern const uint16_t bg_level_list_len[];",
          "#define BG_LEVEL_COUNT %d" % len(streams),
          "#define SAW_CENTER_MT %d" % SAW_CENTER_MT,
          "// Saw animation: frame f of the saw tiles is bg_extra_tiles tile saw_frame_first[f] + 0..SAW_TILES-1",
          "// (CGB streams the 3 frames from saw_anim_tiles.bin: SAW_TILES tiles of 16 bytes per frame)",
          "#define SAW_ANIM_FRAMES %d" % SAW_FRAMES,
          "#define SAW_ANIM_TILES %d" % SAW_TILES,
          "static const uint8_t saw_frame_first[SAW_ANIM_FRAMES] = { %s };" % ", ".join(
              str(first["SAWS_%d" % f]) for f in range(SAW_FRAMES)),
          "// DMG baked sheets (levels with mirror portals): the extra tiles outside the sheet"]
    for name in sheets:
        r = sheet_rest[name]
        L.append("static const uint8_t bg_sheet_rest_%s[] = { %s };" % (name, ", ".join(map(str, [len(r) // 3] + r))))
    rests = ["0"] + ["bg_sheet_rest_%s" % name for name in sheets]
    L += ["// BgLevelInfo.rest: n, n x (slot, count, first bg_extra_tiles tile)",
          "static const uint8_t * const bg_sheet_rests[] = { %s };" % ", ".join(rests),
          "", "#endif", ""]
    (ROOT / "src" / "graphics" / "bg_level_tables.h").write_text("\n".join(L), encoding="utf-8")

    C = ["/* Generated by tools/build_bg_tiles.py from levels/chr_data/game_art/bg_tiles.png - do not edit */",
         "#pragma bank 255", "#include <gbdk/platform.h>", "#include <stdint.h>", "",
         "BANKREF(bg_level_lists)", "",
         "// Per level load lists:",
         "//   n, n x (VRAM bank (bit 7: never mirrored), slot, count, first bg_extra_tiles tile)",
         "//   n, n x (slot, sheet tile)   sheet tiles moved to another slot (DMG)",
         "//   n, n x (slot, sheet tile)   fake spike tiles: the sheet tile, colour 3 -> 2 (DMG)",
         "//   n, n x (metatile, quarter, tile)"]
    for lv, name, cgb, dmg, _, _ in streams:
        C.append("static const uint8_t bg_cgb_%s[] = { %s };" % (name, ", ".join(map(str, cgb))))
        C.append("static const uint8_t bg_dmg_%s[] = { %s };" % (name, ", ".join(map(str, dmg))))
    C += ["", "const uint8_t * const bg_level_lists[] = {"]
    C += ["    bg_cgb_%s, bg_dmg_%s," % (st[1], st[1]) for st in streams]
    C += ["};", "const uint16_t bg_level_list_len[] = {"]
    C += ["    %d, %d," % (len(st[2]), len(st[3])) for st in streams]
    C += ["};", ""]
    (ROOT / "src" / "graphics" / "bg_level_lists.c").write_text("\n".join(C), encoding="utf-8")
    (ROOT / "include" / "bg_tiles.h").write_text("\n".join([
        "/* Generated by tools/build_bg_tiles.py - do not edit */",
        "#ifndef BG_TILES_H", "#define BG_TILES_H", "",
        "// Tiles in levels/chr_data/game_art/bg_base_tiles.bin (VRAM tiles 0..BG_BASE_TILE_COUNT-1)",
        "#define BG_BASE_TILE_COUNT %d" % len(section["BASE"]), "", "#endif", ""]), encoding="utf-8")
    print("bg_tiles.png: %d base tiles, %d extra tiles, %d levels" % (len(section["BASE"]), k, len(streams)))


if __name__ == "__main__":
    from keep_mtimes import keep_unchanged
    with keep_unchanged():
        main()
