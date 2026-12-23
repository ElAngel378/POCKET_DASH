"""The level slot: what tools/build_levels.py makes of ONE level, for the ROM with a single level
(make_kit.py) and for writing a level into that ROM (slot_patch.py). Both run the normal converter
through generate(), so they put the same data in the same banks."""
import re
import shutil
import sys
from pathlib import Path

NAME = "slot"                       # every level is called this inside the slot ROM
FIRST_SLOT_BANK = 100               # the level's data goes in banks 100..254, the songs below
TILE_BANK, TILE_BANKS = 180, 16     # the tile space always starts here (BS_TILE_BANK is in the code)
MIXED_BYTES, COLOURS, LIST_BYTES, NAME_BYTES = 256, 48, 512, 22    # room for what sits in the code's banks


class SlotError(Exception):
    """Something about the level to tell its maker"""


def reserve(tree):
    """The banks the converter must not use, as files it takes for sources"""
    folder = tree / "src" / "reserved"
    folder.mkdir(parents=True, exist_ok=True)
    for b in [*range(2, FIRST_SLOT_BANK), *range(TILE_BANK, TILE_BANK + TILE_BANKS)]:
        (folder / ("bank_%d.c" % b)).write_text("#pragma bank %d\n" % b)
    return folder


def load_tools(tree):
    """The tree's converter, without what one level doesn't need: other processes, a cache, the songs"""
    tools = str(tree / "tools")
    # loaded before (the web page converts again and again in one Python): they remember the last level
    for name in [n for n, m in sys.modules.items() if Path(getattr(m, "__file__", None) or "-").parent == tree / "tools"]:
        del sys.modules[name]
    if tools not in sys.path:
        sys.path.insert(0, tools)
    import build_levels as B
    assert Path(B.__file__).resolve().parent == (tree / "tools").resolve(), "another copy of the tools is loaded"
    import build_cache
    import build_bg_tiles
    import convert_furnace

    def run_all(kind, tools, jobs):
        return [f(*arguments) for _, f, arguments in jobs]

    class NoProcesses:
        @staticmethod
        def run(command, **_):
            if "tools/build_bg_tiles.py" in command:
                build_bg_tiles.main()
    build_cache.run_all, build_cache.tool_key, build_cache.clean = run_all, lambda *a: "", lambda: None
    convert_furnace.convert = convert_furnace.keep_level_songs
    B.subprocess = NoProcesses
    B.update_song_list = lambda: None
    B.FIRST_MAP_BANK = FIRST_SLOT_BANK
    names = (tree / "songs.txt").read_text(encoding="utf-8").splitlines()
    B.song_files = lambda: {B.norm_name(n): [n, None] for n in names}
    return B


def one(pattern, new, text, what):
    out, n = re.subn(pattern, new, text, count=1, flags=re.S)
    assert n == 1, "slot: %s not found" % what
    return out


def fixed_places(tree):
    """Gives the tables that share a bank with code a fixed size and a name the linker keeps"""
    src, gfx = tree / "src", tree / "src" / "graphics"

    def edit(path, change):
        text = path.read_text(encoding="utf-8")
        path.write_text(change(text), encoding="utf-8", newline="\n")

    edit(gfx / "bg_stream_tables.h", lambda t: one(r"#define BS_TILE_BANK \d+", "#define BS_TILE_BANK %d" % TILE_BANK,
                                                   t.replace("static const ", "const "), "BS_TILE_BANK"))
    pages = sorted(gfx.glob("bg_stream_tiles_*.c"))
    if len(pages) > TILE_BANKS:
        raise SlotError("The level has too many different tiles.")
    for p in pages:
        k = int(p.stem.rsplit("_", 1)[1])
        edit(p, lambda t: one(r"#pragma bank \d+", "#pragma bank %d" % (TILE_BANK + k), t, "bank"))

    def mixed(t):
        m = re.search(r"mixed_%s\[\] = \{(.*?)\};" % NAME, t, re.S)
        return ("// (tools/slot/slot_gen.py)\nconst uint8_t slot_mixed[%d] = {%s};\n"
                "static const uint8_t *const mixed_pals[] = { slot_mixed };\n" % (MIXED_BYTES, m.group(1) if m else " 0 "))
    edit(gfx / "quarter_pals_tables.h", mixed)
    edit(src / "level_colours.c", lambda t: one(r"static const level_colour_t %s_colours\[\]" % NAME,
                                                "const level_colour_t %s_colours[%d]" % (NAME, COLOURS), t, "colours"))

    def lists(t):
        for kind in ("cgb", "dmg"):
            t = one(r"static const uint8_t bg_%s_%s\[\]" % (kind, NAME), "const uint8_t bg_%s_%s[%d]" % (kind, NAME, LIST_BYTES), t, "list")
        return t
    edit(gfx / "bg_level_lists.c", lists)

    def tables(t):         # (a level without cells of its own has none: Famidash's are used)
        if "level_col_%s[256]" % NAME not in t:
            at = t.index("// levels with metatiles of their own")
            at = t.index("\n", at) + 1
            t = t[:at] + "".join("const uint8_t level_%s_%s[256] = { 0 };\n" % (k, NAME) for k in ("col", "pal")) + t[at:]
        return t
    edit(src / "level_collision.c", tables)

    def assets(t):
        title = re.search(r'const Level level_%s = \{\s*"([^"]*)"' % NAME, t).group(1)
        t = one(r'(const Level level_%s = \{\s*)"[^"]*"' % NAME, r"\1slot_name", t, "title")
        return one(r"const Level level_%s" % NAME, 'const char slot_name[%d] = "%s";\nconst Level level_%s' % (NAME_BYTES, title, NAME), t, "level")
    edit(src / "assets.c", assets)


def generate(tree, tmx):
    """Converts the level into the tree's src/. The tree: the project, or the part of it in the kit"""
    tree = Path(tree).resolve()
    maps = tree / "levels" / "chr_data" / "tmx"
    for p in maps.glob("*.tmx"):
        p.unlink()
    target = maps / (NAME + ".tmx")
    shutil.copyfile(tmx, target)
    # the only level: on the main menu, in the first save slot
    text = target.read_text(encoding="utf-8")
    for name, kind, value in (("Menu", "", "Main"), ("Order", ' type="int"', "0"), ("Save slot", ' type="int"', "0")):
        text = re.sub(r'\s*<property name="%s"[^>]*/>' % name, "", text)
        if " <properties>" not in text.split("<tileset")[0]:
            text = re.sub(r"(<map[^>]*>)", r"\1\n <properties>\n </properties>", text, count=1)
        text = text.replace("<properties>", '<properties>\n  <property name="%s"%s value="%s"/>' % (name, kind, value), 1)
    target.write_text(text, encoding="utf-8")
    for folder, pattern in (("src/graphics", "bg_stream_*_*.c"), ("src/graphics", "bg_stream_%s.c" % NAME),
                            ("src/levels", "level_*.c"), ("levels/level_data", "*")):
        for p in (tree / folder).glob(pattern):
            p.unlink()
    reserved = reserve(tree)
    B = load_tools(tree)
    B.level_info.cache_clear()
    try:
        B.build_all()
    finally:
        shutil.rmtree(reserved)
    fixed_places(tree)
