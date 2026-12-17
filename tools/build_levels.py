import os
import sys
import glob
import re
import subprocess
import json
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gd_objects import ROWS_BELOW

REPO_ROOT = Path(__file__).resolve().parent.parent
TMX_DIR = REPO_ROOT / "levels" / "chr_data" / "tmx"
LEVEL_DATA_DIR = REPO_ROOT / "levels" / "level_data"
SRC_DIR = REPO_ROOT / "src"
SPRITES_DIR = SRC_DIR / "sprites"
LEVELS_DIR = SRC_DIR / "levels"
ASSETS_C_PATH = SRC_DIR / "assets.c"

# What a level is called, where it is listed and what it plays are the TMX's map properties
MENUS = ("Main", "Extra")                 # the "Menu" property; the game lists them in this order
TITLE_LETTERS = {"Main": 21, "Extra": 18}  # what fits on each menu
# the "Difficulty" property: the face on the menus (src/graphics/difficulty_faces.h order)
DIFFICULTIES = ("Auto", "Easy", "Normal", "Hard", "Harder", "Insane", "Demon", "Insane Demon", "NA", "Easy Demon")
NUM_SAVE_SLOTS = 64                       # include/save_manager.h NUM_SAVE_LEVELS
FUR_DIR = REPO_ROOT / "music" / "Furnace"
MENU_SONGS = {"menuloop", "menu", "menutheme"}   # the menu theme, no level plays it
NOT_LEVEL_SONGS = MENU_SONGS | {"songtemplate"}
def orbs_without_rings(root):
    """True when the level's orbs get their rings by sprite on CGB (include/player.h LEVEL_ORB_RINGS,
    tools/level_objects.py sprite_rings)"""
    import level_objects
    return level_objects.sprite_rings(root) is not None


def level_settings(tmx_path):
    """(BG colour, ground colour, level flags) from the TMX: the colours are positions in the level's
    colour table (tools/level_colours.py); flags (include/player.h): 1 the cube falls up to 7 px a
    frame (map property Max fall), 2 the orbs' rings are drawn by sprite"""
    import level_colours
    root = ET.parse(tmx_path).getroot()
    props = {p.get('name'): p.get('value') for p in root.findall('properties/property')}
    def colour(name):
        return level_colours.slot(tmx_path, props.get(name, level_colours.DEFAULT_LEVEL))
    flags = (1 if props.get('Max fall') == '7' else 0) | (2 if orbs_without_rings(root) else 0)
    return colour('BG colour'), colour('Ground colour'), flags


def norm_name(s):
    return re.sub(r'[^a-z0-9]', '', s.lower())

def song_files():
    """The songs a level can play: {normalised name: [name in Tiled, its .fur]} (music/Furnace)"""
    found = {}
    for p in sorted(FUR_DIR.glob("*.fur"), key=lambda p: p.name.lower()):
        if norm_name(p.stem) not in NOT_LEVEL_SONGS:
            found[norm_name(p.stem)] = [p.stem, p]
    return found

def update_song_list():
    """The Song dropdown in Tiled: the songs in the music folders"""
    path = TMX_DIR.parent / "pocket_dash.tiled-project"
    with path.open(encoding="utf-8", newline="") as f:
        text = f.read()
    project = json.loads(text)
    values = ["none"] + sorted((s[0] for s in song_files().values()), key=str.lower)
    song_type = next(t for t in project["propertyTypes"] if t["name"] == "Song")
    if song_type["values"] != values:
        song_type["values"] = values
        nl = "\r\n" if "\r\n" in text else "\n"
        with path.open("w", encoding="utf-8", newline="") as f:
            f.write(json.dumps(project, indent=4).replace("\n", nl) + nl)

def format_title(stem):
    return stem.replace("_", " ").replace("-", " ").upper()

def make_c_ident(name):
    return re.sub(r'[^a-zA-Z0-9_]', '_', name.lower())

def get_map_dimensions(tmx_path):
    tree = ET.parse(tmx_path)
    root = tree.getroot()
    width = int(root.attrib.get('width', 0))
    height = int(root.attrib.get('height', 0)) - ROWS_BELOW
    import level_objects
    if level_objects.is_object_tmx(root):
        width += level_objects.GO.END_WALL_COLS   # the end wall the build adds
    return width, height

