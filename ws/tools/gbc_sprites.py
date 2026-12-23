"""What the GBC draws for each object, read from its sources (from the Game Gear version's gg_sprites.py).

The GG has no sprite flips and one sprite palette, so every (GB tile pair, CGB palette, flips) a
level can show is a baked GG tile pair of its own. Each level gets the set of the objects it has.
What each object shows is read from the GB sources (src/sprites/famidash_sprites.c metasprites
and decorations, src/plat/gb/gb_sp_draw.c's tile choices); the GB sprite VRAM in play is rebuilt
from the same data src/sprites/famidash_sprite_tiles.c loads.

A key: (VRAM bank, even tile, CGB palette, flip x, flip y): one 8x16 GB sprite as drawn.
The player is not here: its frames are copied to VRAM as it turns (the GB does the same), and with
its colours at GG entries 1..3 its GB pixels are its GG pixels (tools/gg_convert.py SPR_BASE).
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
S_FLIPX, S_FLIPY, S_BANK = 0x20, 0x40, 0x08


class Cpp:
    """Just enough of the C preprocessor for the sprite tables: #defines (with arguments), expansion"""
    def __init__(self):
        self.defs = {"S_FLIPX": ([], "0x20"), "S_FLIPY": ([], "0x40"), "S_BANK": ([], "0x08"),
                     "S_PALETTE": ([], "0x10"), "S_PRIORITY": ([], "0x80"), "S_PAL": (["n"], "(n)"),
                     "METASPR_ITEM": (["a", "b", "c", "d"], "MSI(a, b, c, d)"), "METASPR_TERM": ([], "")}

    def read(self, path):
        text = Path(path).read_text(errors="ignore")
        text = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
        text = re.sub(r'//[^\n]*', '', text)
        text = text.replace("\\\n", " ")
        for m in re.finditer(r'^\s*#define\s+(\w+)(\(([^)]*)\))?[ \t]*(.*)$', text, re.M):
            args = [a.strip() for a in m.group(3).split(",")] if m.group(2) else []
            if m.group(1) not in self.defs:
                self.defs[m.group(1)] = (args, m.group(4).strip())
        return re.sub(r'^\s*#.*$', '', text, flags=re.M)

    def expand(self, text, depth=0):
        assert depth < 30
        out, i = [], 0
        for m in re.finditer(r'[A-Za-z_]\w*', text):
            name = m.group(0)
            if m.start() < i or name not in self.defs:
                continue
            args, body = self.defs[name]
            out.append(text[i:m.start()])
            j = m.end()
            if args:
                k = j
                while k < len(text) and text[k] in " \t\n":
                    k += 1
                if k >= len(text) or text[k] != "(":
                    out.append(name)
                    i = j
                    continue
                level, start, vals = 0, k + 1, []
                for e in range(k, len(text)):
                    c = text[e]
                    if c == "(":
                        level += 1
                    elif c == ")":
                        level -= 1
                        if level == 0:
                            vals.append(text[start:e])
                            j = e + 1
                            break
                    elif c == "," and level == 1:
                        vals.append(text[start:e])
                        start = e + 1
                for a, v in zip(args, vals):
                    body = re.sub(r'\b%s\b' % re.escape(a), "(" + v.strip() + ")", body)
            out.append(self.expand(body, depth + 1))
            i = j
        out.append(text[i:])
        return "".join(out)

    def value(self, expr):
        e = self.expand(expr)
        e = re.sub(r'(\d)[uU]\b', r'\1', e).replace("/", "//")
        return eval(e, {"MSI": lambda *a: a})

    def initializer(self, text, decl):
        """the value of `decl ... = { ... };` in text: braces become lists"""
        a = text.index(decl)
        body = text[text.index("=", a) + 1:text.index("};", a) + 1]
        body = self.expand(body)
        body = re.sub(r'\[(\d+)\]\s*=\s*&?(\w+)', r'(\1, "\2")', body)      # designated: [n] = &name
        body = re.sub(r'(\d)[uU]\b', r'\1', body).replace("/", "//").replace("{", "[").replace("}", "]")
        body = re.sub(r'&(\w+)', r'"\1"', body)
        names = _Names()
        names["MSI"] = lambda *a: a
        return eval(body, {"__builtins__": {}}, names)


