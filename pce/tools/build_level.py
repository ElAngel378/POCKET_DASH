#!/usr/bin/env python3
"""Builds pce/bin/PDLEVEL.pce, the scrolling test ROM: one level with its music.

    python pce/tools/build_level.py [level]
"""
import re
import sys

import level_art as A
import level_compile as C
from build_jukebox import OUT, PAGE, PCE, SONGS, byte_lines, font, glyphs, link, pack_songs

FIRST = 1                       # bank 0 is the code
V_SATB = C.V_GROUND + 24 * 16
V_FIGURES = V_SATB + 0x100
LABELS = ("CP", "U ", "MA", "X ", "DR")
WHITE = [0, 0, 0x1FF, 0x1FF]


def figures():
    """16 x 16 sprites, two characters each: 00 to 99, then LABELS"""
    f = font()
    out = bytearray()
    for text in [f"{i:02}" for i in range(100)] + list(LABELS):
        a, b = (f[g * 16:g * 16 + 16] for g in glyphs(text))
        for k in (0, 1, None, None):                    # bit planes, right half first
            for y in range(16):
                out += bytes([b[y * 2 + k], a[y * 2 + k]] if k is not None and y < 8 else [0, 0])
    return bytes(out)


def bank(data):
    return bytes(data) + bytes(-len(data) % PAGE)


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "stereomadness"
    OUT.mkdir(parents=True, exist_ok=True)
    c = C.compile_level(name)
    if len(c["tiles"]) > PAGE:
        raise SystemExit("more than 512 object tiles: the engine maps one bank of them")
    props = {p.get("name"): p.get("value") for p in A.ET.parse(A.TMX / f"{name}.tmx").getroot().findall("properties/property")}
    song = next((f for f in SONGS.glob("*.fur") if re.sub(r"\W|_", "", f.stem).lower() == re.sub(r"\W|_", "", props["Song"]).lower()), None)
    if song is None:
        raise SystemExit(f"no song {props['Song']}")
    hues = b"".join(x.to_bytes(2, "little") + b"".join(v.to_bytes(2, "little") for v in p) for x, p in c["colours"])
    hues += b"\xff\xff"
    parts = {"STRIP_BANK": C.back_strips(), "TILE_BANK": c["tiles"], "EXTRA_BANK": c["ground"] + figures(),
             "HUE_BANK": hues, "COLUMN_BANK": b"".join(c["cols"])}
    rom, inc = bytearray(), ""
    for k, d in parts.items():
        inc += f"{k} = {FIRST + len(rom) // PAGE}\n"
        rom += bank(d)
    songs, text, wave_bank, _ = pack_songs([song], FIRST + len(rom) // PAGE)
    rom += songs

    view = 224
    inc += "".join(f"{k} = {v}\n" for k, v in {
        "SONG": 0, "WIDTH": c["width"], "MAP_ROWS": c["rows"], "SCREEN_ROWS": view // 8 + 1, "PLAYER_X": C.PLAYER_X,
        "GROUND_Y": (c["rows"] - C.GROUND_ROWS) * 8, "CAM_BOTTOM": c["rows"] * 8 - view, "CAM_END": (c["width"] - 6) * 8 - 256 + 16,
        "PAL_BYTES": 2 * len(c["colours"][0][1]), "V_SKY": C.V_SKY, "V_GROUND": C.V_GROUND, "V_SATB": V_SATB,
        "V_FIGURES": V_FIGURES, "GROUND_BYTES": len(c["ground"]), "FIGURE_BYTES": len(figures())}.items())
    (OUT / "level.inc").write_text(inc)
    text += '.export strip_lo, strip_hi, blank, slot_lo, slot_hi, sprites, sprites_end\n'
    strips = [0x4000 + i * 192 for i in range(64)]
    slots = [C.V_SLOTS + i * 16 for i in range(C.SLOTS)]
    for n, v in (("strip_lo", [x & 255 for x in strips]), ("strip_hi", [x >> 8 for x in strips]), ("slot_lo", [x & 255 for x in slots]),
                 ("slot_hi", [x >> 8 for x in slots]), ("blank", c["blank"]), ("sprites", [b for x in WHITE for b in (x & 255, x >> 8)])):
        text += f"{n}:\n{byte_lines(v)}\n"
    text += "sprites_end:\n"
    text += ".import pass, pieces\n.export block_lo, block_hi, piece_lo, piece_hi\n"
    for n, at, count in (("block", "pass + i * 15 + i / 32 * 3", C.SLOTS), ("piece", "pieces + i * 16", 48)):
        for half in ("lo", "hi"):
            text += f"{n}_{half}:\n.repeat {count}, i\n        .{half}bytes {at}\n.endrepeat\n"
    (OUT / "level_tables.s").write_text(text)
    used, size = link("PDLEVEL", (PCE / "src/level.s", PCE / "src/music.s", OUT / "level_tables.s"), rom, wave_bank)
    print(f"{name}: {used} KB of a {size} KB card; map {sum(map(len, c['cols'])) // 1024} KB, {len(c['tiles']) // 16} object tiles, "
          f"colours {len(hues) // 1024} KB, music {len(songs) // 1024} KB, at most {c['busiest']} slots")


if __name__ == "__main__":
    main()
