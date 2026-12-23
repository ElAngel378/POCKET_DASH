"""Packs the game for the web level editor (PocketTile, a fork of Nerdboy's FamiTile): the ROM kit, the
level art and the game's levels, in the editor's pocketdash/ folder.

    python tools/slot/make_web.py [editor's folder]     (needs tools/slot/make_kit.py first)

The editor's folder: ../pocketdash-editor when not given.
"""
import gzip
import json
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import level_colours

ROOT = Path(__file__).resolve().parent.parent.parent
GFX = ROOT / "levels" / "chr_data"
EDITOR = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT.parent / "pocketdash-editor"
OUT = EDITOR / "pocketdash"
BG_MODE_A = {"border": 177, "body": 215, "shadow": 136}   # the sky as the game starts (src/famidash_bg.c SH_*; level_colours has B's)
KIT = ROOT / "temp_slot" / "slot_kit.zip"
SYMBOLS = ("setting_music_fix", "fur_zalt", "bg_gdma_shown", "cam_px", "cam_py", "player", "attempt_count", "current_state",
           "music_ticks", "coins_collected", "deco_set", "obj_anim_f", "coin_frame_ctr", "view_rev")   # what the editor reads while playing
SHEET_W = 512


def art():
    """Both tilesets' pictures on one sheet, and where each is: {tileset: {tile: [x, y, w, h]}}, and their names"""
    pictures, names = [], {"gd_objects": {}, "sprites": {}}
    for name in ("gd_objects", "sprites"):
        path = GFX / "objects" / (name + ".tsx")
        for t in ET.parse(path).getroot().findall("tile"):
            pictures.append((name, int(t.get("id")), Image.open(path.parent / t.find("image").get("source")).convert("RGBA")))
            names[name][t.get("id")] = next((p.get("value") for p in t.findall("properties/property") if p.get("name") == "name"), t.get("type") or t.get("class"))
    pictures.sort(key=lambda p: (-p[2].height, p[0], p[1]))
    where, x, y, row = {"gd_objects": {}, "sprites": {}}, 0, 0, 0
    for name, tile, im in pictures:
        if x + im.width > SHEET_W:
            x, y, row = 0, y + row, 0
        where[name][tile] = [x, y, im.width, im.height]
        x, row = x + im.width, max(row, im.height)
    sheet = Image.new("RGBA", (SHEET_W, y + row))
    for name, tile, im in pictures:
        sheet.paste(im, tuple(where[name][tile][:2]))
    sheet.save(OUT / "tiles.png")
    return where, names


def as_int(v):
    return int(v.rstrip("uU"), 0)


def light(c):
    """A 15 bit colour as 8 bits a channel, as the editor shows it"""
    return tuple((v << 3) | (v >> 2) for v in (c & 31, (c >> 5) & 31, (c >> 10) & 31))


# Sprites of the TMX -> the engine's objects where they have another number (tools/tmx2sprites.py)
ENGINE_IDS = {38: 4, 112: 65, 113: 66, 82: 20, 83: 21, 253: 13, 254: 14}
# Tiles of the decorations by tile / 2 (src/sp_draw.c deco_tile_sets): the pulsing rods' tops, the shapes
# big and small, the pulsing ball, the ring and heart, the clouds
_CF, _D = [160], [160 + v for v in (8, 10, 12, 14, 16, 18)]
_RODS = {7: [162, 164, 166], 5: [222, 224, 226], 3: [228, 230, 232]}
_SHAPES = [[180, 182, 184, 186, 188, 190, 192, 194, 196, 198], [66, 68, 70, 72, 74, 190, 76, 194, 78, 80]]
_RING = [[82, 84], [86, 88]]
DECO_SETS = [_CF + _RODS[r] + _D + _SHAPES[s] + [b] + _RING[s] + [90, 92, 94, 96] for r, b in ((7, 250), (5, 252), (3, 254)) for s in (0, 1)]
FLIP_X, FLIP_Y, BANK_1 = 0x20, 0x40, 8


