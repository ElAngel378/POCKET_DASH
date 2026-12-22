"""Background tile streaming (phase 1 of the 1.6 work): each level's own tiles, loaded into VRAM
column by column as the level scrolls.

A level's pool is the tiles its metatiles show (per platform: CGB / DMG art, the level's Famidash
tile sets, DMG fake spikes). Each map column gets records "pool tile T into BG slot S"; the game
applies a column's records before it draws the column: it uploads T and points every metatile
quarter showing T at S. A tile keeps its slot while a column of the 16-column VRAM ring uses it,
so a slot only changes hands when the last column using its tile has left the ring.

Not streamed (handled as before): the transparent tile 12 (CGB: the parallax shows there), the
saws (CGB: VRAM bank 1; DMG: their own slots, see build_bg_tiles.py), CGB's ground look metatiles
(drawn with the ground strip tiles).
"""
import os
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import build_bg_tiles as BG
import gd_objects as GO

OBJECT_ART = ROOT / "levels" / "chr_data" / "objects" / "art"
RING = 16              # map columns in the VRAM ring (mt_renderer.c)
TRANSPARENT = 12       # sheet tile: empty (CGB: the parallax)
SPIN_FRAMES = 3
SPIN_CHUNK = 12        # tiles of a block, of a list's blocks at most (bg_stream.c bg_stream_spin): 4 lines, or a VBlank's copy
SPIN_GROUP = 6         # copies in a list at most (a VBlank's: bg_spin_list)
SPIN_OVER = 12         # tiles a column may bring (see PER_COLUMN) where objects turn: more, and fewer of them do
SPIN_TWICE = 0.4       # how much of the spinning tiles' art may be in the ROM twice (fewer, longer copies)
SPIN_GONE = 2          # columns at the ring's end that are off the screen already
SPIN_NEAR = (1, 1)     # tiles share a block when their first and last columns are at most this far apart
SPIN_LEAD = 0          # columns a block's slots are its own before its first column (its tiles come within a few frames)
MAIN_PART = 8192       # a level with more records than a bank: each platform's first bytes in the shared bank
PER_COLUMN = {1: 4, 0: 4}     # records a column may take in play: CGB, DMG (bg_stream_feed: 4 and 2 tiles a
                              # frame; a column takes 3 frames at the top speed. DMG 2 left runs of
                              # heavy columns at their own column: 25 tiles at once, the game waited)
BLACK_FILL_SLOT = 26
CGB_GROUND_LOOK = {1, 2, 5, 6, 136, 137}   # mt_renderer.c gnd_look_tab
# CGB VRAM bank 1 tiles 116..159 (no sprite or fixed tile uses them in play): more slots for a part
# of a level that needs more tiles than bank 0 has. Internally 256 + tile (unique slot ids)
BANK1_SLOTS = [256 + t for t in range(116, 160)]
# ...and the saws' tiles 64..115 in a level without saws (build_bg_tiles.py loads none there)
BANK1_SAW_SLOTS = [256 + t for t in range(64, 116)]
BANK1_PAL = 0x08       # the attribute's VRAM bank bit, in the palette byte of a look there


def flipped(px):
    return tuple(v for y in range(8) for v in reversed(px[y * 8:y * 8 + 8]))


class Art:
    """The tile pixels of bg_tiles.png, by section"""
    def __init__(self):
        tiles = BG.read_png()
        self.sec = {n: [tuple(v for r in t for v in r) for t in tiles[row * 16: row * 16 + c]]
                    for n, row, c in BG.SECTIONS}
        import re
        src = (ROOT / "include" / "famidash_metatiles_dmg.c").read_text()
        a = src.index("const uint8_t metatiles[FAMIDASH_NUM_METATILES][4]")
        self.mt = [list(map(int, m)) for m in re.findall(r'\{ (\d+), (\d+), (\d+), (\d+) \}', src[a:src.index("};", a)])]


# CGB art of its own (DMG keeps the sheet's). Famidash's small spikes on background spikes: palette 1
# (sky, player's colour, black, outline), the only one with both the decoration's colour and white.
# 15: 14 mirrored, 20: 19 upside down; 19's upper half is the sheet's, recoloured
_SPIKE_BG_LEFT = """
33..1111........
3.3...1111......
3.3111111111....
3.23..1111......
3.231111........
3..23..111......
3.2231111111....
3..223.1111111..
3.22311111111111
3..23..1111111..
3.2311111111....
3.3....111......
3.3111111111....
33.....111......
33..1111........
3...............
""".split()
_SPIKE_BG_UP = """
.111111111111111
.11111.1.1.1.1.1
.1.1.1.131.1.1.1
11.1.1322231.1.1
...132222223.1..
..332.2.2.2.33..
.3..2...2...2.3.
3333333333333333
""".split()


def cgb_art(m, sheet):
    """The 4 quarters of metatile m on CGB, from the sheet's (None: empty, stays so)"""
    def recolour(px, to):
        return px and tuple(to[v] for v in px)

    def drawn(rows):
        assert all(len(r) == 16 for r in rows)
        return [tuple(".123".index(rows[y + i][x + j]) for i in range(8) for j in range(8))
                for y in range(0, len(rows), 8) for x in (0, 8)]
    if m in (14, 15):
        return drawn([r if m == 14 else r[::-1] for r in _SPIKE_BG_LEFT])
    if m == 19:
        return [recolour(px, (0, 2, 2, 1)) for px in sheet[:2]] + drawn(_SPIKE_BG_UP)
    if m == 20:
        return drawn(_SPIKE_BG_UP[::-1]) + [recolour(px, (0, 2, 2, 1)) for px in sheet[2:]]
    if m in BG.FAKE_SPIKE_MTS:      # all black, in palette 0 (no palette of their own)
        return [recolour(px, (0, 1, 2, 2)) for px in sheet]
    if m == 7:      # the fake block, in the ground's palette 4 (outline, ground, two darker ones)
        return [recolour(px, (3, 2, 1, 0)) for px in sheet]
    return sheet


_dmg_restyled = {}      # (metatile, variant) -> {quarter: the object there} of GO.DMG_SOLID / DMG_FLAT


def dmg_restyle(m, variant, q, px):
    """A Famidash metatile's DMG quarter: its pit spikes solid, its decoration light grey (gd_objects.py)"""
    if not _dmg_restyled:
        import level_objects as LO
        for k, parts in GO.FAMIDASH.items():
            _dmg_restyled[k] = {cq[0] + 2 * cq[1]: parts[i][0] for cq, (i, _) in LO.parts_quarters(parts).items()}
    key = _dmg_restyled.get((m, variant), _dmg_restyled.get((m, None), {})).get(q)
    if key in GO.DMG_SOLID:
        return tuple(3 if v == 2 else v for v in px)
    return GO.dmg_flat(px) if key in GO.DMG_FLAT else px