def compiled_level(tmx_path):
    """(grid, novel, bold, sgb) of tools/level_objects.py compile_tmx, None: not a level made of objects
    (a job of tools/build_cache.py)"""
    import level_objects
    if not level_objects.is_object_tmx(ET.parse(tmx_path).getroot()):
        return None
    novel, bold, sgb = {}, {}, {}
    return level_objects.compile_tmx(Path(tmx_path), novel, bold, sgb), novel, bold, sgb

def compile_levels(tmx_files):
    """{TMX: its compiled_level}"""
    import build_cache
    gfx = REPO_ROOT / "levels" / "chr_data"
    tools = build_cache.tool_key("level_objects", [
        *(REPO_ROOT / "include").glob("famidash_metatiles*.c"), REPO_ROOT / "include" / "famidash_sprites.h",
        SRC_DIR / "player.c", SPRITES_DIR / "famidash_sprites.c", *(gfx / "game_art").glob("*.png"),
        *(gfx / "game_art").glob("*.chr"), *(REPO_ROOT / "levels" / "objects").rglob("*.chr"),
        *(gfx / "objects" / "art").glob("*.png")])
    jobs = [(p.stem.lower() + build_cache.digest(p.read_bytes()), compiled_level, (p,)) for p in tmx_files]
    return dict(zip(tmx_files, build_cache.run_all("level", tools, jobs)))

def export_binary_map(tmx_path, out_bin_path, compiled=None):
    tree = ET.parse(tmx_path)
    root = tree.getroot()

    width = int(root.attrib['width'])
    height = int(root.attrib['height']) - ROWS_BELOW   # the level's rows

    import level_objects
    novel, bold, sgb = {}, {}, {}
    compiled = compiled or compiled_level(tmx_path)
    if compiled:
        # a level made of objects (tools/level_objects.py): their Famidash metatiles, and metatiles
        # of its own for the cells Famidash has none for (tools/compose.py)
        grid, novel, bold, sgb = compiled
        width += level_objects.GO.END_WALL_COLS   # its end wall
    else:
        grid = old_format_grid(root, tmx_path, width, height)
    # the level's own metatiles, for tools/build_bg_tiles.py: id -> CGB quarters, DMG quarters,
    # collision (a quarter: 64 pixels, or null = empty)
    side = Path(out_bin_path).with_name(Path(out_bin_path).stem + "_novel.json")
    if novel:
        side.write_text(json.dumps({str(m): {"cgb": v[0], "dmg": v[1], "col": v[2], "pal": v[3], "spin": v[4], "hide": v[5], "dmg_at": v[6] if len(v) > 6 else None, "cgb_at": v[7] if len(v) > 7 else None, "pal_at": v[8] if len(v) > 8 else None} for m, v in sorted(novel.items())}))
    elif side.exists():
        side.unlink()
    # the DMG tiles with thicker spike borders (BOLD SPIKES): [the tile's 64 colours, the bold one's];
    # and their SGB versions, the same way
    for kind, pairs in (("bold", bold), ("sgb", sgb)):
        side = Path(out_bin_path).with_name("%s_%s.json" % (Path(out_bin_path).stem, kind))
        if pairs:
            side.write_text(json.dumps(sorted(["".join(str(int(v)) for v in px) for px in pair] for pair in pairs.items()), indent=0))
        elif side.exists():
            side.unlink()

    # Maps are MAP_ROWS tall, bottom-aligned: shorter maps get empty rows on top, taller ones
    # lose their top rows
    crop_height = MAP_ROWS
    start_y = max(0, height - crop_height)
    cropped_grid = grid[start_y:height]

    while len(cropped_grid) < crop_height:
        cropped_grid.insert(0, [0] * width)

    os.makedirs(out_bin_path.parent, exist_ok=True)
    with open(out_bin_path, 'wb') as f:
        for x in range(width):
            for y in range(crop_height):
                f.write(bytes([cropped_grid[y][x] & 0xFF]))