class _Names(dict):
    """names in an initializer (other tables) evaluate to their name"""
    def __missing__(self, k):
        return k


def gb_pixels(data, t):
    px = []
    for y in range(8):
        lo, hi = data[t * 16 + y * 2], data[t * 16 + y * 2 + 1]
        px += [((hi >> (7 - x)) & 1) << 1 | ((lo >> (7 - x)) & 1) for x in range(8)]
    return tuple(px)


BLANK = (0,) * 64


def gb_vram():
    """The CGB sprite VRAM in play: [bank][tile] = 64 pixels (0..3)"""
    vram = [[BLANK] * 256 for _ in range(2)]
    sheet = (ROOT / "levels" / "chr_data" / "game_art" / "sprite_tiles.bin").read_bytes()
    loads = (ROOT / "src" / "sprites" / "sprite_tile_tables.h").read_text()
    body = loads[loads.index("sprite_loads["):]
    for row in re.findall(r'\{\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+)\s*\}', body):
        cond, bank, first, n, lo, hi = map(int, row)
        if cond == 2:               # DMG only
            continue
        for k in range(n):
            vram[bank][first + k] = gb_pixels(sheet, (lo | hi << 8) + k)
    cpp = Cpp()
    coin_text = cpp.read(ROOT / "src" / "sprites" / "coin_tiles.h")
    coins = bytes(cpp.initializer(coin_text, "coin_tiles_cgb[]"))
    cpp.read(ROOT / "include" / "famidash_sprites.h")
    cb = cpp.value("COIN_TILE_BASE")
    for k in range(len(coins) // 16):
        vram[1][cb + k] = gb_pixels(coins, k)
    font_text = cpp.read(ROOT / "src" / "graphics" / "Font.c")
    font = bytes(cpp.initializer(font_text, "FontPusab[]"))
    # the % HUD (src/percent_hud.c): pair 90 + 2k, the glyph in the lower tile (digits 0..9, %)
    for k in range(11):
        vram[0][91 + 2 * k] = gb_pixels(font, (3 + k) if k < 10 else 1)
        vram[0][90 + 2 * k] = BLANK
    # "ATTEMPT N" (percent_hud.c att_font): bank 1 pairs 36 + 2k, the glyph in the upper tile
    for k, g in enumerate([13 + 0, 13 + 19, 13 + 4, 13 + 12, 13 + 15] + list(range(3, 13))):
        vram[1][36 + 2 * k] = gb_pixels(font, g)
        vram[1][37 + 2 * k] = BLANK
    return vram


class Sources:
    """What the GB draws for each object, read from its sources"""
    def __init__(self):
        cpp = self.cpp = Cpp()
        cpp.read(ROOT / "include" / "famidash_sprites.h")
        cpp.read(ROOT / "include" / "death_effect.h")
        fs = cpp.read(ROOT / "src" / "sprites" / "famidash_sprites.c")
        dr = cpp.read(ROOT / "src" / "sp_draw.c")
        self.base = cpp.value("FAMIDASH_SPRITE_TILE_BASE")
        self.meta = {}
        fsx = re.sub(r"\((\w+)\)\[", lambda m: m.group(1) + "[", cpp.expand(fs))     # (macro arguments come in brackets)
        for name in re.findall(r'const metasprite_t (\w+)\[\]\s*=', fsx):
            self.meta[name] = cpp.initializer(fsx, "const metasprite_t %s[]" % name)
        self.table = cpp.initializer(fs, "famidash_sprite_table[38]")
        self.deco = {}
        for name in re.findall(r'FamidashDeco (\w+) =', fs):
            self.deco[name] = cpp.initializer(fs, "FamidashDeco %s =" % name)
        self.deco_of = dict(cpp.initializer(fs, "famidash_deco_table[FAMIDASH_DECO_TABLE_SIZE]"))
        self.deco_sets = cpp.initializer(dr, "deco_tile_sets[6][DECO_SET]")
        self.anim_kind = cpp.initializer(dr, "cgb_anim_kind[38]")
        f = dr[dr.index("static uint8_t obj_anim_tiles"):]
        f = f[:f.index("\n}")]
        self.anim_x = {}
        for cases, v in re.findall(r'((?:case\s+\w+:\s*)+)return\s+(\d+);', f):
            for c in re.findall(r'case\s+(\w+):', cases):
                self.anim_x[cpp.value(c)] = int(v)
        self.obj = {n: cpp.value(n) for n in cpp.defs if n.startswith("OBJ_") and not cpp.defs[n][0]}
        self.mini_a, self.mini_b = cpp.value("MINI_PORTAL_TILE_A"), cpp.value("MINI_PORTAL_TILE_B")
        self.mirror = (cpp.value("MIRROR_PORTAL_ENTER_TILE"), cpp.value("MIRROR_PORTAL_EXIT_TILE"))
        self.coin_base = cpp.value("COIN_TILE_BASE")
        self.death = (cpp.value("DEATH_TILE_BASE"), cpp.value("DEATH_TILE_COUNT"))

    @staticmethod
    def key(tile, props):
        return (1 if props & S_BANK else 0, tile & 0xFE, props & 7, 1 if props & S_FLIPX else 0,
                1 if props & S_FLIPY else 0)

    def object_keys(self, obj):
        """the keys object id `obj` shows (not mirrored)"""
        O, keys = self.obj, set()
        if obj in (O["OBJ_COIN1"], O["OBJ_COIN2"], O["OBJ_COIN3"]):
            for p in range(11):
                for pal in (3, 7):            # 7: a coin already in the save (silver)
                    keys.add((1, self.coin_base + 2 * p, pal, 0, 0))
            return keys
        if obj in (O["OBJ_MINI_PORTAL"], O["OBJ_GROW_PORTAL"]):
            pal = 1 if obj == O["OBJ_GROW_PORTAL"] else 4
            for k, t in enumerate([self.mini_a, self.mini_b, self.mini_b + 2, self.mini_b + 4,
                                   self.mini_b + 6, self.mini_a, self.mini_b]):
                keys.add((0, t, pal, 0, 1 if k >= 5 else 0))
            return keys
        if obj in (O["OBJ_MIRROR_PORTAL"], O["OBJ_MIRROR_EXIT"]):
            first = self.base + self.mirror[0 if obj == O["OBJ_MIRROR_PORTAL"] else 1]
            for k in range(4):
                keys |= {(0, first + 2 * k, 6, 0, 0), (0, first + 2 * k, 6, 0, 1), (0, first + 8 + 2 * k, 6, 0, 0)}
            return keys
        if obj < 38:
            name = self.table[obj]
            if not name:
                return keys
            items = self.meta[name]
            for dy, dx, t, props in items:
                keys.add(self.key(self.base + t, props))
            if self.anim_kind[obj]:
                ax = self.anim_x[obj]
                tiles = [(0, self.base + items[0][2]), (0, self.base + items[1][2]), (1, ax), (1, ax + 2)]
                for bank, t in tiles:
                    for props in (items[0][3], items[1][3]):
                        keys.add(self.key(t, (props & ~S_BANK) | (S_BANK if bank else 0)))
            if obj in (O["OBJ_ORB_YELLOW"], O["OBJ_ORB_BLUE"], O["OBJ_ORB_PINK"]):
                keys |= {(1, 126, 7, 0, 0), (1, 126, 7, 1, 0)}     # the orb ring (LEVEL_ORB_RINGS)
            return keys
        name = self.deco_of.get(obj)
        if name:
            count, width, xs, ys, tiles, props = self.deco[name]
            for k in range(count):
                for s in self.deco_sets:
                    keys.add(self.key(s[tiles[k] // 2], props[k] | S_BANK))
        return keys

    def always_keys(self):
        """what every level keeps loaded: death effect, % HUD (a collected coin flying up stays
        near its coin: streamed with it; the ATTEMPT text near the start: attempt_keys)"""
        keys = {(0, self.death[0] + 2 * k, 0, 0, 0) for k in range(self.death[1] // 2)}
        keys |= {(0, 90 + 2 * k, 7, 0, 0) for k in range(11)}
        return keys

    @staticmethod
    def attempt_keys():
        """the ATTEMPT N glyphs (percent_hud.c): shown at the level start, streamed like an object
        there (it scrolls away with the screen within ~200 px). PHASE 7: a practice checkpoint
        restart shows them elsewhere"""
        return {(1, 36 + 2 * k, 7, 0, 0) for k in range(15)}


def level_objects(name):
    """the object ids of a level's object list (src/sprites/<level>_sprites.c, not the DMG one)"""
    t = (ROOT / "src" / "sprites" / ("%s_sprites.c" % name)).read_text()
    t = t.split("_sp_dmg")[0]
    return sorted({int(m) for m in re.findall(r'\{\s*\d+,\s*\d+,\s*(\d+)\s*\}', t)})


def pair_pixels(vram, key):
    """the 16 rows of 8 pixels a key shows (flips applied)"""
    bank, t, pal, fx, fy = key
    rows = [vram[bank][t][y * 8:y * 8 + 8] for y in range(8)] + [vram[bank][t + 1][y * 8:y * 8 + 8] for y in range(8)]
    if fy:
        rows = rows[::-1]
    if fx:
        rows = [r[::-1] for r in rows]
    return rows


def level_object_list(name):
    """[(x, y, object id)] of a level (not the DMG list), in order"""
    t = (ROOT / "src" / "sprites" / ("%s_sprites.c" % name)).read_text().split("_sp_dmg")[0]
    return [tuple(map(int, m)) for m in re.findall(r'\{\s*(\d+),\s*(\d+),\s*(\d+)\s*\}', t)]


# The sprite stream. An object is drawn while its x is in [camera - 56, camera + 136]
# (gb_sp_draw.c: dist_x outside 137..199 / 207); its pairs must be in VRAM from LEAD px before that.
# Records by camera column (camera x / 16): before the game draws a frame in column c, the pairs
# of every object in that window are in their slots.
DRAW_BACK, DRAW_AHEAD, LEAD = 56, 136, 16


class SpriteStream:
    """One level's sprites: the pairs it shows (baked), the keys that show them, which pairs are
    loaded where as the camera moves. Slots 0..len(fixed)-1: the pairs every level shows (loaded
    at the start); the others stream (records)."""
    def __init__(self, name, src, vram, spr_index, slots):
        self.name = name
        objs = level_object_list(name)
        O = src.obj
        coins = {O["OBJ_COIN1"], O["OBJ_COIN2"], O["OBJ_COIN3"]}
        # mirror mode by x: from a mirror portal to the exit (the player only goes forward)
        flips = sorted((x, o == O["OBJ_MIRROR_PORTAL"]) for x, y, o in objs
                       if o in (O["OBJ_MIRROR_PORTAL"], O["OBJ_MIRROR_EXIT"]))

        def mirrored(x):
            m = False
            for fx, on in flips:
                if fx <= x:
                    m = on
            return m
        self.pairs, self.keys = [], {}          # baked pair data; key -> pair
        index = {}

        def pair_of(key):
            if key not in self.keys:
                rows = pair_pixels(vram, key)
                px = [spr_index(key[2], v) for r in rows for v in r]
                data = gg_tile4(px[:64]) + gg_tile4(px[64:])
                if data not in index:
                    index[data] = len(self.pairs)
                    self.pairs.append(data)
                self.keys[key] = index[data]
            return self.keys[key]
        self.fixed = sorted({pair_of(k) for k in src.always_keys()})
        placed = []                              # (x, pairs of the object)
        att = {pair_of(k) for k in src.attempt_keys()}
        placed += [(x, att) for x in range(0, 208, 48)]
        for x, y, o in objs:
            if o >= 128 or o == O["OBJ_LEVEL_END"]:
                continue
            ks = src.object_keys(o)
            if mirrored(x) and o not in coins:
                ks = {(b, t, p, fx ^ 1, fy) for b, t, p, fx, fy in ks}
            if ks:
                placed.append((x, {pair_of(k) for k in ks}))
        cols = (max([x for x, _ in placed], default=0) + DRAW_BACK) // 16 + 2
        self.need = []
        for c in range(cols):
            lo, hi = c * 16 - DRAW_BACK - 16, c * 16 + 16 + DRAW_AHEAD + LEAD
            self.need.append(set().union(*[p for x, p in placed if lo <= x <= hi]) - set(self.fixed))
        # exactly as many slots as pairs are ever needed at once: the VRAM layout reserves that
        # many (gg_convert.py vram_layout). With more, freed slots that keep their pairs pushed new
        # pairs into slots past it (Xstep: over the parallax tiles)
        self.allocate(min(slots, max([len(n) for n in self.need], default=0)))

    def allocate(self, slots):
        """records[c]: [(slot, pair)] to load when the camera reaches column c (slots counted after
        the fixed ones). A pair keeps its slot while it is needed; a freed slot keeps its pair until
        it is taken (the oldest freed first), so a pair needed again soon is often still there."""
        free = list(range(slots))               # empty first, then freed in order
        slot_of, holder = {}, {}
        self.records, self.peak = [], 0
        live = set()
        for c, need in enumerate(self.need):
            for p in sorted(live - need):
                free.append(slot_of[p])
            rec = []
            for p in sorted(need - live):
                if p in slot_of and slot_of[p] in free and holder.get(slot_of[p]) == p:
                    free.remove(slot_of[p])     # still there
                    continue
                if not free:
                    raise SystemExit("%s: sprites: more than %d pairs near the screen at column %d"
                                     % (self.name, slots, c))
                s = free.pop(0)
                if s in holder:
                    slot_of.pop(holder[s], None)
                holder[s] = p
                slot_of[p] = s
                rec.append((s, p))
            live = set(need)
            self.peak = max(self.peak, len(need))
            self.records.append(rec)
        assert all(s < max(self.peak, 1) for rec in self.records for s, _ in rec), self.name

    def record_bytes(self):
        """the columns with records: column (16 bits), n, n x (slot, pair (16 bits)); then 0xFFFF"""
        out = bytearray()
        for c, rec in enumerate(self.records):
            if rec:
                out += bytes([c & 0xFF, c >> 8, len(rec)])
                out += bytes(v for s, p in rec for v in (s, p & 0xFF, p >> 8))
        return bytes(out + bytes([255, 255]))

    def key_bytes(self):
        """The keys by GB tile pair, for src/plat/gg/gg_spr.c: an index of 257 16-bit entries
        (entry (bank << 7) | (tile >> 1): the pair's first row; entry 256: the number of rows),
        then the rows: (attributes, pair (16 bits)); attributes as the CGB's: palette (bits 0..2),
        VRAM bank (0x08), flip x (0x20), flip y (0x40)"""
        rows = sorted(((b << 7) | (t >> 1), p | (b << 3) | (fx << 5) | (fy << 6), pair)
                      for (b, t, p, fx, fy), pair in self.keys.items())
        index, k = [], 0
        for e in range(257):
            while k < len(rows) and rows[k][0] < e:
                k += 1
            index.append(k)
        return bytes(v for i in index for v in (i & 0xFF, i >> 8)) + bytes(
            v for _, a, pr in rows for v in (a, pr & 0xFF, pr >> 8))


def gg_tile4(px):
    """64 pixels (0..15) -> a GG tile: per row 4 bytes, bit planes 0..3"""
    out = bytearray()
    for y in range(8):
        planes = [0, 0, 0, 0]
        for x in range(8):
            v = px[y * 8 + x]
            for b in range(4):
                planes[b] |= ((v >> b) & 1) << (7 - x)
        out += bytes(planes)
    return bytes(out)
