"""Packs the web page: web/ with the ROM kit, the level art and the game's levels, in web_site/.

    python tools/slot/make_web.py            (needs tools/slot/make_kit.py first)
    python tools/slot/make_web.py --serve    and opens it at http://localhost:8765
"""
import gzip
import http.server
import json
import re
import shutil
import sys
import webbrowser
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent.parent
GFX = ROOT / "levels" / "chr_data"
OUT = ROOT / "web_site"
KIT = ROOT / "temp_slot" / "slot_kit.zip"
PORT = 8765
SHEET_W = 512


def art():
    """Both tilesets' pictures on one sheet, and where each is: {tileset: {tile: [x, y, w, h]}}"""
    pictures = []
    for name in ("gd_objects", "sprites"):
        path = GFX / "objects" / (name + ".tsx")
        for t in ET.parse(path).getroot().findall("tile"):
            pictures.append((name, int(t.get("id")), Image.open(path.parent / t.find("image").get("source")).convert("RGBA")))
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
    return where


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


def serve():
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a):
            super().__init__(*a, directory=str(OUT))

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def log_message(self, *a):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print("Pocket Dash page: http://localhost:%d   (Ctrl+C stops it)" % PORT, flush=True)
    if "--no-open" not in sys.argv:
        webbrowser.open("http://localhost:%d" % PORT)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def main():
    if not KIT.exists():
        sys.exit("No kit yet: run  python tools/slot/make_kit.py  first.")
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(ROOT / "web", OUT)
    shutil.copyfile(KIT, OUT / "slot_kit.zip")
    shutil.copyfile(ROOT / "tools" / "slot" / "slot_patch.py", OUT / "slot_patch.py")
    rows = int(re.search(r"^ROWS_BELOW = (\d+)", (ROOT / "tools" / "gd_objects.py").read_text(encoding="utf-8"), re.M).group(1))
    (OUT / "game.json").write_text(json.dumps({"tiles": art(), "levels": levels(), "rowsBelow": rows}), encoding="utf-8")
    print("web_site: %.1f MB" % (sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 1e6))
    if "--serve" in sys.argv:
        serve()


if __name__ == "__main__":
    main()