def quarters(art, name, m, cgb, big_saw, sets=None):
    """The 4 quarters of metatile m in this level: None (not streamed: transparent, saw, ground
    look) or the tile's pixels. sets: the Famidash variant art (blocks, spikes)"""
    blocks, spikes = sets if sets is not None else (None, None)
    out = []
    for q in range(4):
        saw = BG.SAW_METATILES.get(m, (None,) * 4)[q]
        if m == BG.SAW_CENTER_MT and not big_saw:
            saw = None
        if saw is not None or (cgb and m in CGB_GROUND_LOOK):
            out.append(None)
            continue
        if spikes == "B" and any(o[:2] == (m, q) for o in BG.SPIKES_B_OVERRIDES):
            out.append(art.sec["SPIKES_B_CGB"][[o for o in BG.SPIKES_B_OVERRIDES if o[:2] == (m, q)][0][2]])
            continue
        if spikes != "B" and any(o[:2] == (m, q) for o in BG.SPIKES_A_OVERRIDES):
            out.append(art.sec["SPIKES_A_EXTRA"][[o for o in BG.SPIKES_A_OVERRIDES if o[:2] == (m, q)][0][2]])
            continue
        t = art.mt[m][q]
        if t == TRANSPARENT:
            out.append(None)
            continue
        if blocks == "B" and t in BG.BLOCKS_B_SLOTS:
            px = art.sec["BLOCKS_B_CGB" if cgb else "BLOCKS_B_DMG"][BG.BLOCKS_B_SLOTS.index(t)]
        elif blocks == "B" and t in BG.BLOCKS_B2_SLOTS:
            px = art.sec["BLOCKS_B2_CGB" if cgb else "BLOCKS_B2_DMG"][BG.BLOCKS_B2_SLOTS.index(t)]
        elif spikes == "B" and t in BG.SPIKES_B_SLOTS:
            px = art.sec["SPIKES_B_CGB"][BG.SPIKES_B_SLOTS.index(t)]
        elif spikes == "C" and t in BG.SPIKES_C_SLOTS:
            px = art.sec["SPIKES_C"][BG.SPIKES_C_SLOTS.index(t)]
        elif cgb and t == BLACK_FILL_SLOT:
            px = art.sec["BLACK_FILL"][0]
        else:
            px = art.sec["BASE"][t]
        if not cgb and m in BG.FAKE_SPIKE_MTS:
            # DMG fake spikes (CGB: palette 5): hollow, a checkered outline of colours 3 and 2: dark on the
            # normal theme, on a black background white and black dots, weaker than the real spikes' white
            px = tuple((2 if (i % 8 + i // 8) & 1 else 3) if v == 3 else 0 for i, v in enumerate(px))
        if not cgb:
            px = dmg_restyle(m, "NS" if m == BG.SAW_CENTER_MT else blocks, q, px)
        out.append(px)
    return cgb_art(m, out) if cgb else out


# Famidash's saws (tools/gd_objects.py; tools/compose.py Composer.saws)
SAW_KEYS = ({"gd88", "gd89", "gd98"} | {"fd_big_saw_" + p for p in ("tl", "tm", "tr", "ml", "m", "mr", "bl", "bm", "br")})


class NoRoom(SystemExit):
    """More tiles than slots at a column"""
    def __init__(self, text, column):
        super().__init__(text)
        self.column = column


class Stream:
    """One level on one platform: pool, slots, records"""
    def __init__(self, art, name, grid, cgb, slots, novel=None, bank1=BANK1_SLOTS):
        """novel: the level's own metatiles (tools/compose.py): id -> {"cgb": 4 quarters, "dmg": ...}"""
        self.name, self.cgb = name, cgb
        self.stripes = {}       # pool tile -> its STRIPE_BIT | STRIPE_C2 bits (write)
        self.smask = {}         # pool tile -> its pixels that get stripes (64 bits; write)
        self.b1slots = list(bank1)
        self.own = sorted(novel or {})
        big_saw = any(m in BG.BIG_SAW_PARTS and m not in (novel or {}) for col in grid for m in col)
        novel = novel or {}
        # An id with "dmg_at" [[first column, quarters], ...] (tools/compose.py: the cells with the
        # DMG's painted objects) looks different from each of those columns on. Here it is one
        # metatile (id, n) per look; its quarters are pointed at their tiles where a column shows it
        # (self.repoint), not by the tiles' records.
        # CGB: "cgb_at" the same way (a level with more cells than ids: they share ids, compose.py "wide")
        tag = "cgb_at" if cgb else "dmg_at"
        self.at = {m: novel[m][tag] for m in novel if novel[m].get(tag)}

        def shown(m, x):
            if m not in self.at:
                return m
            return (m, max(i for i, (first, _) in enumerate(self.at[m]) if first <= x or not i))
        real = grid
        grid = self.grid = [[shown(m, x) for m in col] for x, col in enumerate(real)]
        used = sorted({m for col in grid for m in col}, key=lambda v: v if isinstance(v, tuple) else (v, -1))
        def quarter_of(q):
            if not q:
                return None
            return tuple(tuple(f) for f in q) if len(q) == SPIN_FRAMES else tuple(q)
        self.mq = {m: [quarter_of(q) for q in self.at[m[0]][m[1]][1]] if isinstance(m, tuple)
                   else [quarter_of(q) for q in novel[m]["cgb" if cgb else "dmg"]] if m in novel
                   else quarters(art, name, m, cgb, big_saw) for m in used}
        # The tiles that change as objects spin have slots of their own for as long as they are shown
        # (plan_spin). Where that leaves too few slots for the other tiles, or brings more of them in
        # a column than the game loads in time, fewer objects turn there: room[c]
        all_mq, self.slots = self.mq, slots
        self.blocks, self.groups, self.still_at = [], [], []
        room = [len(slots) if cgb else 0] * len(grid)
        while True:
            self.mq = dict(all_mq)
            moving = self.plan_spin(real, novel, room) if cgb else set()
            # (a still quarter with nothing in its frame 0: empty, the parallax shows, not a tile of sky)
            for m in used:
                self.mq[m] = [(px[0] if any(px[0]) else None) if px is not None and len(px) == SPIN_FRAMES
                              and px not in moving else px for px in self.mq[m]]
            bad, error = [], None
            try:
                self.fit(grid, used, novel, moving)
                bad = [c for c in self.over if self.loads(c) > SPIN_OVER] if moving else []
            except NoRoom as e:
                bad, error = [e.column], e
            less = False
            for c in bad:
                near = range(max(0, c - RING - SPIN_LEAD), min(len(grid), c + RING))
                most = max((self.spun[k] for k in near), default=0) if cgb else 0
                if not most and error and cgb:
                    # nothing turns there: the tiles shown for long need slots no block ever has
                    near, most = range(len(grid)), max(self.spun)
                if most:
                    less = True
                    for k in near:
                        room[k] = min(room[k], max(most - 4, 0))
            if not less:
                if error:
                    raise error
                break
        if cgb and self.turn[1]:
            print("  %s: %d of %d spinning objects turn (%d blocks of tiles)"
                  % ((name,) + self.turn + (len(self.blocks),)))
            print("    " + ", ".join("%s %s" % kv for kv in self.turn_keys.items()))
        if self.b1:
            print("  %s (CGB): %d looks in VRAM bank 1" % (name, len(self.b1)))
        for x in self.over:
            print("  %s (%s): column %d brings more than %d tiles" % (name, "CGB" if cgb else "DMG", x, PER_COLUMN[cgb]))
        index, key = self.index, self.key
        # repoint[c]: [(slot, id, quarter)] after column c's records: the quarters of the looks column
        # c shows that are not at their tiles yet (another look of the id was shown, or the tile
        # came back in another slot)
        # CGB: an id with "pal_at" [[first column, palette], ...] changes palette (bm_info) where
        # a column shows another of its looks: pal_rec[c] = [(id, palette)]
        self.pal_rec = [[] for _ in grid]
        pal_at = {m: novel[m]["pal_at"] for m in novel if cgb and novel[m].get("pal_at")}
        b1_ids = {v[0] for v in self.b1 if isinstance(v, tuple)}
        changing = set(pal_at) | b1_ids

        def pal_of(m, c):
            v = novel[m]["pal"]
            if m in pal_at:
                v = pal_at[m][max(i for i, (first, _) in enumerate(pal_at[m]) if first <= c or not i)][1]
            if shown(m, c) in self.b1:
                v |= MIXED_BANK1 if v & MIXED else BANK1_PAL
            return v
        # the ids' palettes at the start (the level's palette table, build_bg_tiles.py)
        # (an id with several palettes: its first one, the records set the others)
        self.pal_start = {m: pal_of(m, 0) for m in novel} if cgb else {}
        pal_now = {m: self.pal_start[m] for m in changing}
        for c, col in enumerate(real if changing else []):
            for m in sorted(set(col) & changing):
                v = pal_of(m, c)
                if pal_now[m] != v:
                    pal_now[m] = v
                    self.pal_rec[c].append((m, v))
        # the level's list of palettes per quarter, and the palette bytes in the game
        self.mixed = sorted({v for v in [*self.pal_start.values(), *(v for rec in self.pal_rec for _, v in rec)] if v & MIXED})
        assert len(self.mixed) <= MIXED_MAX, "%s: %d different palettes per quarter" % (name, len(self.mixed))
        byte = {v: 0x81 | i << 1 for i, v in enumerate(self.mixed)}
        self.pal_start = {m: byte.get(v, v) for m, v in self.pal_start.items()}
        self.pal_rec = [[(m, byte.get(v, v)) for m, v in rec] for rec in self.pal_rec]
        self.repoint = [[] for _ in grid]
        slot_of, at = {}, {}
        for c, col in enumerate(grid if self.at else []):
            for t, sl in self.records[c]:
                slot_of[t] = sl
            for v in sorted(v for v in set(col) if isinstance(v, tuple)):
                for q, px in enumerate(self.mq[v]):
                    want = TRANSPARENT if px is None else slot_of[index[key(v, px)]]
                    if at.get((v[0], q)) != want:
                        at[(v[0], q)] = want
                        self.repoint[c].append((want, v[0], q))

    def fit(self, grid, used, novel, moving):
        """The pool, the slots and the records (build_pool), with some looks in VRAM bank 1 if needed"""
        # CGB: when a part of the level needs more tiles than the bank 0 slots, some looks go to
        # VRAM bank 1 (BANK1_SLOTS), whole: the bank is the cell's attribute, from its palette byte
        # (+ BANK1_PAL; mt_renderer.c bm_info; with a palette per quarter MIXED_BANK1). Only cells of the level's own: no saws, spinning tiles, fading or ground looks
        # A part whose bank 0 slots free just in time brings more tiles in a column than the game
        # uploads in a frame (PER_COLUMN, item 6 of 2026-11-18): then more looks go to bank 1 (fewer
        # bank 0 tiles there, so they load earlier): bank 0 counted 4, 8, ... slots smaller
        best, error, tried = None, None, []
        for margin in range(0, 41, 4):
            self.b1 = set()
            if self.cgb and novel:
                self.b1 = self.bank1_looks(grid, used, novel, moving, margin)
            if self.b1 in tried:
                continue
            tried.append(self.b1)
            ok = False
            try:
                self.build_pool(used, moving)
                ok = True
            except NoRoom as e:
                error = e if error is None or e.column > error.column else error    # (the one that got the furthest)
            if not ok:
                continue
            if best is None or len(self.over) < len(best[1]):
                best = (self.b1, self.over)
            if not self.over or not (self.cgb and novel):
                break
        if best is None:
            raise error
        if self.b1 != best[0]:
            self.b1 = best[0]
            self.build_pool(used, moving)

    def plan_spin(self, real, novel, room):
        """The tiles that spin (CGB; their frames), and self.groups: {"tiles", "a", "b"}, up to
        SPIN_CHUNK tiles that get slots next to each other while columns a..b need them (allocate). The game copies a
        block's next frame in one go (the frames lie next to each other in the ROM too).
        An object turns whole or not at all (a wheel half turning looks broken): where a part of the
        level needs more tiles than its `room` (per column), objects there stand still, the ones that free the most
        tiles for their size first, and with them those near them that share their tiles (a tile
        turns or not for as long as the ring shows it: its next time in the level it may differ;
        self.still_at: column -> the ones standing still there). Famidash's saws
        (SAW_KEYS) alone can turn in part: their free cells spin anyway, with the shared saw tiles."""
        self.blocks = []
        w, span = len(real), RING + SPIN_LEAD
        cells = {}                      # object key -> {(x, y): its moving tiles there}
        at_col = [set() for _ in real]  # column -> the moving tiles it shows: (tile, its time n)
        time = {}                       # tile -> (its last column, n)
        for x, col in enumerate(real):
            for y, m in enumerate(col):
                if not (m in novel and novel[m].get("spin")):
                    continue
                px, at_q = set(), {}
                for q, p in enumerate(self.mq[self.grid[x][y]]):
                    if p is not None and len(p) == SPIN_FRAMES:
                        last, n = time.get(p, (x, 0))
                        time[p] = (x, n + (x - last > span + sum(SPIN_NEAR)))    # (its block may last a little longer)
                        px.add((p, time[p][1]))
                        at_q[str(q)] = (p, time[p][1])
                at_col[x] |= px
                for k in novel[m]["spin"] if px else ():
                    key, q = k.split(":")           # (tools/compose.py spin_keys)
                    if q in at_q:
                        cells.setdefault(key, {}).setdefault((x, y), set()).add(at_q[q])
        items = []                      # [saw?, cells, tiles]: the objects (those that touch together)
        for key, left in cells.items():
            left = dict(left)
            while left:
                todo, size, tiles = [next(iter(left))], 0, set()
                while todo:
                    x, y = todo.pop()
                    px = left.pop((x, y), None)
                    if px is None:
                        continue
                    size += 1
                    tiles |= px
                    todo += [(x + i, y + j) for i in (-1, 0, 1) for j in (-1, 0, 1) if (x + i, y + j) in left]
                items.append((key in SAW_KEYS, size, tiles, key))
        total = len(items)
        users = {}
        for i, it in enumerate(items):
            for t in it[2]:
                users.setdefault(t, set()).add(i)
        on = set(range(total))

        def drop(i):
            """the objects that stop with object i"""
            out, todo = set(), [i]
            while todo:
                k = todo.pop()
                if k in out:
                    continue
                out.add(k)
                if not items[k][0]:
                    todo += [u for t in items[k][2] for u in users[t] if u in on]
            return out

        def still(window):
            """Stops the objects that free the most of the tiles `window` for their size"""
            best = None
            for i in {u for t in window for u in users[t] if u in on}:
                off = drop(i)
                free = sum(1 for t in window if not (users[t] & on) - off)
                if free:
                    score = (free / sum(items[k][1] for k in off), -i)
                    if best is None or score > best[0]:
                        best = (score, off)
            if best is None:        # every tile has several saws: all those of the one with the fewest
                t = min((t for t in window if users[t] & on), key=lambda t: (len(users[t] & on), min(users[t] & on)))
                best = (0, set().union(*(drop(i) for i in users[t] & on)))
            on.difference_update(best[1])

        while True:
            moving = {t for i in on for t in items[i][2]}
            shown_at = [c & moving for c in at_col]
            windows = [set().union(*shown_at[c:c + span]) for c in range(w)]
            worst = max(range(w), key=lambda c: len(windows[c]) - min(room[c:c + span]))
            if len(windows[worst]) > min(room[worst:worst + span]):
                still(windows[worst])
                continue
            break
        self.group_spans(shown_at)
        self.turn = (len(on), total)
        self.turn_keys = {k: "%d/%d" % (sum(items[i][3] == k for i in on), sum(it[3] == k for it in items)) for k in cells}
        self.spun = [len(t) for t in windows]
        names = {t[0] for t in moving}         # (one that never turns: an ordinary tile)
        self.still_at = [{t[0] for t in c - moving} & names for c in at_col]
        return names

    def group_spans(self, shown_at):
        """Fills self.groups: the tiles that come and go together"""
        uses = {}
        for c, tiles in enumerate(shown_at):
            for t in tiles:
                uses.setdefault(t, []).append(c)
        spans = sorted((cs[0], cs[-1], t) for t, cs in uses.items())
        self.groups = []
        while spans:
            a, b, _ = spans[0]
            group = [sp for sp in spans if sp[0] - a <= SPIN_NEAR[0] and abs(sp[1] - b) <= SPIN_NEAR[1]][:SPIN_CHUNK]
            spans = [sp for sp in spans if sp not in group]
            self.groups.append({"tiles": [sp[2][0] for sp in group], "a": a, "b": max(sp[1] for sp in group)})
        self.art_strip()

    def art_strip(self):
        """self.strip: the spinning tiles as they lie in the ROM, frame by frame: a copy takes some next to
        each other. Each once, the groups shown most often whole; then the groups that need the most
        copies again as a whole, up to SPIN_TWICE of the strip more. Orders the groups' tiles by it"""
        often = {}
        for g in self.groups:
            k = tuple(sorted(g["tiles"]))
            often[k] = often.get(k, 0) + 1
        self.strip = []
        for k in sorted(often, key=lambda k: (-often[k], -len(k), k)):
            self.strip += [px for px in k if px not in set(self.strip)]
        most = int(len(self.strip) * (1 + SPIN_TWICE))
        cover = {k: self.cover(k) for k in often}
        while True:
            gain = {k: often[k] * (len(cover[k]) - 1) / len(k) for k in often
                    if len(cover[k]) > 1 and len(self.strip) + len(k) <= most}
            if not gain:
                break
            k = max(gain, key=lambda k: (gain[k], k))
            self.strip += k
            now = set(k)
            for o in often:
                if now & set(o) and len(cover[o]) > 1:
                    cover[o] = self.cover(o)
        assert len(self.strip) <= 1024, "%s: %d spinning tiles" % (self.name, len(self.strip))
        for g in self.groups:
            g["tiles"] = [px for run in cover[tuple(sorted(g["tiles"]))] for px in run]

    def cover(self, tiles):
        """These tiles in as few runs of the strip as a greedy choice finds"""
        left, out = set(tiles), []
        while left:
            best, i = [], 0
            while i < len(self.strip):
                run = []
                while i < len(self.strip) and self.strip[i] in left and self.strip[i] not in run:
                    run.append(self.strip[i])
                    i += 1
                if len(run) > len(best):
                    best = run
                i += not run
            out.append(best)
            left -= set(best)
        return out

    def runs(self, tiles):
        """[(first tile in the strip, number)] of a block's tiles, in their order"""
        out, i = [], 0
        while i < len(tiles):
            n, at = 0, 0
            for k in (k for k, px in enumerate(self.strip) if px == tiles[i]):
                m = 1
                while i + m < len(tiles) and k + m < len(self.strip) and self.strip[k + m] == tiles[i + m]:
                    m += 1
                if m > n:
                    n, at = m, k
            out.append((at, n))
            i += n
        return out

    def spinning(self, t, s, c):
        """Is column c's record a spinning tile's (it may stand still elsewhere, in the same slot)? Its block's copies bring the tile, the record only points cells at it"""
        return any(s == sl and a <= c <= e for a, e, sl in self.span_slot.get(t, ()))

    def loads(self, c):
        """The tiles column c's records bring"""
        return sum(not self.spinning(t, s, c) for t, s in self.records[c])

    def spin_segments(self):
        """[(first column, [blocks turning from there on])]: a block turns from its first record (or
        just before its first column) until its last column has left the ring, or from SPIN_GONE columns
        before that on when another one starts there (it is off the screen: fewer stretches)"""
        recs = {}
        for c, rec in enumerate(self.records):
            for t, s in rec:
                recs.setdefault((t, s), []).append(c)
        n = len(self.records)
        for b in self.blocks:
            first = max(b["a"] - SPIN_LEAD, 0)
            own = [c for i, px in enumerate(b["tiles"]) for c in recs.get((self.index[px], b["slot"] + i), ())
                   if first <= c <= b["a"]]
            b["on"], b["off"] = min(own, default=first), b["b"] + RING
        out = []
        starts = {0} | {b["on"] for b in self.blocks}
        for b in sorted(self.blocks, key=lambda b: b["off"]):
            at = next((c for c in range(max(b["off"] - SPIN_GONE, b["on"] + 1), b["off"] + 1) if c in starts), b["off"])
            b["off"] = at
            starts.add(at)
        for c in sorted(c for c in starts if c < n):
            now = [b for b in self.blocks if b["on"] <= c < b["off"]]
            if not out or out[-1][1] != now:
                out.append((c, now))
        return out

    def pool_first(self, first):
        """Renumbers the pool so that the tiles in `first` (pixels) come first. Returns how many"""
        order = sorted(range(len(self.pool)), key=lambda t: self.pool[t] not in first)
        new = {t: i for i, t in enumerate(order)}
        self.pool = [self.pool[t] for t in order]
        self.pbank = [self.pbank[t] for t in order]
        self.uses = {new[t]: u for t, u in self.uses.items()}
        self.index = {k: new[t] for k, t in self.index.items()}
        self.col_tiles = [sorted(new[t] for t in col) for col in self.col_tiles]
        self.records = [[(new[t], s) for t, s in rec] for rec in self.records]
        return sum(px in first for px in self.pool)

    def build_pool(self, used, moving):
        """The pool of tiles (a look in bank 1: tiles of their own), the columns' tiles, the records"""
        b1 = self.b1

        def key(m, px):
            return (px, 1) if m in b1 else px
        pool, index, self.pbank = [], {}, []
        self.uses = {}          # pool tile -> [(metatile, quarter)]
        for m in used:
            for q, px in enumerate(self.mq[m]):
                if px is None:
                    continue
                k = key(m, px)
                if k not in index:
                    index[k] = len(pool)
                    pool.append(px)
                    self.pbank.append(1 if m in b1 else 0)
                self.uses.setdefault(index[k], [])
                if not isinstance(m, tuple):
                    self.uses[index[k]].append((m, q))
        self.pool, self.index, self.key = pool, index, key
        self.span_slot = {}     # spinning pool tile -> [(first column, last column, slot)]
        self.col_tiles = [sorted({index[key(m, px)] for m in set(col) for px in self.mq[m]
                                  if px is not None and len(px) != SPIN_FRAMES}) for col in self.grid]
        for c, col in enumerate(self.still_at if self.cgb else ()):      # (standing still: tiles like the others)
            self.col_tiles[c] += [index[px] for px in sorted(col) if px in index]
        for g in self.groups if self.cgb else ():
            for px in g["tiles"]:
                for c in range(g["a"], g["b"] + 1):
                    self.col_tiles[c].append(index[px])
        self.allocate()

    def bank1_looks(self, grid, used, novel, moving, margin=0):
        """The looks to put in VRAM bank 1: none while the bank 0 slots hold every part of the
        level; else, the part needing the most first, the look there that frees the most bank 0
        tiles, until every part fits (or nothing more can go)"""
        S1 = len(self.b1slots)
        S0 = [len(self.slots) - margin - sum(len(g["tiles"]) for g in self.groups if g["a"] - SPIN_LEAD <= c < g["b"] + RING)
              for c in range(len(grid))]
        still = [len(set().union(*self.still_at[max(0, c - RING + 1):c + 1])) for c in range(len(grid))]
        hides = {m: novel[m]["hide"] for m in novel if novel[m].get("hide") is not None}
        fades = set(hides) | set(hides.values())

        # palettes per quarter: those of the most ids, as many as the level's list has room for twice
        ids_of = {}
        for m in novel:
            for p in mixed_codes(novel, m):
                ids_of[p] = ids_of.get(p, 0) + 1
        mixed_ok = set(sorted(ids_of, key=lambda p: (-ids_of[p], p))[:MIXED_MAX - len(ids_of)])

        def ok(v):
            m = v[0] if isinstance(v, tuple) else v
            if m not in novel or m in fades or m in CGB_GROUND_LOOK or m in BG.SAW_METATILES or m == BG.SAW_CENTER_MT:
                return False
            if not mixed_codes(novel, m) <= mixed_ok:
                return False
            pxs = [px for px in self.mq[v] if px is not None]
            return bool(pxs) and not any(len(px) == SPIN_FRAMES or px in moving for px in pxs)
        good = {v for v in used if ok(v)}
        b1 = set()
        tiles = {v: {px for px in self.mq[v] if px is not None and len(px) != SPIN_FRAMES} for v in used}

        # demand[bank][c]: the different tiles columns c - RING + 1 .. c show from that bank. Columns as
        # bits: at[v] those showing look v, over[bank][tile] those whose ring has the tile in that bank
        every = (1 << len(grid)) - 1
        at, users_of = {}, {}
        for c, col in enumerate(grid):
            for v in set(col):
                at[v] = at.get(v, 0) | 1 << c
        for v, pxs in tiles.items():
            for px in pxs:
                users_of.setdefault(px, []).append(v)
        over, demand = ({}, {}), (list(still), [0] * len(grid))

        def recount(px):
            """The tile's looks changed bank"""
            for bank in (0, 1):
                bits = 0
                for v in users_of[px]:
                    if (v in b1) == bool(bank):
                        bits |= at[v]
                shift = 1
                while shift < RING:
                    bits |= bits << shift
                    shift *= 2
                bits &= every
                old = over[bank].get(px, 0)
                over[bank][px] = bits
                for changed, step in ((bits & ~old, 1), (old & ~bits, -1)):
                    while changed:
                        low = changed & -changed
                        demand[bank][low.bit_length() - 1] += step
                        changed ^= low
        for px in users_of:
            recount(px)
        failed = []
        for _ in range(2000):
            d0 = demand[0]
            worst = max(range(len(d0)), key=lambda c: d0[c] - S0[c])
            if d0[worst] <= S0[worst]:
                break
            window = {v for k in range(max(0, worst - RING + 1), worst + 1) for v in grid[k]}
            users = {}
            for v in window - b1:
                for px in tiles[v]:
                    users[px] = users.get(px, 0) + 1
            best = max(((window & good) - b1), default=None,
                       key=lambda v: (sum(1 for px in tiles[v] if users[px] == 1), -len(tiles[v]), str(v)))
            move = {best}
            if best is None or not any(users[px] == 1 for px in tiles[best]):
                # no look has a tile of its own: all those that share a tile, the ones that free the
                # most for the tiles they bring to bank 1
                move, most = None, 0
                for px in users:
                    group = {v for v in users_of[px] if v in window and v not in b1}
                    if not group <= good or group in failed:
                        continue
                    brought = {p for v in group for p in tiles[v]}
                    freed = sum(all(v in group or v in b1 or v not in window for v in users_of[p]) for p in brought)
                    score = freed / len(brought) + freed / 1000
                    if score > most:
                        move, most = group, score
                if move is None:
                    break
            b1 |= move
            for px in {p for v in move for p in tiles[v]}:
                recount(px)
            if max(demand[1]) > S1:
                b1 -= move
                if len(move) == 1:
                    good -= move
                failed.append(move)
                for px in {p for v in move for p in tiles[v]}:
                    recount(px)
        return b1

    def allocate(self):
        """records[c]: [(pool tile, slot)] to apply before column c is drawn. A tile that left the
        ring stays in its slot until the slot is needed (the oldest one goes first): if it comes
        back before that, it is still there and needs no record.
        The spinning tiles' groups get slots in the same walk (self.blocks: a group, or parts of it
        where there are not that many next to each other), theirs alone from SPIN_LEAD columns before their first
        column until their last one has left the ring (the game's copies go on for all that time)."""
        # not in use by the ring: empty ones first, then oldest freed; per VRAM bank
        free = {0: list(self.slots), 1: list(self.b1slots)}
        holder, slot_of, count = {}, {}, {}
        self.records, self.peak, self.blocks = [], 0, []
        self.until = {}         # record (column, tile, slot) -> the last column that shows its tile there
        spell = {}              # tile -> its record
        cols = self.col_tiles
        starts, ends = {}, {}
        for g in self.groups if self.cgb else ():
            starts.setdefault(max(g["a"] - SPIN_LEAD, 0), []).append(g)

        def no_room(b, c):
            raise NoRoom("%s (%s): more than %d tiles in %d columns at column %d%s"
                         % (self.name, "CGB" if self.cgb else "DMG", len(self.slots) if not b else len(self.b1slots), RING, c,
                            " (VRAM bank 1)" if b else ""), c)

        def take(s, t):
            if s in holder and slot_of.get(holder[s]) == s:
                del slot_of[holder[s]]
            holder[s] = t

        def place(g, c):
            left = g["tiles"]
            while left:
                age = {s: i for i, s in enumerate(free[0])}
                runs = []
                for s in sorted(age):
                    if runs and s == runs[-1][-1] + 1 and s != 128:      # (127 and 128 are not neighbours in VRAM)
                        runs[-1].append(s)
                    else:
                        runs.append([s])
                if not runs:
                    no_room(0, c)
                n = min(len(left), max(map(len, runs)))
                # the ones whose tiles left the ring the longest ago
                at = min((r[i:i + n] for r in runs for i in range(len(r) - n + 1)), key=lambda w: (max(age[s] for s in w), w))
                for s in at:
                    free[0].remove(s)
                    take(s, None)
                self.blocks.append({"tiles": left[:n], "slot": at[0], "a": g["a"], "b": g["b"]})
                ends.setdefault(g["b"] + RING, []).extend(at)
                for px, s in zip(left, at):
                    self.span_slot.setdefault(self.index[px], []).append((g["a"], g["b"], s))
                left = left[n:]
        for c, tiles in enumerate(cols):
            # column c - RING leaves the ring as column c comes in
            if c >= RING:
                for t in cols[c - RING]:
                    count[t] -= 1
                    if not count[t]:
                        del count[t]
                        if self.until[spell[t]] == c - RING and not self.spinning(t, slot_of[t], spell[t][0]):
                            free[self.pbank[t]].append(slot_of[t])
            for s in ends.pop(c, ()):
                if holder.get(s) is not None and slot_of.get(holder[s]) == s:
                    del slot_of[holder[s]]
                holder.pop(s, None)
                free[0].append(s)
            for g in sorted(starts.get(c, ()), key=lambda g: -len(g["tiles"])):
                place(g, c)
            rec = []
            for t in tiles:
                s = next((s for a, e, s in self.span_slot.get(t, ()) if a <= c <= e), None)
                if t not in count and s is not None:
                    # a spinning tile: its block's slot
                    if slot_of.get(t) != s:
                        slot_of.pop(t, None)
                        holder[s] = t
                        slot_of[t] = s
                        rec.append((t, s))
                elif t not in count:
                    b = self.pbank[t]
                    if t in slot_of:
                        free[b].remove(slot_of[t])          # still there
                    else:
                        if not free[b]:
                            no_room(b, c)
                        s = free[b].pop(0)
                        take(s, t)
                        slot_of[t] = s
                        rec.append((t, s))
                if rec and rec[-1][0] == t:
                    spell[t] = (c, *rec[-1])
                count[t] = count.get(t, 0) + 1
                self.until[spell[t]] = c
            self.peak = max(self.peak, len(count))
            self.records.append(rec)
        for b in self.blocks:       # (a block's copies go on until its last tile has left the ring)
            for i, px in enumerate(b["tiles"]):
                for k in self.until:
                    if k[1] == self.index[px] and k[2] == b["slot"] + i and b["a"] <= k[0] <= b["b"]:
                        self.until[k] = max(self.until[k], b["b"])
        self.hoist()

    def hoist(self):
        """Moves records earlier, as far as their slots allow: a slot can take its next tile once
        its previous tile's last column left the ring. A level whose tiles all fit gets them all at
        column 0, loaded before it starts. In play a column takes at most PER_COLUMN records (the
        upload queue must never fill: the game would stop and wait for it), the ones needed soonest
        first; only a record at its own column goes over that (warned about)."""
        recs = []                       # [column needed, tile, slot, previous record of the slot,
        slot_prev, tile_prev = {}, {}   #  of the tile, earliest column]
        for c, rec in enumerate(self.records):
            for t, s in rec:
                ps, pt = slot_prev.get(s), tile_prev.get(t)
                e = 0
                if ps is not None:
                    e = self.until[(recs[ps][0], recs[ps][1], s)] + RING
                if self.spinning(t, s, c):   # not long before: its block turns from then on
                    e = max(e, c - SPIN_LEAD)
                slot_prev[s] = tile_prev[t] = len(recs)
                recs.append((c, t, s, ps, pt, min(e, c)))
        moved = [[] for _ in self.records]
        self.over = []                  # columns bringing more than the budget
        placed, todo = {}, list(range(len(recs)))
        budget = PER_COLUMN[self.cgb]
        for x in range(len(moved)):
            ready = []
            for i in todo:
                c, t, s, ps, pt, e = recs[i]
                if recs[i][0] < x:
                    raise SystemExit("%s: record of column %d left behind" % (self.name, c))
                if e <= x and (ps is None or ps in placed) and (pt is None or pt in placed):
                    ready.append(i)
            # each record's predecessors go first (same slot, same tile: their columns are earlier)
            n = -1          # (the tiles to load: a spinning one comes with its block)
            for i in sorted(ready, key=lambda i: recs[i][0]):
                n += not self.spinning(recs[i][1], recs[i][2], recs[i][0])
                if x and n >= budget and recs[i][0] > x:
                    break
                if x and n >= budget and x not in self.over:
                    self.over.append(x)
                moved[x].append((recs[i][1], recs[i][2]))
                placed[i] = x
            todo = [i for i in todo if i not in placed]
        self.records = moved

    def simulate(self, grid=None):
        """Applies the records like the game and checks every metatile of the ring each column"""
        vram, mt, drawn = {TRANSPARENT: None}, {}, {}
        grid = self.grid
        if self.cgb:
            self.spin_segments()
        turns = [(px, b["slot"] + i, b["on"], b["off"]) for b in (self.blocks if self.cgb else ())
                 for i, px in enumerate(b["tiles"])]
        for c, col in enumerate(grid):
            for t, s in self.records[c]:
                vram[s] = self.pool[t]
                for m, q in self.uses[t]:
                    mt[(m, q)] = s
            for s, m, q in self.repoint[c]:
                mt[(m, q)] = s
            for px, s, on, off in turns:            # (the blocks' copies overwrite their slots)
                if on <= c < off:
                    vram[s] = px
            drawn[c] = {(v, q): mt.get((v[0] if isinstance(v, tuple) else v, q)) for v in set(col) for q in range(4)}
            for k in range(max(0, c - RING + 1), c + 1):
                for (v, q), s in drawn[k].items():      # (a tile can change slot while the ring shows it)
                    if self.mq[v][q] is not None and vram.get(s, 0) != self.mq[v][q]:
                        raise SystemExit("%s: column %d (ring at %d), metatile %s quarter %d was drawn with a slot taken since"
                                         % (self.name, k, c, v, q))
                for v in set(grid[k]):
                    m = v[0] if isinstance(v, tuple) else v
                    for q, px in enumerate(self.mq[v]):
                        if (px is not None or isinstance(v, tuple)) and vram.get(mt.get((m, q)), 0) != px:
                            raise SystemExit("%s: column %d (ring at %d), metatile %s quarter %d shows the wrong tile"
                                             % (self.name, k, c, v, q))


# STRIPES setting (CGB): bg_stream.c gives the see-through colour 0 of a tile vertical stripes of
# the darker sky (3/4 of the sky) on every odd pixel column as it uploads it, like Famidash's
# object tiles: the box behind an object reads as a mix of the sky and its darker shade (the
# parallax' look) instead of a flat block of sky. A record's tile has STRIPE_BIT set for a tile
# every use of which shows it in palettes with the darker sky as the same colour (STRIPE_COLOUR,
# famidash_bg.c: colour 1 of 0 objects, 2 BG spikes; colour 2 of 7, the faded looks
# and the player colour 2 decorations; and of 6, GDA's shades: famidash_bg.c turns its quarter sky
# into the darker sky with STRIPES on; STRIPE_C2 set), never X flipped (the stripes would land on
# even columns there). Spinning tiles: a striped copy of their frames (write).
STRIPE_COLOUR = {0: 1, 2: 1, 6: 2, 7: 2}
STRIPE_BIT = 0x40      # in the tile's high byte
STRIPE_C2 = 0x20       # ... the stripes in colour 2
STRIPE_FULL = 0x10     # ... on all its sky (the plain pattern: bg_stream.c reads no mask)


def _fd_palettes():
    import re
    src = (ROOT / "include" / "famidash_metatiles.c").read_text()
    a = src.index("famidash_metatile_palettes[FAMIDASH_NUM_METATILES] =")
    return list(map(int, re.findall(r'\d+', src[src.index("{", a):src.index("};", a)])))


MIXED = 0x10000         # a palette number of 4 palettes, one per quarter (tools/compose.py split_code), 4 bits each
MIXED_BANK1 = 0x8888    # ... in VRAM bank 1: the bank bit in each
MIXED_MAX = 64          # different ones in a level: in the game the palette byte 0x81 | index << 1 (quarter_pals.c)


def mixed_codes(novel, m):
    """The palettes per quarter id m takes in the level"""
    return {p for p in [novel[m]["pal"]] + [p for _, p in novel[m].get("pal_at") or []] if p & MIXED}


def stripe_tiles(st, novel, fd_pal):
    """The pool tiles (indexes) that get stripes: their STRIPE_BIT | STRIPE_C2 bits. Each use of a
    tile in each column: the palette its quarter shows there (an id's palette can change by column,
    "pal_at", and a cell can have a palette per quarter)"""
    if not st.cgb:
        return {}
    pal_at = {m: novel[m]["pal_at"] for m in novel if novel[m].get("pal_at")}

    def pal_of(m, c):
        if m not in novel:
            return fd_pal[m]
        if m in pal_at:
            return pal_at[m][max(i for i, (first, _) in enumerate(pal_at[m]) if first <= c or not i)][1]
        return novel[m]["pal"]

    def colour_of(p, q):
        if p & MIXED:
            return STRIPE_COLOUR.get((p >> (4 * q)) & 7)
        return None if p & 0x60 else STRIPE_COLOUR.get(p & 7)
    colour = {}            # pool tile -> the stripe colours of its uses (None: no stripes)
    for c, col in enumerate(st.grid):
        for v in set(col):
            m = v[0] if isinstance(v, tuple) else v
            p = pal_of(m, c)
            for q, px in enumerate(st.mq[v]):
                k = None if px is None else st.key(v, px)
                if k in st.index:
                    colour.setdefault(st.index[k], set()).add(colour_of(p, q))
    return {t: STRIPE_BIT | (STRIPE_C2 if c == {2} else 0) for t, c in colour.items() if len(c) == 1 and None not in c}


def _sky_parts(px):
    """The 4-connected areas of colour 0 in a tile: [(pixel mask, edge masks: top, bottom, left,
    right as 8-bit row / column masks, pixels, has a 3x3 square)]"""
    seen, parts = 0, []
    for i in range(64):
        if px[i] or seen >> i & 1:
            continue
        mask, todo = 0, [i]
        while todo:
            j = todo.pop()
            if mask >> j & 1 or px[j]:
                continue
            mask |= 1 << j
            x, y = j & 7, j >> 3
            if x: todo.append(j - 1)
            if x < 7: todo.append(j + 1)
            if y: todo.append(j - 8)
            if y < 7: todo.append(j + 8)
        seen |= mask
        edge = [sum(1 << x for x in range(8) if mask >> x & 1), sum(1 << x for x in range(8) if mask >> (56 + x) & 1),
                sum(1 << y for y in range(8) if mask >> (8 * y) & 1), sum(1 << y for y in range(8) if mask >> (8 * y + 7) & 1)]
        wide = any(all(mask >> (8 * (y + j) + x + i) & 1 for i in range(3) for j in range(3))
                   for y in range(6) for x in range(6))
        parts.append((mask, edge, bin(mask).count("1"), wide))
    return parts


POCKET = 64


def outside_masks(st, art):
    """STRIPES only outside the objects' borders: for each pool tile, the masks (64 bits) of its
    colour 0 pixels that are background in its uses, over the whole level: the sky that joins the
    open sky (the parallax), or a closed pocket of at least POCKET pixels and 3 x 3 somewhere (between
    spikes and a ceiling); not a spike's hollow or a line in a block. Empty quarters are open; ground
    and saws are walls"""
    cache = {}

    def parts_of(px):
        if px not in cache:
            cache[px] = _sky_parts(px)
        return cache[px]
    W, H = 2 * len(st.grid), 2 * len(st.grid[0])
    OPEN, WALL = -1, -2
    node = {}                 # (X, Y) -> first union-find id of its parts, or OPEN / WALL
    parent = [0]              # 0: the open sky
    tiles = {}                # (X, Y) -> (pool tile, its parts)

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        a, b = find(a), find(b)
        if a != b:
            parent[max(a, b)] = min(a, b)
    for c, col in enumerate(st.grid):
        for r, v in enumerate(col):
            m = v[0] if isinstance(v, tuple) else v
            for q, px in enumerate(st.mq[v]):
                X, Y = 2 * c + (q & 1), 2 * r + (q >> 1)
                if px is None:
                    famidash = m not in st.own and not isinstance(v, tuple)
                    node[(X, Y)] = WALL if famidash and (m in CGB_GROUND_LOOK or m in BG.SAW_METATILES
                                                         or m == BG.SAW_CENTER_MT) else OPEN
                    continue
                f = px[0] if len(px) == SPIN_FRAMES else px
                k = st.key(v, px)
                ps = parts_of(f)
                node[(X, Y)] = len(parent)
                parent.extend(range(len(parent), len(parent) + len(ps)))
                tiles[(X, Y)] = (st.index.get(k), ps)
    # joins: right and down neighbours; the level's top, left and right edges are open sky
    SIDES = ((1, 0, 3, 2), (0, 1, 1, 0))     # (dx, dy, my edge, its edge)
    for (X, Y), (_, ps) in tiles.items():
        base = node[(X, Y)]
        for i, (_, edge, _, _) in enumerate(ps):
            if (Y == 0 and edge[0]) or (X == 0 and edge[2]) or (X == W - 1 and edge[3]):
                union(base + i, 0)
        for dx, dy, mine, theirs in SIDES + ((-1, 0, 2, 3), (0, -1, 0, 1)):
            n = node.get((X + dx, Y + dy))
            if n == OPEN:
                for i, (_, edge, _, _) in enumerate(ps):
                    if edge[mine]:
                        union(base + i, 0)
            elif n is not None and n >= 0 and (dx, dy) in ((1, 0), (0, 1)):
                for i, (_, edge, _, _) in enumerate(ps):
                    for j, (_, e2, _, _) in enumerate(tiles[(X + dx, Y + dy)][1]):
                        if edge[mine] & e2[theirs]:
                            union(base + i, n + j)
    size, wide = {}, set()
    for (X, Y), (_, ps) in tiles.items():
        for i, (_, _, n, w) in enumerate(ps):
            r = find(node[(X, Y)] + i)
            size[r] = size.get(r, 0) + n
            if w:
                wide.add(r)
    back = {r for r in size if r == 0 or (size[r] >= POCKET and r in wide)}
    out = {}
    for (X, Y), (t, ps) in tiles.items():
        if t is None:
            continue
        base = node[(X, Y)]
        out.setdefault(t, set()).add(sum(mask for i, (mask, _, _, _) in enumerate(ps) if find(base + i) in back))
    return out


ODD_COLUMNS = sum(1 << (8 * y + x) for y in range(8) for x in range(1, 8, 2))


def sky_bits(px):
    return sum(1 << i for i in range(64) if px[i] == 0)


def striped(px, bits, mask):
    """px with the stripes bg_stream.c stripe_tiles draws for a tile with these record bits, on the
    pixels of mask (64 bits) that are sky"""
    if not bits & STRIPE_BIT:
        return px
    c = 2 if bits & STRIPE_C2 else 1
    return [c if v == 0 and mask >> i & 1 else v for i, v in enumerate(px)]


def spin_groups(copies):
    """The copies (slot, tile, number) in groups of SPIN_CHUNK tiles at most (a VBlank's), SPIN_GROUP copies"""
    out = []
    for c in sorted(copies, key=lambda c: (-c[2], c[0])):
        for g in out:
            if len(g) < SPIN_GROUP and sum(o[2] for o in g) + c[2] <= SPIN_CHUNK:
                g.append(c)
                break
        else:
            out.append([c])
    return out


def tile_bytes(px):
    out = bytearray()
    for y in range(8):
        lo = hi = 0
        for v in px[y * 8:y * 8 + 8]:
            lo = (lo << 1) | (v & 1)
            hi = (hi << 1) | (v >> 1)
        out += bytes([lo, hi])
    return bytes(out)


def quarter_offsets(g):
    """The (metatile, quarter) list g as bs_apply reads it: each one's offset in the metatile table"""
    return b"".join((m * 4 + q).to_bytes(2, "little") for m, q in g)


def record_bytes(st, starts=None, start_cols=None):
    """Pool size (16 bits), flags (1: every tile has one record, so a reload of the same level can
    skip the metatile table), then the columns with records, in order: column (16 bits), n, n x
    (slot, pool tile (16 bits; 0xFFFF: no tile to load), k, k x (metatile * 4 + quarter, 16 bits));
    then 0xFFFF.
    A record with tile 0xFEFF sets palettes (CGB): k x (metatile, bm_info value).
    starts: a list to get where each column's records begin"""
    tiles = [t for rec in st.records for t, _ in rec]
    n = len(st.pool)
    assert n < 0x0E00, "%s: %d tiles" % (st.name, n)   # (tile high bytes 0xFE, 0xFF are special; STRIPE_BIT, STRIPE_C2, STRIPE_FULL)
    out = bytearray([n & 0xFF, n >> 8, 1 if len(tiles) == len(set(tiles)) and not any(st.repoint)
                     and not any(st.pal_rec) else 0])
    # the empty quarters of the level's own metatiles show the transparent tile: records of no tile
    empty = [(m, q) for m in st.own if m in st.mq for q, px in enumerate(st.mq[m]) if px is None]
    groups = [empty[i:i + 255] for i in range(0, len(empty), 255)]
    for c, rec in enumerate(st.records):
        points = {}
        for sl, m, q in st.repoint[c]:
            points.setdefault(sl, []).append((m, q))
        pals = st.pal_rec[c]
        if not rec and not points and not pals and not (c == 0 and groups):
            continue
        n = len(rec) + len(points) + (len(groups) if c == 0 else 0) + (1 if pals else 0)
        assert n < 256, "%s: %d records in column %d" % (st.name, n, c)
        if starts is not None:
            starts.append(len(out))
        if start_cols is not None:
            start_cols.append(c)
        out += bytes([c & 0xFF, c >> 8, n])
        if c == 0:
            for g in groups:
                out += bytes([TRANSPARENT, 0xFF, 0xFF, len(g)]) + quarter_offsets(g)
        for t, s in rec:
            uses = st.uses[t]
            assert len(uses) < 256, "%s: tile %d in %d metatile quarters" % (st.name, t, len(uses))
            if st.cgb and st.spinning(t, s, c):
                out += bytes([s, 0xFF, 0xFF, len(uses)]) + quarter_offsets(uses)
                continue
            # (a VRAM bank 1 slot: the tile's top bit, bs_apply / bg_stream_to)
            out += bytes([s & 0xFF, t & 0xFF, (t >> 8) | (0x80 if st.pbank[t] else 0)
                          | st.stripes.get(t, 0), len(uses)])
            out += quarter_offsets(uses)
        for sl, g in points.items():
            out += bytes([sl & 0xFF, 0xFF, 0xFF, len(g)]) + quarter_offsets(g)
        if pals:
            out += bytes([0, 0xFF, 0xFE, len(pals)]) + bytes(v for mv in pals for v in mv)
    return bytes(out + bytes([255, 255]))


SKIP_EVERY = 128       # columns between the stream states saved for a reload (snapshot_bytes)
# a saved state (bg_stream.c): its column, the next column with records and where they are (bank),
# the state's records (bank)
BS_SKIP_TYPE = ("typedef struct { uint16_t k, col; const uint8_t *rp, *sp; uint8_t rbank, sbank; } BsSkip;")


def snapshot_bytes(st, every=SKIP_EVERY):
    """[(column K, bytes)]: the stream's state after the records of columns 0..K (every K a
    multiple of `every`), as records: per slot, its tile and every metatile quarter pointing at it
    (more than 255: more records of the slot, no tile), the transparent tile's quarters, the
    palettes of the ids whose palette changes. Blocks of at most 255 records (n, records), then 0.
    A reload with the display off (a practice checkpoint: bg_stream.c bs_skip) applies the state
    nearest before the column it needs instead of every record from column 0."""
    vram, mt, pal = {}, {}, {}
    changing = {m for rec in st.pal_rec for m, _ in rec}
    empty = [(m, q) for m in st.own if m in st.mq for q, px in enumerate(st.mq[m]) if px is None]
    out = []
    for c, rec in enumerate(st.records):
        if c == 0:
            for mq in empty:
                mt[mq] = TRANSPARENT
        for t, sl in rec:
            vram[sl] = t
            for mq in st.uses[t]:
                mt[mq] = sl
        for sl, m, q in st.repoint[c]:
            mt[(m, q)] = sl
        for m, v in st.pal_rec[c]:
            pal[m] = v
        if c and c % every == 0 and c < len(st.records) - RING:
            by_slot = {}
            for mq, sl in mt.items():
                by_slot.setdefault(sl, []).append(mq)
            recs = []
            for sl in sorted(set(vram) | set(by_slot)):
                mqs = sorted(by_slot.get(sl, []))
                t = vram.get(sl)
                for i in range(0, max(len(mqs), 1), 255):
                    g = mqs[i:i + 255]
                    if i == 0 and t is not None:
                        hi = (t >> 8) | (0x80 if st.pbank[t] else 0) | st.stripes.get(t, 0)
                        b = bytes([sl & 0xFF, t & 0xFF, hi, len(g)])
                    else:
                        if not g:
                            continue
                        b = bytes([sl & 0xFF, 0xFF, 0xFF, len(g)])
                    recs.append(b + quarter_offsets(g))
            if changing:
                vals = sorted((m, pal.get(m, st.pal_start[m])) for m in changing)
                for i in range(0, len(vals), 255):
                    g = vals[i:i + 255]
                    recs.append(bytes([0, 0xFF, 0xFE, len(g)]) + bytes(v for mv in g for v in mv))
            data = bytearray()
            for i in range(0, len(recs), 255):
                blk = recs[i:i + 255]
                data += bytes([len(blk)]) + b"".join(blk)
            out.append((c, bytes(data + bytes([0]))))
    return out


def c_array(name, data):
    lines = ["const uint8_t %s[] = {" % name]
    for i in range(0, max(len(data), 1), 16):
        lines.append("    " + ", ".join(str(b) for b in (data[i:i + 16] or b"\0")) + ",")
    return lines + ["};"]


def test_slots(slots):
    """BG_STREAM_SLOTS=n (environment): only the first n slots, so that every level streams while it
    plays (tests the streaming; the release build leaves it unset)"""
    import os
    n = os.environ.get("BG_STREAM_SLOTS")
    return slots[:int(n)] if n else slots


_art = []


def level_stream(name, cols, cgb, slots, novel, bank1_slots, bold):
    """One level on one platform, what write() needs of it (a job of tools/build_cache.py)"""
    if not _art:
        _art.extend((Art(), _fd_palettes()))
    art, fd_pal = _art
    st = Stream(art, name, cols, cgb, slots, novel, bank1_slots)
    bold_n = 0
    if not cgb:
        bold_n = st.pool_first(bold)
        assert bold_n < 256, "%s: %d tiles change with BOLD SPIKES" % (name, bold_n)   # (a byte: bg_stream.c)
    st.simulate(cols)
    st.stripes = stripe_tiles(st, novel, fd_pal)
    if cgb:
        # only the sky outside the objects (outside_masks; a tile shown both ways: where
        # every use has open sky), on the odd columns; no such pixel: no stripes
        om = outside_masks(st, art)
        st.smask = {}
        for t in list(st.stripes):
            m = ODD_COLUMNS
            for x in om.get(t, {0}):
                m &= x
            m &= sky_bits(st.pool[t][0] if len(st.pool[t]) == SPIN_FRAMES else st.pool[t])
            if m:
                st.smask[t] = m
                if m == ODD_COLUMNS & sky_bits(st.pool[t][0] if len(st.pool[t]) == SPIN_FRAMES else st.pool[t]):
                    st.stripes[t] |= STRIPE_FULL
            else:
                del st.stripes[t]
    starts, start_cols = [], []
    recs = record_bytes(st, starts, start_cols)
    for b in st.blocks if cgb else ():
        at = b["slot"]
        b["copies"] = []
        for first, n in st.runs(b["tiles"]):
            b["copies"].append((at, first, n))
            at += n
    return SimpleNamespace(strip=st.strip if cgb and st.blocks else [], pool=st.pool, index=st.index, stripes=st.stripes, smask=st.smask, blocks=st.blocks,
                           segments=st.spin_segments() if cgb and st.blocks else [], pal_start=st.pal_start, mixed=st.mixed,
                           bold_n=bold_n, recs=recs, starts=starts, start_cols=start_cols, snaps=snapshot_bytes(st))


def write(pools):
    """pools: (level name, metatile columns, CGB slots, DMG slots, its own metatiles, VRAM bank 1 slots,
    the DMG tiles that change with BOLD SPIKES: tile -> bold tile, the DMG tiles' SGB versions) in game_levels order.
    Writes src/graphics/bg_stream_<level>.c (records, packed into free banks from the top),
    bg_stream_tiles_<n>.c (every level's tiles, one space over consecutive banks: a level can have
    any number of them) and bg_stream_tables.h. Returns {level: ({id: palette byte} of its own ids at
    the start, its list of palettes per quarter)} (build_bg_tiles.py)."""
    import re
    import build_cache
    game_art = ROOT / "levels" / "chr_data" / "game_art"
    tools = build_cache.tool_key("bg_stream", [BG.PNG, *(ROOT / "include").glob("famidash_metatiles*.c"),
                                               *game_art.glob("*.png"), *(OBJECT_ART.glob("*.png"))])
    # (a cell's hidden look is shown in the column of the cell itself: its tiles are needed there)
    shown = {pool[0]: [list(c) + [pool[4][m]["hide"] for m in sorted(set(c))
                                  if m in pool[4] and pool[4][m].get("hide") is not None] for c in pool[1]] for pool in pools}
    jobs = [(name, shown[name], cgb, test_slots(slots), novel, bank1_slots, bold if not cgb else {})
            for name, _, cgb_slots, dmg_slots, novel, bank1_slots, bold, _ in pools
            for cgb, slots in ((1, cgb_slots), (0, dmg_slots))]
    streams = iter(build_cache.run_all("stream", tools, [(repr(j), level_stream, j) for j in jobs]))
    gfx = ROOT / "src" / "graphics"
    files = {}
    space = bytearray()    # the tile space
    chunks = []            # parts of it that must not go over a bank's end: placed last
    first = {}             # (level, platform) -> its first tile in the space
    spin = {}              # level -> (its spinning tiles' first tile in the space, their number)
    bolds = {}             # level -> (its BOLD SPIKES tiles' first tile in the space, their number)
    sgbs = {}              # level -> its SGB tiles' first tile in the space
    masks = {}             # level -> its STRIPES masks' first tile in the space (CGB)
    pals = {}              # level -> what this returns
    snaps = {}             # (level, platform) -> (snapshot_bytes, record starts, their columns)
    piece_at = {}          # (level, platform) -> each record piece's first byte in the records
    for name, _, _, _, _, _, bold, sgb in pools:
        parts, arrays = {}, []
        L = ["/* Generated by tools/bg_stream.py - do not edit */", "#pragma bank %d", "#include <gbdk/platform.h>",
             "#include <stdint.h>", "", "BANKREF(bs_%s)" % name, "", BS_SKIP_TYPE, ""]
        size = 0
        for cgb in (1, 0):
            st = next(streams)
            if cgb:
                pals[name] = (st.pal_start, st.mixed)
            # DMG: all the tiles, then all of them mirrored (runs of tiles copy in one go)
            tiles = b"".join(tile_bytes(px[0] if len(px) == SPIN_FRAMES else px) for px in st.pool)
            if not cgb:
                tiles += b"".join(tile_bytes(flipped(px)) for px in st.pool)
            recs, starts, bold_n = st.recs, st.starts, st.bold_n
            snaps[(name, "cgb" if cgb else "dmg")] = (st.snaps, starts, st.start_cols)
            tag = "cgb" if cgb else "dmg"
            first[(name, tag)] = len(space) // 16
            space += tiles
            if not cgb:
                # BOLD SPIKES: the tiles that change (the pool's first ones) with the thicker borders,
                # then those mirrored
                pool = [bold[px] for px in st.pool[:bold_n]]
                bolds[name] = (len(space) // 16, bold_n)
                space += b"".join(map(tile_bytes, pool)) + b"".join(tile_bytes(flipped(px)) for px in pool)
                # the SGB's version of every tile, then those mirrored (one the level's cells don't
                # show: without its light grey, the SGB's bright colour)
                pool = [sgb.get(px) or tuple(0 if v == 1 else v for v in px) for px in st.pool]
                sgbs[name] = len(space) // 16
                space += b"".join(map(tile_bytes, pool)) + b"".join(tile_bytes(flipped(px)) for px in pool)
            if cgb and st.blocks:
                # the strip (art_strip) in each frame, each time in one bank, then the same frames
                # striped (STRIPES)
                data, frames = [], []
                for f in range(SPIN_FRAMES):
                    data.append(b"".join(tile_bytes(p[f]) for p in st.strip))
                for f in range(SPIN_FRAMES):
                    # (the other frames: their sky where frame 0 has open sky or the object)
                    data.append(b"".join(tile_bytes(striped(p[f], st.stripes.get(t, 0), st.smask.get(t, 0) | (ODD_COLUMNS & ~sky_bits(p[0]))))
                                         for p in st.strip for t in (st.index[p],)))
                frames = list(range(len(chunks), len(chunks) + len(data)))
                chunks += data
                # which blocks turn where: first (16 bytes) each frame's first tile in the space, then per
                # stretch of the level the number of copies, the next stretch's first column (0xFFFF:
                # none), then per copy (some tiles of a block, next to each other in the strip too) 3 bytes: the
                # first slot; its first tile in the strip (10 bits), then its tiles' number - 1 (4 bits),
                # 0x40 at the last copy of the stretch, 0x80 at the last one of a list (SPIN_CHUNK tiles,
                # SPIN_GROUP copies)
                segs = st.segments
                data = bytearray(16)
                for i, (_, now) in enumerate(segs):
                    nxt = segs[i + 1][0] if i + 1 < len(segs) else 0xFFFF
                    groups = spin_groups([c for b in now for c in b["copies"]])
                    data += bytes([sum(map(len, groups)), nxt & 0xFF, nxt >> 8])
                    for group in groups:
                        for c in group:
                            mark = (0x80 if c is group[-1] else 0) | (0x40 if c is group[-1] and group is groups[-1] else 0)
                            data += bytes([c[0], c[1] & 0xFF, c[1] >> 8 | (c[2] - 1) << 2 | mark])
                data += bytes(-len(data) % 16)
                assert len(data) <= 16384, "%s: the list of its spinning tiles is over a bank" % name
                spin[name] = (len(chunks), frames)
                chunks.append(data)
            if cgb:
                # STRIPES: each tile's outside mask, a byte a row (its odd columns; bg_stream.c
                # stripe_tiles), two tiles to a space tile, in one bank
                data = bytes(sum(1 << (7 - x) for x in range(8) if st.smask.get(t, 0) >> (8 * y + x) & 1)
                             for t in range(len(st.pool)) for y in range(8))
                data += bytes(len(data) % 16)
                assert len(data) <= 16384, "%s: masks over a bank" % name
                masks[name] = len(chunks)
                chunks.append(data)
            parts[tag] = (recs, starts)
        # A level with more records than a bank: each platform's first MAIN_PART bytes here, the
        # rest in banks of their own, each piece starting its bank (0x4000). A piece ends in the
        # column 0xFFFE and the next piece's bank (bg_stream.c bg_stream_to).
        big = sum(len(r) for r, _ in parts.values()) > 16384
        for tag, (recs, starts) in parts.items():
            # (the first piece shares its bank with the saved states' table: bs_skip)
            pieces, at, limit = [], 0, MAIN_PART - 16 - 10 * len(snaps[(name, tag)][0])
            cuts = starts + [len(recs) - 2]
            while big and len(recs) - at > limit:
                cut = max(x for x in cuts if x <= at + limit - 3)
                assert cut > at, "%s: one column's records are more than a bank" % name
                pieces.append(recs[at:cut])
                at, limit = cut, 16384
            pieces.append(recs[at:])
            arrays.append(("bs_%s_%s_recs" % (name, tag), pieces))
            piece_at[(name, tag)] = [sum(len(x) for x in pieces[:i]) for i in range(len(pieces))]
            size += len(pieces[0]) + (3 if len(pieces) > 1 else 0) + 2 + 10 * len(snaps[(name, tag)][0])
        files[name] = (L, size, arrays)

    # what has to be in one bank each (a frame of a level's spinning tiles, their list, the masks): the
    # biggest first, each in the first bank with room for it
    bins = [bytearray(space[len(space) // 16384 * 16384:])]
    del space[len(space) // 16384 * 16384:]
    chunk_at = [0] * len(chunks)
    for i in sorted(range(len(chunks)), key=lambda i: (-len(chunks[i]), i)):
        data = chunks[i] + bytes(-len(chunks[i]) % 16)
        k = next((k for k, b in enumerate(bins) if len(b) + len(data) <= 16384), len(bins))
        if k == len(bins):
            bins.append(bytearray())
        chunk_at[i] = (len(space) + k * 16384 + len(bins[k])) // 16
        bins[k] += data
    for name, (at, frames) in spin.items():
        table = b"".join(chunk_at[f].to_bytes(2, "little") for f in frames)
        k, o = divmod(chunk_at[at] * 16 - len(space), 16384)
        bins[k][o:o + len(table)] = table
        spin[name] = (chunk_at[at] + 1, 1)          # (past the frames' table)
    masks = {name: chunk_at[i] for name, i in masks.items()}
    for b in bins:
        space += b + (bytes(16384 - len(b)) if b is not bins[-1] else b"")
    assert len(space) <= 0x100000, "more than 65536 tiles in the tile space"

    # banks: top down, skipping every bank other files use
    for old in gfx.glob("bg_stream_*.c"):
        if old.stem[len("bg_stream_"):] not in files and not old.stem.startswith("bg_stream_more_"):
            old.unlink()
    used = set()
    for f in (ROOT / "src").rglob("*.c"):
        if f.parent == gfx and f.name.startswith("bg_stream_"):
            continue
        m = re.search(r'^#pragma\s+bank\s+(\d+)', f.read_text(errors="ignore"), re.M)
        if m:
            used.add(int(m.group(1)))
    # the tile space: the highest consecutive free banks
    pages = [bytes(space[i:i + 16384]) for i in range(0, len(space), 16384)]
    top = max(b for b in range(2, 255) if all(b - i not in used and b - i >= 2 for i in range(len(pages))))
    tile_bank = top - len(pages) + 1
    for i, data in enumerate(pages):
        used.add(tile_bank + i)
        T = ["/* Generated by tools/bg_stream.py - do not edit */", "#pragma bank %d" % (tile_bank + i),
             "#include <stdint.h>", ""] + c_array("bs_tile_space_%d" % i, data)
        (gfx / ("bg_stream_tiles_%d.c" % i)).write_text("\n".join(T) + "\n", encoding="utf-8")
    # the record pieces past the first: a bank each. What they leave of it holds saved stream states
    piece_bank, tails = {}, []      # (array, piece) -> its bank; [room, bank, the states' lines]
    for _, _, arrays in files.values():
        for array, pieces in arrays:
            for i in range(1, len(pieces)):
                b = piece_bank[(array, i)] = max(b for b in range(2, 255) if b not in used)
                used.add(b)
                tails.append([16384 - len(pieces[i]) - 3, b, []])
    # the saved stream states (snapshot_bytes): packed into those and free banks, a state never split
    for old in gfx.glob("bg_stream_snap_*.c"):
        old.unlink()
    snap_at = {}           # (level, platform, column) -> (array name, bank)
    snap_files, places = [], list(tails)
    for (name, tag, k), data in sorted((((name, tag, k), data) for (name, tag), (states, _, _) in snaps.items()
                                        for k, data in states), key=lambda x: (-len(x[1]), x[0])):
        at = next((p for p in places if p[0] >= len(data)), None)
        if at is None:
            b = max(b for b in range(2, 255) if b not in used)
            used.add(b)
            at = [16384, b, ["/* Generated by tools/bg_stream.py - do not edit */", "#pragma bank %d" % b,
                             "#include <stdint.h>", ""]]
            snap_files.append((b, at[2]))
            places.append(at)
        at[0] -= len(data)
        arr = "bs_snap_%s_%s_%d" % (name, tag, k)
        at[2].extend(c_array(arr, data))
        snap_at[(name, tag, k)] = (arr, at[1])
    for i, (b, T) in enumerate(snap_files):
        (gfx / ("bg_stream_snap_%d.c" % i)).write_text("\n".join(T) + "\n", encoding="utf-8")
    skip_n = {}

    bank, room = None, 0
    bank_of = {}
    more = 0
    for name, (L, size, arrays) in files.items():
        if size > room:
            bank = max(b for b in range(2, 255) if b not in used)
            used.add(bank)
            room = 16384
        room -= size
        L[1] = L[1] % bank
        bank_of[name] = bank
        for array, pieces in arrays:
            tag = array.rsplit("_", 2)[-2]
            pbank = [bank] + [None] * (len(pieces) - 1)
            # the pieces past the first: a bank each, from the last one (each ends in the next's bank)
            nxt = None
            for i in range(len(pieces) - 1, 0, -1):
                b = piece_bank[(array, i)]
                T = ["/* Generated by tools/bg_stream.py - do not edit */", "#pragma bank %d" % b,
                     "#include <stdint.h>", "", "// %s, piece %d: at the start of the bank" % (array, i), ""]
                T += c_array("%s_%d" % (array, i), pieces[i] + (bytes([0xFE, 0xFF, nxt]) if nxt else b""))
                T += next(t[2] for t in tails if t[1] == b)
                (gfx / ("bg_stream_more_%d.c" % more)).write_text("\n".join(T) + "\n", encoding="utf-8")
                more += 1
                nxt = b
                pbank[i] = b
            L += c_array(array, pieces[0] + (bytes([0xFE, 0xFF, nxt]) if nxt else b""))
            # where a reload goes on after each saved state (bg_stream.c bs_skip): the first column
            # with records after it, its records' place (the piece's bank)
            states, starts, start_cols = snaps[(name, tag)]
            rows = []
            for k, _ in states:
                arr, sb = snap_at[(name, tag, k)]
                L.append("extern const uint8_t %s[];" % arr)
                nxt_i = [i for i, c in enumerate(start_cols) if c > k]
                if not nxt_i:
                    rows.append("{ %d, 0xFFFF, %s, %s, %d, %d }" % (k, array, arr, bank, sb))
                    continue
                off = starts[nxt_i[0]]
                pi = max(i for i, a in enumerate(piece_at[(name, tag)]) if a <= off)
                rp = ("%s + %d" % (array, off + 2)) if pi == 0 else                      "(const uint8_t *)0x%04X" % (0x4000 + off - piece_at[(name, tag)][pi] + 2)
                rows.append("{ %d, %d, %s, %s, %d, %d }" % (k, start_cols[nxt_i[0]], rp, arr, pbank[pi], sb))
            skip_n[(name, tag)] = len(rows)
            L += ["const BsSkip %s_skips[] = {" % array[:-len("_recs")]]
            L += ["    %s," % row for row in rows] or ["    { 0xFFFF, 0xFFFF, 0, 0, 0, 0 },"]
            L.append("};")
        (gfx / ("bg_stream_%s.c" % name)).write_text("\n".join(L) + "\n", encoding="utf-8")
    for old in gfx.glob("bg_stream_more_*.c"):
        if int(old.stem[len("bg_stream_more_"):]) >= more:
            old.unlink()

    H = ["/* Generated by tools/bg_stream.py - do not edit */", "#ifndef BG_STREAM_TABLES_H",
         "#define BG_STREAM_TABLES_H", "", "#include <gbdk/platform.h>", "",
         "#define BS_LEVEL_COUNT %d" % len(pools)]
    for name, *_ in pools:
        H += ["BANKREF_EXTERN(bs_%s)" % name] + ["extern const uint8_t bs_%s_%s_%s[];" % (name, t, k)
                                                 for t in ("cgb", "dmg") for k in ("recs",)]
    H += ["#define BS_TILE_BANK %d" % tile_bank, "#define BS_SPIN_FRAMES %d" % SPIN_FRAMES]
    H += ["// per level: its spinning tiles (CGB): the list of their blocks (first tile in the space), any",
          "static const uint16_t bs_spin_first[BS_LEVEL_COUNT] = { %s };"
          % ", ".join(str(spin.get(n, (0, 0))[0]) for n, *_ in pools),
          "static const uint8_t bs_spin_count[BS_LEVEL_COUNT] = { %s };"
          % ", ".join(str(spin.get(n, (0, 0))[1]) for n, *_ in pools)]
    H += ["// per level: its STRIPES masks (CGB): first tile in the space (8 bytes a pool tile)",
          "static const uint16_t bs_mask_first[BS_LEVEL_COUNT] = { %s };"
          % ", ".join(str(masks.get(n, 0)) for n, *_ in pools)]
    H += ["// per level: the CGB data, then the DMG data (DMG: the tiles, then the same tiles mirrored)",
          "static const uint16_t bs_tile_first[BS_LEVEL_COUNT * 2] = {"]
    H += ["    %d, %d," % (first[(n, "cgb")], first[(n, "dmg")]) for n, *_ in pools] + ["};"]
    H += ["// per level: its DMG tiles with thicker spike borders (BOLD SPIKES; the pool's first ones): first tile",
          "// in the space, number (then the same mirrored)",
          "static const uint16_t bs_bold_first[BS_LEVEL_COUNT] = { %s };" % ", ".join(str(bolds[n][0]) for n, *_ in pools),
          "static const uint8_t bs_bold_count[BS_LEVEL_COUNT] = { %s };" % ", ".join(str(bolds[n][1]) for n, *_ in pools)]
    H += ["// per level: its tiles on the SGB, as the DMG's: first tile in the space",
          "static const uint16_t bs_sgb_first[BS_LEVEL_COUNT] = { %s };" % ", ".join(str(sgbs[n]) for n, *_ in pools)]
    H += ["// per level: the CGB, then the DMG saved stream states (tools/bg_stream.py snapshot_bytes)", BS_SKIP_TYPE]
    H += ["extern const BsSkip bs_%s_%s_skips[];" % (n, t) for n, *_ in pools for t in ("cgb", "dmg")]
    H += ["static const BsSkip * const bs_skips[BS_LEVEL_COUNT * 2] = {"]
    H += ["    bs_%s_cgb_skips, bs_%s_dmg_skips," % (n, n) for n, *_ in pools] + ["};"]
    H += ["static const uint8_t bs_skip_n[BS_LEVEL_COUNT * 2] = { %s };"
          % ", ".join("%d, %d" % (skip_n[(n, "cgb")], skip_n[(n, "dmg")]) for n, *_ in pools)]
    H += ["static const uint8_t * const bs_recs[BS_LEVEL_COUNT * 2] = {"]
    H += ["    bs_%s_cgb_recs, bs_%s_dmg_recs," % (n, n) for n, *_ in pools] + ["};"]
    def fade_of(novel):
        hides = sorted(m for m in novel if novel[m].get("hide") is not None)
        return (hides[0], len(hides)) if hides else (0, 0)
    H += ["// per level: its fading cells (tools/compose.py): first metatile, how many; each one's hidden look is that many further",
          "static const uint8_t bs_fade[BS_LEVEL_COUNT * 2] = { %s };"
          % ", ".join("%d, %d" % fade_of(pool[4]) for pool in pools)]
    H += ["static const uint8_t bs_banks[BS_LEVEL_COUNT] = {"]
    H += ["    %d,   // %s" % (bank_of[n], n) for n, *_ in pools] + ["};", "", "#endif", ""]
    (gfx / "bg_stream_tables.h").write_text("\n".join(H), encoding="utf-8")
    return pals


def main():
    sys.path.insert(0, str(ROOT / "tools"))
    import level_objects as LO
    art = Art()
    names = [n.lower() for n in sys.argv[1:]]
    for p in LO.level_paths(names):
        grid = LO.compile_tmx(p)
        cols = [[grid[y][x] for y in range(len(grid))] for x in range(len(grid[0]))]
        out = []
        for cgb, slots in ((1, [s for s in range(160) if s not in (12, 26)]),
                           (0, [s for s in range(144) if s not in (12, 26)])):
            st = Stream(art, p.stem.lower(), cols, cgb, test_slots(slots))
            st.simulate(cols)
            play = st.records[RING:]
            out.append("%s pool %3d peak %3d, in play: %4d uploads (max %2d/col)"
                       % ("CGB" if cgb else "DMG", len(st.pool), st.peak, sum(len(r) for r in play),
                          max([len(r) for r in play] or [0])))
        print("%-22s %s" % (p.stem, "   ".join(out)))


if __name__ == "__main__":
    main()
