"""Packs the game for the web level editor (PocketTile, a fork of Nerdboy's FamiTile): the ROM kit, the
level art and the game's levels, in the editor's pocketdash/ folder.

    python tools/slot/make_web.py [editor's folder]     (needs tools/slot/make_kit.py first)

The editor's folder: ../pocketdash-editor when not given.
"""
import gzip
import json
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
SYMBOLS = ("setting_music_fix", "fur_zalt", "bg_gdma_shown", "cam_px", "cam_py", "player", "attempt_count", "current_state")   # what the editor reads while playing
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
    (OUT / "game.json").write_text(json.dumps({
        "tiles": where, "names": names, "levels": levels(), "shades": {**level_colours.SHADES, **BG_MODE_A},
        "songs": [s for s in (KIT.parent / "songs.txt").read_text(encoding="utf-8").splitlines() if s.strip()],
        "symbols": {s: int(symbols[s], 16) & 0xFFFF for s in SYMBOLS}}), encoding="utf-8")
    print("%s: %.1f MB" % (OUT, sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 1e6))


if __name__ == "__main__":
    main()
