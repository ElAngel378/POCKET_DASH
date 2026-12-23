"""Builds the ROM with one level slot and the kit that writes levels into it (slot_patch.py).

    python tools/slot/make_kit.py [level.tmx] [folder]

Works in a copy of the project (temp_slot/ or the folder), so the game's own files stay as they are.
Makes slot_kit.zip and slot.gb there."""
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import slot_gen as G


def generated_stream(p):
    """A level's stream data (src/graphics/bg_stream.c and src/bg_stream_home.c are the code)"""
    return p.parent.name == "graphics" and p.name.startswith("bg_stream_") and p.suffix == ".c"


def copy_project(tree):
    files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "src", "include", "levels", "tools", "music", "makefile"],
                           cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    levels = {p.stem.lower() for p in (ROOT / "levels" / "chr_data" / "tmx").glob("*.tmx")}
    for f in files:
        p = Path(f)
        if p.suffix == ".tmx" or p.parts[:2] in (("src", "levels"), ("levels", "level_data")) or not (ROOT / f).exists():
            continue
        if p.stem.endswith("_sprites") and p.stem[:-len("_sprites")] in levels:
            continue
        if generated_stream(p):
            continue
        (tree / p).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / f, tree / p)
    for d in ("src/levels", "levels/level_data", "levels/chr_data/tmx", "bin", "temp"):
        (tree / d).mkdir(parents=True, exist_ok=True)
    songs = sorted((p.stem for p in (ROOT / "music" / "Furnace").glob("*.fur")), key=str.lower)
    sys.path.insert(0, str(ROOT / "tools"))
    (tree / "songs.txt").write_text("\n".join(s for s in songs if re.sub(r"[^a-z0-9]", "", s.lower()) not in
                                              ("menuloop", "menu", "menutheme", "songtemplate", "splash")), encoding="utf-8")


def main():
    level = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "levels" / "chr_data" / "tmx" / "stereomadness.tmx"
    tree = (Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "temp_slot").resolve()
    if tree.exists():
        assert (tree / "songs.txt").exists(), "%s is not a slot folder" % tree
        for d in ("src", "include", "levels", "tools", "music"):
            shutil.rmtree(tree / d, ignore_errors=True)
    tree.mkdir(parents=True, exist_ok=True)
    copy_project(tree)
    G.generate(tree, level)
    # the level's song: in music_select.c only (the header is in the biggest files too: another
    # song would compile them all again)
    header, p = tree / "include" / "furnace_songs.h", tree / "src" / "music_select.c"
    text = header.read_text(encoding="utf-8")
    song = re.search(r"#define FUR_LEVEL_SONGS \{ (\w+) \}", text).group(1)
    header.write_text(text.replace("{ %s }" % song, "{ FUR_NONE }"), encoding="utf-8", newline="\n")
    text = p.read_text(encoding="utf-8")
    old = "static const uint8_t level_fur[] = FUR_LEVEL_SONGS;"
    assert old in text
    p.write_text(text.replace(old, "const uint8_t level_fur[] = { %s };" % song), encoding="utf-8", newline="\n")

    # the normal build of the tree; its compiled files are the project's too
    import build as BUILD
    assert BUILD.ROOT == tree
    BUILD.COMPILED = ROOT / "temp" / "cache" / "objects"
    os.chdir(tree)
    flags, libs = BUILD.makefile_flags()
    # the songs (bank 255: bankpack places them) stay below the level's banks
    libs += ["-Wb-reserve=%d:4000" % b for b in range(G.FIRST_SLOT_BANK, 255)]
    lcc = BUILD.without_spaces(BUILD.lcc_in(BUILD.find_gbdk()))
    try:
        objects, _ = BUILD.compile_all(lcc, flags, min(os.cpu_count() or 4, 8))
        rom = BUILD.link(lcc, flags, libs, objects)
    except BUILD.Failed as e:
        sys.exit(str(e))

    # the kit: the ROM, its symbols, and what the converter reads
    noi = rom.with_suffix(".noi").read_text(errors="replace")
    (tree / "symbols.txt").write_text("\n".join("%s %s" % m for m in re.findall(r"^DEF _(\w+) 0x([0-9A-Fa-f]+)", noi, re.M)))
    used = set(range(G.FIRST_SLOT_BANK))
    for f in (tree / "src").rglob("*.c"):
        m = re.search(r"^#pragma\s+bank\s+(\d+)", f.read_text(errors="ignore"), re.M)
        ours = f.parent.name == "levels" or f.name == G.NAME + "_sprites.c" or generated_stream(f)
        if m and not ours and int(m.group(1)) != 255:
            used.add(int(m.group(1)))
    (tree / "used_banks.txt").write_text(" ".join(map(str, sorted(used))))
    # (the converter also looks which banks are taken: a file with just the number does)
    shutil.copyfile(rom, tree / "slot.gb")
    keep = ["symbols.txt", "used_banks.txt", "songs.txt", "slot.gb", "src/player.c", "src/famidash_bg.c", "src/sprites/famidash_sprites.c",
            "include/famidash_metatiles.c", "include/famidash_metatiles_dmg.c", "include/famidash_sprites.h", "include/bg_tiles.h",
            "include/furnace_songs.h"]
    keep += [p.relative_to(tree).as_posix() for pattern in ("tools/*.py", "tools/slot/slot_*.py", "levels/chr_data/game_art/*",
             "levels/chr_data/objects/**/*", "levels/objects/**/*") for p in tree.glob(pattern) if p.is_file() and p.suffix != ".pyc"]
    with zipfile.ZipFile(tree / "slot_kit.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in keep:
            z.write(tree / f, f)
        for b in sorted(b for b in used if b >= G.FIRST_SLOT_BANK):
            z.writestr("src/taken/bank_%d.c" % b, "#pragma bank %d\n" % b)
        for d in ("src/graphics/", "src/levels/", "levels/level_data/", "levels/chr_data/tmx/"):
            z.writestr(d, "")
    print("%s: %.1f MB" % (tree / "slot_kit.zip", (tree / "slot_kit.zip").stat().st_size / 1e6))


if __name__ == "__main__":
    main()