def old_format_grid(root, tmx_path, width, height):
    """The metatile rows of a Famidash-format TMX (one layer of metatiles)"""
    bg_layer = None
    for layer in root.findall('layer'):
        if layer.get('name') in ['Tile Layer 1', 'background', 'BG', 'Level']:
            bg_layer = layer
            break
    if bg_layer is None:
        bg_layer = root.find('layer')

    data_el = bg_layer.find('data')
    if data_el is None or data_el.get('encoding') != 'csv':
        raise ValueError(f"Expected CSV encoding in {tmx_path}")

    csv_text = data_el.text.strip()
    raw_tiles = [int(x.strip()) for x in csv_text.split(',') if x.strip()]

    grid = []
    for y in range(height):
        row = raw_tiles[y * width : (y + 1) * width]
        row_0based = [(tid - 1 if tid > 0 else 0) for tid in row]
        grid.append(row_0based)
    return grid

# A map is MAP_ROWS rows tall, stored column by column (MAP_ROWS bytes per column), in chunks of
# MAP_BANK_COLS columns (16 KB, a whole ROM bank), one chunk per bank, in consecutive banks.
# Must match MAP_ROWS / MAP_BANK_COLS in include/collision.h.
MAP_ROWS = 64
MAP_BANK_COLS = 16384 // MAP_ROWS
MAP_HALF = MAP_ROWS // 2     # pair_maps
MAP_MAX_COLS = 4095          # the camera is a 16-bit pixel position
FIRST_MAP_BANK = 30
LEVEL_SHORT_MAP = 4          # include/player.h
LAST_BANK = 255


def used_banks(generated=()):
    """Banks of everything this script does not regenerate (#pragma bank in src/, except the
    level maps in src/levels/ and the `generated` files: the levels' sprite lists and songs)."""
    used = set()
    generated = {Path(g).resolve() for g in generated}
    for p in SRC_DIR.rglob("*.c"):
        if p.parent == LEVELS_DIR or p.resolve() in generated:
            continue
        m = re.search(r'^#pragma\s+bank\s+(\d+)', p.read_text(errors="ignore"), re.M)
        if m and int(m.group(1)) != 255:   # 255: auto-banked at link time (the Furnace songs)
            used.add(int(m.group(1)))
    return used


def map_chunks(width):
    return (width + MAP_BANK_COLS - 1) // MAP_BANK_COLS


def allocate_banks(count, start, taken):
    """First run of `count` consecutive free banks at or after `start`, then the gaps lower down."""
    for first in (start, 2):
        for b in range(first, LAST_BANK - count + 2):
            if not taken & set(range(b, b + count)):
                return b
    raise SystemExit("no %d consecutive free ROM banks for a level map" % count)


def map_top_is_empty(data):
    """Nothing in rows 0..MAP_HALF - 1: those rows need no ROM, two such maps fit in one"""
    return not any(any(data[c:c + MAP_HALF]) for c in range(0, len(data), MAP_ROWS))


def pair_maps(levels):
    """Two levels with an empty upper half share their banks: one's lower half is where the other's
    upper half would be. Similar widths go together. Sets "map_in" (the level whose files and
    banks hold the map) and "map_guest" (the level in this one's upper half, or None)"""
    for l in levels:
        l["map_in"], l["map_guest"] = l, None
    short = sorted((l for l in levels if l["short_map"]), key=lambda l: (-l["width"], l["ident"]))
    for host, guest in zip(short[::2], short[1::2]):
        host["map_guest"], guest["map_in"] = guest, host


def write_map_wrappers(level, first_bank):
    """level_<short>.c holds the first chunk; level_<short>_<k>.c chunk k (k >= 1). Returns the
    files written."""
    ident, short_name, guest = level["ident"], level["short_name"], level["map_guest"]
    data = level["map_data"]
    if guest:
        assert map_top_is_empty(data) and map_top_is_empty(guest["map_data"])
        assert len(guest["map_data"]) <= len(data)
        both = bytearray(data)
        for c in range(0, len(guest["map_data"]), MAP_ROWS):
            both[c:c + MAP_HALF] = guest["map_data"][c + MAP_HALF:c + MAP_ROWS]
        data = bytes(both)
    chunks = map_chunks(level["width"])
    files = []
    for k in range(chunks):
        if chunks == 1 and not guest:
            bin_name = f"{ident}.bin"
        else:
            bin_name = f"{ident}_{k}.bin"
            (LEVEL_DATA_DIR / bin_name).write_bytes(data[k * MAP_BANK_COLS * MAP_ROWS:(k + 1) * MAP_BANK_COLS * MAP_ROWS])
        c_path = LEVELS_DIR / (f"level_{short_name}.c" if k == 0 else f"level_{short_name}_{k}.c")
        sym = f"{ident}_map" if k == 0 else f"{ident}_map_{k}"
        with open(c_path, 'w') as f:
            f.write(f"#pragma bank {first_bank + k}\n")
            f.write('#include <gbdk/incbin.h>\n\n')
            if k == 0 and chunks > 1:
                f.write(f"// Columns 0..{MAP_BANK_COLS - 1}; the rest are in level_{short_name}_1.c.. "
                        "(next banks, same address)\n")
            elif k:
                f.write(f"// Columns {k * MAP_BANK_COLS}.. of {ident} (read through {ident}_map's address)\n")
            if guest:
                f.write(f"// Rows 0..{MAP_HALF - 1} of each column are rows {MAP_HALF}..{MAP_ROWS - 1} of {guest['ident']}\n")
            f.write(f'INCBIN({sym}, "levels/level_data/{bin_name}")\n')
            f.write(f'INCBIN_EXTERN({sym})\n')
        files += [c_path.name, bin_name]
    return files