def sprites(symbols):
    """The sprites as the Game Boy Color draws them (src/sp_draw.c), from the kit's ROM: all their pictures on
    sprites.png, and for every sprite of the TMX [x, y from its place, w, h, what moves it, [[x, y] a picture]]"""
    rom = (KIT.parent / "slot.gb").read_bytes()
    at = lambda name: int(symbols[name], 16) if int(symbols[name], 16) < 0x10000 else (int(symbols[name], 16) >> 16) * 0x4000 + (int(symbols[name], 16) & 0x3FFF)
    word = lambda p: rom[p] | rom[p + 1] << 8

    vram = [bytearray(4096), bytearray(4096)]
    source = (GFX / "game_art" / "sprite_tiles.bin").read_bytes()
    tables = (ROOT / "src" / "sprites" / "sprite_tile_tables.h").read_text()
    for row in re.findall(r"^    \{ (\d+, \d+, \d+, \d+, \d+, \d+) \}", tables, re.M):
        when, bank, first, n, lo, hi = map(int, row.split(","))
        if when != 2:                 # (not the plain Game Boy's)
            vram[bank][first * 16:(first + n) * 16] = source[(lo | hi << 8) * 16:][:n * 16]
    coin = re.search(r"coin_tiles_cgb\[\] = \{(.*?)\};", (ROOT / "src" / "sprites" / "coin_tiles.h").read_text(), re.S).group(1)
    coin = bytes(as_int(v) for v in re.findall(r"0x\w+", coin))
    vram[1][200 * 16:200 * 16 + len(coin)] = coin

    colours = [light(word(at("gbc_sprite_palettes") + 2 * i)) for i in range(32)]
    cube = [light(word(at("icon_palette_colors") + 2 * i)) for i in (0, 1)]      # the colours the game starts with
    colours[1:4] = [cube[1], cube[0], (0, 0, 0)]

    def picture(parts, box):
        """parts: (x, y, tile, props), the first in front"""
        x0, y0, w, h = box
        im = Image.new("RGBA", (w, h))
        for x, y, tile, props in reversed(parts):
            data = vram[bool(props & BANK_1)][(tile & 254) * 16:][:32]
            for j in range(16):
                a, b = data[2 * j], data[2 * j + 1]
                for i in range(8):
                    c = (a >> (7 - i) & 1) | (b >> (7 - i) & 1) << 1
                    if c:
                        im.putpixel((x - x0 + (7 - i if props & FLIP_X else i), y - y0 + (15 - j if props & FLIP_Y else j)), colours[(props & 7) * 4 + c] + (255,))
        return im

    def table(name, i):
        """Where the i-th pointer of a table leads"""
        p = word(at(name) + 2 * i)
        return p and at(name) // 0x4000 * 0x4000 + (p & 0x3FFF)

    def metasprite(i):
        p, x, y, out = table("famidash_sprite_table", i), 0, 0, []
        while p and rom[p] != 0x80:
            y, x = y + (rom[p] ^ 128) - 128, x + (rom[p + 1] ^ 128) - 128
            out.append((x, y, 160 + rom[p + 2], rom[p + 3]))
            p += 4
        return out

    def frames(i):
        """(what moves it, the parts of each picture)"""
        if i in (7, 26, 27):          # draw_oam_coin
            return "coin", [[(dx, 0, 200 + 2 * l, 3 | BANK_1)] + ([(8, 0, 200 + 2 * r, 3 | BANK_1)] if r is not None else [])
                            for l, r, dx in ((0, 1, 0), (2, 3, 0), (4, 5, 0), (6, None, 4), (7, 8, 0), (9, 10, 0))]
        if i in (24, 25):             # mini_list, grow_list
            x, p = (0, 4) if i == 24 else (8, 1)
            return "", [[(x, 0, 126, p), (x + 8, 0, 248, p), (x - 8, 16, 250, p), (x, 16, 252, p), (x + 8, 16, 254, p),
                         (x, 32, 126, p | FLIP_Y), (x + 8, 32, 248, p | FLIP_Y)]]
        if i in (121, 126):           # draw_oam_mirror_portal
            t = 160 + (48 if i == 126 else 64)
            return "", [[(8 * k, 16 * r, (t + (8 if r == 1 else 0) + 2 * k) & 255, 6 | (FLIP_Y if r == 2 else 0)) for r in range(3) for k in range(4)]]
        if 38 <= i < 75:              # decorations: count, width, x[3], y[3], tile[3], props[3]
            p = table("famidash_deco_table", i)
            if not p:
                return "", []
            d = rom[p:p + 14]
            return "deco", [[((d[2 + k] ^ 128) - 128, (d[5 + k] ^ 128) - 128, tiles[d[8 + k] // 2], d[11 + k]) for k in range(d[0])] for tiles in DECO_SETS]
        if i >= 38:
            return "", []
        parts = metasprite(i)
        more = {10: 234, 12: 234, 13: 234, 14: 234, 20: 234, 21: 234, 11: 238, 5: 238, 6: 242, 37: 246, 4: 246}.get(i)
        if not more or not parts:
            return "", [parts] if parts else []
        tiles = [(parts[0][2], 0), (parts[1][2], 0), (more, BANK_1), (more + 2, BANK_1)]     # draw_oam_anim2
        return "orb", [[(8 * k, 0, tiles[(f + k) % 4][0], parts[k][3] | tiles[(f + k) % 4][1]) for k in (0, 1)] for f in range(4)]

    todo = {tile: frames(ENGINE_IDS.get(tile, tile)) for tile in sorted({int(t.get("id")) for t in ET.parse(GFX / "objects" / "sprites.tsx").getroot().findall("tile")})}
    todo["ring"] = ("", [[(0, 0, 126, 7 | BANK_1), (8, 0, 126, 7 | BANK_1 | FLIP_X)]])       # an orb's white ring (ORB_RING_TILE)
    pictures, placed, out = [], {}, {}
    for tile, (kind, list_) in todo.items():
        if not list_:
            continue
        parts = [p for f in list_ for p in f]
        x0, y0 = min(p[0] for p in parts), min(p[1] for p in parts)
        box = (x0, y0, max(p[0] for p in parts) + 8 - x0, max(p[1] for p in parts) + 16 - y0)
        keys = []
        for f in list_:
            im = picture(f, box)
            keys.append((im.size, im.tobytes()))
            if keys[-1] not in pictures:
                pictures.append(keys[-1])
        out[tile] = [*box, kind, keys if len(set(keys)) > 1 else keys[:1]]
    pictures.sort(key=lambda k: (-k[0][1], -k[0][0]))
    x = y = row = 0
    for size, data in pictures:
        if x + size[0] > 256:
            x, y, row = 0, y + row, 0
        placed[size, data] = [x, y]
        x, row = x + size[0], max(row, size[1])
    sheet = Image.new("RGBA", (256, y + row))
    for key, where in placed.items():
        sheet.paste(Image.frombytes("RGBA", *key), tuple(where))
    sheet.save(OUT / "sprites.png")
    return {t: v[:5] + [[placed[k] for k in v[5]]] for t, v in out.items()}, [[v >> 3 for v in c] for c in cube]


def levels():
    """The game's levels, packed; the empty one to start from comes first"""
    (OUT / "levels").mkdir()
    out = []
    for p in (GFX / "tmx").glob("*.tmx"):
        data = p.read_bytes()
        # (packed under a name no server unpacks by itself)
        (OUT / "levels" / (p.stem + ".bin")).write_bytes(gzip.compress(data, 9, mtime=0))
        props = {q.get("name"): q.get("value") for q in ET.fromstring(data).findall("properties/property")}
        title = props.get("Title") or p.stem.replace("_", " ").upper()
        group = {"template": 0, "test": 3, "test2": 3}.get(p.stem, 1 if props.get("Menu") == "Main" else 2)
        out.append((group, int(props.get("Order") or 999), title, p.stem))
    return [{"file": s, "title": t, "group": ("New", "Main levels", "Extra levels", "Test levels")[g]} for g, _, t, s in sorted(out)]


def main():
    if not KIT.exists():
        sys.exit("No kit yet: run  python tools/slot/make_kit.py  first.")
    if not (EDITOR / "script.js").exists():
        sys.exit("%s is not the editor's folder." % EDITOR)
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    shutil.copyfile(KIT, OUT / "slot_kit.zip")
    shutil.copyfile(ROOT / "tools" / "slot" / "slot_patch.py", OUT / "slot_patch.py")
    shutil.copyfile(GFX / "game_art" / "parallax_preview.png", OUT / "sky.png")
    shutil.copyfile(GFX / "game_art" / "ground_preview.png", OUT / "ground.png")
    symbols = dict(line.split()[:2] for line in (KIT.parent / "symbols.txt").read_text().splitlines() if line.strip())
    where, names = art()
    drawn, cube = sprites(symbols)
    (OUT / "game.json").write_text(json.dumps({
        "tiles": where, "names": names, "sprites": drawn, "cube": cube, "levels": levels(), "shades": {**level_colours.SHADES, **BG_MODE_A},
        "songs": [s for s in (KIT.parent / "songs.txt").read_text(encoding="utf-8").splitlines() if s.strip()],
        "symbols": {s: int(symbols[s], 16) & 0xFFFF for s in SYMBOLS},
        "start": (int(symbols["slot_start"], 16) >> 16) * 0x4000 + (int(symbols["slot_start"], 16) & 0x3FFF)}), encoding="utf-8")
    print("%s: %.1f MB" % (OUT, sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 1e6))


if __name__ == "__main__":
    main()