# Famidash puts a diamond decoration (deco 50 / 51) on some big saw centres; the saw art has its
# own hub, so those are dropped. Metatile 120 is the big saw centre in levels with big saws.
BIG_SAW_PARTS = {116, 117, 118, 119, 121, 122, 123, 124}
SAW_CENTER_MT = 120


def saw_centre_deco(map_bytes):
    if not BIG_SAW_PARTS & set(map_bytes):
        return None

    def skip(x, y, obj):
        if obj not in (50, 51):
            return False
        i = (x // 16) * MAP_ROWS + y // 16
        return i < len(map_bytes) and map_bytes[i] == SAW_CENTER_MT
    return skip


def generate_level_colours_c(levels):
    """src/level_colours.c: each level's colour table (bank 15, with src/famidash_bg.c), game_levels order"""
    import level_colours
    out = ['// Auto-generated by tools/build_levels.py - DO NOT EDIT DIRECTLY', '#pragma bank 15', '',
           '#include "level_colours.h"', '']
    for lvl in levels:
        out.append(level_colours.c_table(lvl["ident"], lvl["tmx"]))
    out.append('const level_colour_t * const level_colours[] = {')
    out += [f'    {lvl["ident"]}_colours,' for lvl in levels]
    out += ['};', '']
    (SRC_DIR / "level_colours.c").write_text(chr(10).join(out), encoding="utf-8", newline=chr(10))


def generate_assets_c(levels):
    generate_level_colours_c(levels)
    with open(ASSETS_C_PATH, 'w') as f:
        f.write('// Auto-generated by tools/build_levels.py - DO NOT EDIT DIRECTLY\n')
        f.write('#include <gbdk/incbin.h>\n')
        f.write('#include "assets.h"\n')
        f.write('#include "bg_tiles.h"\n\n')

        f.write('BANKREF(game_levels)\n')
        f.write('BANKREF_EXTERN(chr_gb)\n')
        f.write('extern const uint8_t chr_gb_tiles[];\n')
        f.write('extern const uint8_t chr_gb_tiles_rev[];\n\n')

        # External map declarations
        f.write('// External map data definitions from level files\n')
        for lvl in levels:
            ident = lvl["ident"]
            if lvl["map_in"] is lvl:
                f.write(f'BANKREF_EXTERN({ident}_map)\n')
                f.write(f'extern const uint8_t {ident}_map[];\n')
        f.write('\n')

        # External sprite declarations
        f.write('// External sprite data definitions\n')
        for lvl in levels:
            ident = lvl["ident"]
            f.write(f'extern const SpDef {ident}_sp[];\n')
            f.write(f'extern const SpDef {ident}_sp_dmg[];\n')
            f.write(f'BANKREF_EXTERN({ident}_sp)\n')
        f.write('\n')

        # Level struct definitions
        f.write('// Level definitions with dimensions and bank info\n')
        for lvl in levels:
            ident = lvl["ident"]
            f.write(f'const Level level_{lvl["short_name"]} = {{\n')
            f.write(f'  "{lvl["title"]}",\n')
            f.write('  chr_gb_tiles,\n')
            f.write('  chr_gb_tiles_rev,\n')
            map_in = lvl["map_in"]["ident"]
            f.write(f'  {map_in}_map' + (f' - {MAP_HALF}' if map_in != ident else '') + ',\n')
            f.write(f'  BG_BASE_TILE_COUNT, {lvl["width"]}, {lvl["height"]}, 0, 0,\n')
            f.write(f'  BANK({map_in}_map),\n')
            f.write(f'  {ident}_sp,\n')
            f.write(f'  BANK({ident}_sp),\n')
            f.write(f'  {ident}_sp_dmg,\n')
            f.write(f'  {lvl["map_top"]},\n')
            f.write(f'  {lvl["bg_color"]},\n')
            f.write(f'  {lvl["g_color"]},\n')
            f.write(f'  {lvl["max_fall_7"]}\n')
            f.write('};\n\n')

        # game_levels array
        f.write('// Global level list used by the menu and gameplay systems\n')
        f.write('const Level* const game_levels[] = {\n')
        for lvl in levels:
            f.write(f'  &level_{lvl["short_name"]},\n')
        f.write('};\n')
        f.write('const uint8_t MAX_LEVELS = sizeof(game_levels) / sizeof(game_levels[0]);\n\n')

        # the main levels (the level select of PLAY) come first, then the extra ones (the wrench)
        n_main = sum(1 for l in levels if not l["extra"])
        n_extra = sum(1 for l in levels if l["extra"])
        assert all(not l["extra"] for l in levels[:n_main])
        assert all(l["extra"] for l in levels[n_main:n_main + n_extra])
        f.write(f'const uint8_t NUM_MAIN_LEVELS = {n_main};\n')
        f.write(f'const uint8_t NUM_EXTRA_LEVELS = {n_extra};\n\n')

        # save slots: a level keeps its slot when the level order changes
        f.write('// Save slot of each level (game_levels order)\n')
        f.write('const uint8_t level_save_slot[] = {\n')
        for lvl in levels:
            f.write(f'  {lvl["save_slot"]}u, // level_{lvl["short_name"]}\n')
        f.write('};\n\n')

        f.write('// Difficulty face of each level (game_levels order; difficulty_faces.h)\n')
        f.write('const uint8_t level_difficulty[] = {\n')
        for lvl in levels:
            f.write(f'  {lvl["difficulty"]}u, // level_{lvl["short_name"]}\n')
        f.write('};\n')

def map_properties(stem):
    return {p.get("name"): p.get("value") for p in ET.parse(TMX_DIR / (stem + ".tmx")).getroot().findall("properties/property")}

@lru_cache(maxsize=None)
def level_info(stem):
    """The level's map properties: menu, order, title, song (None: silent), save (None: not given yet)"""
    props = map_properties(stem)

    def number(name, default):
        value = props.get(name)
        if value is None:
            return default
        if not value.strip().isdigit():
            raise SystemExit(f"Level '{stem}': the {name} property has to be a number, not '{value}'.")
        return int(value)
    menu = props.get("Menu") or "Extra"
    if menu not in MENUS:
        raise SystemExit(f"Level '{stem}': the Menu property has to be Main or Extra, not '{menu}'.")
    title = re.sub(r"[^A-Z0-9 ]", "", (props.get("Title") or "").upper())[:TITLE_LETTERS[menu]].strip()
    song = (props.get("Song") or "").strip()
    difficulty = (props.get("Difficulty") or "NA").strip()
    if difficulty not in DIFFICULTIES:
        raise SystemExit(f"Level '{stem}': the Difficulty property has to be one of {', '.join(DIFFICULTIES)}, not '{difficulty}'.")
    return {"menu": menu, "order": number("Order", 999), "save": number("Save slot", None),
            "title": title or format_title(stem)[:TITLE_LETTERS[menu]],
            "difficulty": DIFFICULTIES.index(difficulty),
            "song": None if song.lower() in ("", "none") else song}

def level_files():
    """The levels' TMX files in game order (a level's index is its position here)."""
    tmx_files = [p for p in TMX_DIR.glob("*.tmx") if p.stem.lower() != "template"]
    for p in tmx_files:
        if re.search(r"_\d+$", p.stem):     # the build names a long level's pieces like that
            raise SystemExit(f"Level file name '{p.name}' can't end in _ and a number.")

    def sort_key(p):
        info = level_info(p.stem.lower())
        return (MENUS.index(info["menu"]), info["order"], p.stem.lower())

    return sorted(tmx_files, key=sort_key)

def level_title(stem):
    return level_info(stem)["title"]

def level_song(stem):
    """The song this level plays (the name of its file in the music folders), or None"""
    return level_info(stem)["song"]

def write_save_slot(tmx_path, slot):
    with tmx_path.open(encoding="utf-8", newline="") as f:
        text = f.read()
    nl = "\r\n" if "\r\n" in text else "\n"
    line = f' <property name="Save slot" type="int" value="{slot}"/>{nl}'
    end, first_tileset = text.find(" </properties>"), text.find("<tileset")
    if end != -1 and end < first_tileset:
        text = text[:end] + " " + line + text[end:]
    else:                                 # no map properties at all
        at = text.index(">", text.index("<map")) + 1 + len(nl)
        text = text[:at] + f" <properties>{nl} {line} </properties>{nl}" + text[at:]
    with tmx_path.open("w", encoding="utf-8", newline="") as f:
        f.write(text)

def give_save_slots():
    """A level keeps its save slot for good, whatever happens to the order: one without any gets
    the lowest free slot, written in its TMX"""
    files = level_files()
    owner = {}
    for p in files:
        slot = level_info(p.stem.lower())["save"]
        if slot is None:
            continue
        if slot >= NUM_SAVE_SLOTS:
            raise SystemExit(f"Level '{p.stem}': the Save slot property goes up to {NUM_SAVE_SLOTS - 1}, not {slot}.")
        if slot in owner:
            raise SystemExit(f"Levels '{owner[slot]}' and '{p.stem}' both have Save slot {slot}. "
                             "Delete the property from one of them and build again: it gets a free one.")
        owner[slot] = p.stem
    for p in files:
        if level_info(p.stem.lower())["save"] is None:
            slot = next((s for s in range(NUM_SAVE_SLOTS) if s not in owner), None)
            if slot is None:
                raise SystemExit(f"All {NUM_SAVE_SLOTS} save slots are taken, so '{p.stem}' can't have one.")
            owner[slot] = p.stem
            write_save_slot(p, slot)
            print(f"Level {p.stem}: gets save slot {slot}")
    level_info.cache_clear()

def build_all():
    print("=== Pocket Dash Automated Level Pipeline ===")

    os.makedirs(LEVEL_DATA_DIR, exist_ok=True)
    os.makedirs(SPRITES_DIR, exist_ok=True)
    os.makedirs(LEVELS_DIR, exist_ok=True)

    update_song_list()
    give_save_slots()
    tmx_files = level_files()
    print(f"Found {len(tmx_files)} level(s): {[p.stem for p in tmx_files]}")

    levels_info = []
    songs = song_files()

    idents = [make_c_ident(p.stem.lower()) for p in tmx_files]
    taken = used_banks([SPRITES_DIR / f"{i}_sprites.c" for i in idents])
    next_map_bank = FIRST_MAP_BANK
    BASE_SPRITE_BANK = 100
    # one bank per level's sprite list, from BASE_SPRITE_BANK (before the maps take banks)
    sprite_banks = []
    for _ in tmx_files:
        sprite_banks.append(allocate_banks(1, sprite_banks[-1] + 1 if sprite_banks else BASE_SPRITE_BANK, taken))
        taken.add(sprite_banks[-1])

    sys.path.insert(0, str(REPO_ROOT / "tools"))
    from tmx2sprites import extract_portals

    compiled = compile_levels(tmx_files)
    for idx, tmx_path in enumerate(tmx_files):
        stem = tmx_path.stem.lower()
        ident = make_c_ident(stem)
        sprite_bank = sprite_banks[idx]
        info = level_info(stem)
        title = info["title"]
        short_name = ident
        save_slot = info["save"]

        print(f"\n[{idx+1}/{len(tmx_files)}] Processing {title} ({stem})...")

        out_bin = LEVEL_DATA_DIR / f"{ident}.bin"
        export_binary_map(tmx_path, out_bin, compiled[tmx_path])
        width, height = get_map_dimensions(tmx_path)
        if width > MAP_MAX_COLS:
            raise SystemExit(f"{stem}: {width} columns, the maximum is {MAP_MAX_COLS}")
        print(f"  - Map binary: {out_bin.name} ({width}x{MAP_ROWS} metatiles, TMX height {height})")

        out_sprites_c = SPRITES_DIR / f"{ident}_sprites.c"
        extract_portals(str(tmx_path), str(out_sprites_c), ident, sprite_bank,
                        skip=saw_centre_deco(out_bin.read_bytes()))
        print(f"  - Sprites: {out_sprites_c.name} (Bank {sprite_bank})")

        song = info["song"]
        song_key = norm_name(song) if song else None
        if song and song_key not in songs:
            raise SystemExit(f"Level '{stem}': there's no song called '{song}'. Pick one from the Song property in Tiled.")
        print(f"  - Music: {song or 'silent'} (Furnace)")

        bg_color, g_color, max_fall_7 = level_settings(TMX_DIR / f"{stem}.tmx")
        map_data = out_bin.read_bytes()
        short_map = map_top_is_empty(map_data)

        levels_info.append({
            "stem": stem,
            "tmx": TMX_DIR / f"{stem}.tmx",
            "ident": ident,
            "extra": info["menu"] == "Extra",
            "short_name": short_name,
            "save_slot": save_slot,
            "difficulty": info["difficulty"],
            "title": title,
            "width": width,
            "height": MAP_ROWS,
            "map_top": max(0, MAP_ROWS - height),
            "map_data": map_data,
            "short_map": short_map,
            "sprite_bank": sprite_bank,
            "bg_color": bg_color,
            "g_color": g_color,
            "max_fall_7": max_fall_7 | (LEVEL_SHORT_MAP if short_map else 0)
        })

    print("\nLevel maps:")
    pair_maps(levels_info)
    wanted = set()
    for lvl in levels_info:
        if lvl["map_in"] is not lvl:
            continue
        chunks = map_chunks(lvl["width"])
        map_bank = allocate_banks(chunks, next_map_bank, taken)
        taken |= set(range(map_bank, map_bank + chunks))
        next_map_bank = map_bank + chunks
        wanted.update(write_map_wrappers(lvl, map_bank))
        print(f"  - level_{lvl['short_name']}.c: bank {map_bank}" + (f"..{map_bank + chunks - 1}" if chunks > 1 else "")
              + (f", shared with {lvl['map_guest']['ident']}" if lvl["map_guest"] else ""))

    # src/levels/ only holds generated map wrappers: drop those that are gone (and their chunks)
    for p in list(LEVELS_DIR.glob("level_*.c")) + list(LEVEL_DATA_DIR.glob("*_[0-9]*.bin")):
        if p.name not in wanted and re.search(r"_\d+$", p.stem if p.suffix == ".bin" else p.stem + "_0"):
            print(f"Removing stale {p.name}")
            p.unlink()

    # Furnace songs: music/Furnace/*.fur, each level's is its Song property
    print("\nConverting Furnace songs (music/Furnace)...")
    import convert_furnace
    convert_furnace.convert([p.stem.lower() for p in tmx_files])

    print("\nGenerating src/assets.c...")
    generate_assets_c(levels_info)

    if (REPO_ROOT / "endStart_02.ogg").exists():
        print("Converting level complete SFX...")
        subprocess.run([sys.executable, "tools/convert_end_sfx.py"], cwd=str(REPO_ROOT), check=True)

    # Background tiles of every level, from levels/chr_data/game_art/bg_tiles.png (needs assets.c)
    print("Building level background tiles from bg_tiles.png...")
    subprocess.run([sys.executable, "tools/build_bg_tiles.py"], cwd=str(REPO_ROOT), check=True)

    # Gameplay sprite tiles, from levels/chr_data/game_art/sprite_tiles.png
    print("Building sprite tiles from sprite_tiles.png...")
    subprocess.run([sys.executable, "tools/build_sprite_tiles.py"], cwd=str(REPO_ROOT), check=True)

    # The sky and ground each level shows in Tiled, coloured by its triggers
    subprocess.run([sys.executable, "tools/level_previews.py"], cwd=str(REPO_ROOT), check=True)

    import build_cache
    build_cache.clean()

    print("\n=== Level Pipeline Completed Successfully! ===")

if __name__ == "__main__":
    from keep_mtimes import keep_unchanged
    with keep_unchanged():
        build_all()
