"""Furnace songs for the game: music/Furnace/*.fur -> src/furnace/ (player + songs), include/

    python tools/convert_furnace.py      (tools/build_levels.py also runs it)

Drop a .fur in music/Furnace and it is in the game:
  - a level plays it when the level's Song map property says so (Tiled: Map > Map Properties); the
    file's name has nothing to do with the level's
  - MenuLoop.fur is the menu theme
  - fur2gb's tools/uge2fur.py converts a hUGETracker .uge to a .fur to edit in Furnace
  - any other song only appears in the music test (named by its Furnace song name, or file name)
Every song is in the music test. Songs that aren't Game Boy songs, or
that fail to convert, are skipped with a warning. A song that doesn't repeat exactly within the
traced loops (virtual tempo, uneven grooves) plays its intro and first pass exactly, then jumps
back to the loop start (fur2gb's --approx-loop).

Uses the fur2gb repo (../fur2gb, or FUR2GB_DIR): its converter runs the reference Furnace on each
song and checks the result against Furnace tick by tick (fur2gb's player model), and its player
(driver/) is copied here:
  src/furnace/furplayer_core.c, furplayer_tick.s   bank 0 (the per-tick player, fur_tick)
  src/furnace/furplayer.c, include/furplayer.h     bank FUR_CODE_BANK (fur_play, fur_set_mute)
Writes:
  src/furnace/fs_<song>*.c   the song streams, auto-banked (#pragma bank 255: bankpack at link time)
  src/furnace/furnace_songs.c (bank FUR_CODE_BANK) the song table; furnace_beats_*.c (auto-banked) the songs' beat timelines
                             for the pulsing rods
  include/furnace_songs.h    song ids, names (for the music test), level -> song map
Converted songs are kept in music/Furnace/converted (by file contents, fur2gb and Furnace version), so
only new or changed songs are traced again. Without fur2gb or its Furnace build the generated
files are left as they are.
"""
import hashlib
import os
import pickle
import re
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

import menu_voice
import make_music_beats   # add_fake_beats (tools/ is on the path: run as a script)

ROOT = Path(__file__).resolve().parent.parent
FUR2GB_COMMIT = "39b8d5b038dabf74dc9a38c3382d44d2a496b28e"     # what a build downloads when a song changed
DOWNLOADED = ROOT / ".tools" / "fur2gb"


def has_converter(folder):
    """The fur2gb code and its patched Furnace (a downloaded copy: the version we want)"""
    if folder == DOWNLOADED and not (folder / "COMMIT").exists():
        return False
    if folder == DOWNLOADED and (folder / "COMMIT").read_text().strip() != FUR2GB_COMMIT:
        return False
    furnace = os.environ.get("FUR2GB_FURNACE") or folder / ".build" / "furnace-0682-build" / "furnace.exe"
    return (folder / "tools" / "fur2gb.py").exists() and Path(furnace).exists()


def find_fur2gb():
    for folder in [Path(p) for p in [os.environ.get("FUR2GB_DIR")] if p] + [ROOT.parent / "fur2gb", DOWNLOADED]:
        if has_converter(folder):
            return folder
    return DOWNLOADED


FUR2GB = find_fur2gb()

SRC = ROOT / "music" / "Furnace"
OUT = ROOT / "src" / "furnace"
HDR = ROOT / "include"
CACHE = SRC / "converted"      # in the repository: only a changed song is converted again
FUR_CODE_BANK = 25            # fur_play etc., the song table, the beat timelines
# The player's state goes to HRAM (WRAM is full: the stack needs every byte left), so it is cut
# down: call depth 1 (songs grow ~25%) and at most 4 chunks of 16 KB of song per song. The wave
# pool is a chunk more but takes no table slot: fur_play() keeps it in fur_wave_bank / fur_wave_ptr
# only (copy_player), so a song is up to 4 song chunks + its waves.
FRAMES = 1
CHUNKS = 4
CHUNK_SIZE = 16300            # leave room for GBDK's BANKREF stubs in each bank

# Order of the songs (their ids, so the music test list): Geometry Dash's own order, then the Pocket
# Dash ones; songs not listed come last in file order
SONG_ORDER = ["menuloop", "stereomadness", "backontrack", "polargeist", "dryout", "baseafterbase",
              "cantletgo", "jumper", "timemachine", "cycles", "xstep", "clutterfunk", "toe",
              "electromanadventures", "clubstep", "electrodynamix", "hexagonforce", "toe2", "deadlocked",
              "ultimate", "schemingweasel", "stayinsideme"]
NAME_WIDTH = 18               # music test name field
STRONG, WEAK, FILL, END, LOOP = 2, 1, 0, 0xFE, 0xFF


def noise_hz(nr43):
    r = nr43 & 7
    return 524288 / (r if r else 0.5) / (2 << (nr43 >> 4))


def beats(trace, song):
    """(tick, code) hits: noise channel note-ons (NR44 bit 7), strong on a beat (every 4th row)
    or with the song's kick (its lowest common noise pitch), weak otherwise."""
    n = fur2gb.compared_ticks(trace, song["exact_ticks"])
    end = song["ticks"]  # ticks in the stream (one pass: the loop jumps back after it)
    hits, nr43 = [], 0
    for ti, t in enumerate(trace.ticks[:min(n, end)]):
        for o in t.ops:
            if o[0] != "W":
                continue
            if o[1] == 0x22:
                nr43 = o[2]
            elif o[1] == 0x23 and o[2] & 0x80:
                hits.append((ti, t.row, nr43))
    pitches = {}
    for _, _, p in hits:
        pitches[p] = pitches.get(p, 0) + 1
    common = [p for p, c in pitches.items() if c * 20 >= len(hits)]
    kick = min(common, key=noise_hz) if common else None
    out = []
    for ti, row, p in hits:
        code = STRONG if row % 4 == 0 or p == kick else WEAK
        if out and out[-1][0] == ti:
            out[-1] = (ti, max(out[-1][1], code))
        else:
            out.append((ti, code))
    return out, end, song["loop_tick"]


def timeline(hits, end, loop):
    """Bytes of (delta ticks, code) pairs as fur_beats_poll reads them, and the loop entry offset.
    A FILL entry sits exactly at the loop start so the loop's deltas count from there."""
    data, t, loop_ofs = [], 0, None
    events = list(hits)
    if loop is not None:
        events.append((loop, None))
        events.sort(key=lambda e: (e[0], e[1] is not None))
    for tick, code in events:
        d = tick - t
        while d > 255:
            data += [255, FILL]
            d -= 255
        if code is None:
            data += [d, FILL]
            loop_ofs = len(data)
        else:
            data += [d, code]
        t = tick
    d = end - t
    while d > 255:
        data += [255, FILL]
        d -= 255
    data += [d, LOOP if loop is not None else END]
    return data, loop_ofs


def copy_player():
    OUT.mkdir(parents=True, exist_ok=True)
    drv = FUR2GB / "driver"
    shutil.copy(drv / "furplayer_core.c", OUT / "furplayer_core.c")
    # the player's state goes to HRAM: WRAM is full (the stack needs every byte left)
    tick = (drv / "furplayer_tick.s").read_text()
    for a, b in (("\t.area\t_DATA\n_fur_ctx::", "\t.area\t_HRAM\n_fur_ctx::"),
                 ("\tFRAMES = 2\t", f"\tFRAMES = {FRAMES}\t"),
                 ("\tCHUNKS = 8\t", f"\tCHUNKS = {CHUNKS}\t"),
                 # the zombie step's middle write from HRAM: 0x11, or 0x09 where mGBA (CGB mode)
                 # would zero the volume (sound_init in music_select.c tests the chip at boot)
                 ("\t.ds\t2\t\t; units, mod 32768; bit 15: unknown yet), see ac_trigger\n",
                  "\t.ds\t2\t\t; units, mod 32768; bit 15: unknown yet), see ac_trigger\n"
                  "_fur_zalt::\t\t\t; op_zombie's middle NRx2 write: 0x11, or 0x09 on chips where 11 then 08\n"
                  "\t.ds\t1\t\t; zeroes the volume (mGBA, CGB mode); set by sound_init (music_select.c)\n"
                  "_fur_gamb::\t\t\t; 1: no PCM12 (Gambatte): op_nr43s lowers slow noise clocks\n"
                  "\t.ds\t1\t\t; set by sound_init (music_select.c)\n"),
                 # 89 vv: a slow NR43 (clock shift 10-13, nr43_ops below). Gambatte before Sep 2025
                 # (Delta, Manic Emu) kept a slow noise clock until its step ended after NR43
                 # changed, so the hits after a drum's slow tail (Dry Out's drop) came out silent;
                 # there shift 8 (a step under 7 ms). Other chips get vv unchanged
                 ("\tcp\t#0x88\n\tjp\tz, op_zombie\n",
                  "\tcp\t#0x88\n\tjp\tz, op_zombie\n\tjp\tnc, op_nr43s\n"),
                 ("_fur_reload_wave::\n",
                  "op_nr43s:\t\t\t\t; 89 vv: NR43 = vv (clock shift 10-13); on Gambatte (fur_gamb) shift 8\n"
                  "\tld\ta, (_fur_mute)\n\tand\t#8\n\tjr\tnz, 1$\n"
                  "\tldh\ta, (_fur_gamb)\n\tor\ta\n\tld\ta, (hl)\n\tjr\tz, 2$\n"
                  "\tand\t#0x0F\n\tor\t#0x80\n"
                  "2$:\tld\tc, #0x22\n\tldh\t(c), a\n"
                  "1$:\tinc\thl\n\tjp\tresume\n\n"
                  "zombie_alt:\t\t\t\t; op_zombie on other chips: each (09, 11, 08) is -1 on hardware\n"
                  "\txor\ta\t\t\t; (SameBoy); mGBA (fur_zalt 0x09): (-nn) & 15 x (09, 09, 08), +1\n"
                  "\tsub\tb\t\t\t; each there; Gearboy (0x08): (-nn) & 15 x 08, +1 each there\n"
                  "\tand\t#0x0F\n\tld\tb, a\n"
                  "\tldh\ta, (_fur_zalt)\n\tcp\t#0x08\n\tjp\tnz, zombie_lp\t; (mGBA, nn = 16: 256 x +1, the same)\n"
                  "\tinc\tb\n\tdec\tb\n\tjp\tz, resume\t\t; nn = 16: no change\n"
                  "1$:\tld\ta, #0x08\n\tldh\t(c), a\n\tdec\tb\n\tjr\tnz, 1$\n\tjp\tresume\n\n"
                  "_fur_reload_wave::\n"),
                 ("\tld\ta, #0x11\n\tldh\t(c), a\n", "\tldh\ta, (_fur_zalt)\n\tldh\t(c), a\n"),
                 # other chips (zombie_alt, near op_nr43s): mGBA (0x09) and Gearboy (0x08)
                 ("\tld\tb, a\n1$:\tld\ta, #0x09\n",
                  "\tld\tb, a\n\tldh\ta, (_fur_zalt)\n\tcp\t#0x11\n\tjp\tnz, zombie_alt\n"
                  "zombie_lp:\n\tld\ta, #0x09\n"),
                 ("\tjr\tnz, 1$\n\tjp\tresume\n\nop_acreset:\n",
                  "\tjr\tnz, zombie_lp\n\tjp\tresume\n\nop_acreset:\n"),
                 ("\tjr\tz, op_call8\n", "\tjp\tz, op_call8\n"),
                 # the DMG menus: no handler between a wave and its trigger
                 ("ac_wave:\n\tld\ta, (_fur_ac_on)\n",
                  "ac_wave:\n"
                  "\tldh\ta, (0xff)\t\t; a DMG menu (its STAT handler is on: step_music, main.c): that handler\n"
                  "\tand\t#0x02\t\t\t; and VBlank's may interrupt the tick. Not between the DIV read and\n"
                  "\tjr\tz, 8$\t\t\t; the trigger (~9 lines): when one is that near, wait until it is done\n"
                  "7$:\tldh\ta, (0x44)\n"
                  "\tld\tc, a\n"
                  "\tldh\ta, (0x45)\t\t; LYC - LY\n"
                  "\tsub\tc\n"
                  "\tcp\t#11\n"
                  "\tjr\tc, 7$\n"
                  "\tld\ta, #144\n"
                  "\tsub\tc\n"
                  "\tcp\t#11\n"
                  "\tjr\tc, 7$\n"
                  "8$:\tld\ta, (_fur_ac_on)\n")):
        assert tick.count(a) == 1, a
        tick = tick.replace(a, b)
    (OUT / "furplayer_tick.s").write_text(tick)
    # the wave pool (always the last chunk) takes no fur_chunks slot: only the song chunks are
    # copied there, the pool's bank and address straight into fur_wave_bank / fur_wave_ptr
    play = (drv / "furplayer.c").read_text()
    for a, b in (("    fur_copy_banked(fur_chunks, chunks, n * sizeof(fur_chunk_t), bank);\n",
                  "    if (wave_chunk != 0xFF) n = wave_chunk;   /* the wave pool: last, not in fur_chunks */\n"
                  "    fur_copy_banked(fur_chunks, chunks, n * sizeof(fur_chunk_t), bank);\n"),
                 ("        fur_wave_bank = fur_chunks[wave_chunk].bank;\n        fur_wave_ptr = fur_chunks[wave_chunk].ptr;\n",
                  "        fur_copy_banked(&fur_wave_bank, &chunks[wave_chunk].bank, 1, bank);\n"
                  "        fur_copy_banked(&fur_wave_ptr, &chunks[wave_chunk].ptr, 2, bank);\n")):
        assert play.count(a) == 1, a
        play = play.replace(a, b)
    (OUT / "furplayer.c").write_text(f"#pragma bank {FUR_CODE_BANK}\n// Copied from fur2gb by tools/convert_furnace.py\n"
                                     "#define FUR_NO_FRAME  // the timer interrupt ticks the player (main.c)\n"
                                     + play)
    h = (drv / "furplayer.h").read_text()
    for a, b in (("#ifndef FUR_API\n#define FUR_API\n#endif\n", "#define FUR_API BANKED  /* furplayer.c is banked here */\n"),
                 ("#define FUR_MAX_CHUNKS 8 ", f"#define FUR_MAX_CHUNKS {CHUNKS} "),
                 ("#define FUR_STACK_DEPTH 2 ", f"#define FUR_STACK_DEPTH {FRAMES} ")):
        assert h.count(a) == 1, a
        h = h.replace(a, b)
    (HDR / "furplayer.h").write_text("/* Copied from fur2gb by tools/convert_furnace.py */\n" + h)


fur2gb = None   # imported by convert() (the fur2gb repo may be missing)

# op lengths in fur2gb's song streams (its fur2gb.py header): register writes 00-2F, NR33 30,
# NR34 31, END 40-7F, WAVE 80-81, ACRESET 82, STOP 83, CALL8 84, CALL16 85, JUMP 86, SETRATE 87,
# ZOMBIE 88
OP_LEN = {**{op: 2 for op in range(0x30)}, 0x30: 2, 0x31: 5, **{op: 1 for op in range(0x40, 0x80)},
          0x80: 2, 0x81: 2, 0x82: 1, 0x83: 1, 0x84: 5, 0x85: 6, 0x86: 4, 0x87: 6, 0x88: 4}
NR43_SLOW = 0x89   # the player's op_nr43s (copy_player)


def nr43_ops(chunk):
    """NR43 writes with a clock shift of 10-13 (12 vv) -> 89 vv, the same length (no offsets move):
    the player writes vv, or a faster clock on Gambatte (see copy_player)"""
    out, i = bytearray(chunk), 0
    while i < len(out):
        op = out[i]
        n = OP_LEN.get(op)
        if n is None:
            raise ValueError(f"unknown op {op:02X} at {i}")
        if op == 0x12 and 10 <= out[i + 1] >> 4 <= 13:
            out[i] = NR43_SLOW
        i += n
    return bytes(out)


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def song_ident(name):
    base = norm(name) or "song"
    return "s" + base if base[0].isdigit() else base


def screen_name(name):
    """Upper case in the music test font, shortened to NAME_WIDTH (vowels go from the end of the
    longest word first: THEORY OF EVERYTHING -> THEORY OF EVRYTHNG)"""
    name = re.sub(r"[^A-Z0-9 %/:\-]", "", name.upper().replace("_", " "))
    words = name.split()
    while len(" ".join(words)) > NAME_WIDTH:
        for i in sorted(range(len(words)), key=lambda i: -len(words[i])):
            w = words[i]
            j = max((k for k in range(1, len(w)) if w[k] in "AEIOU"), default=None)
            if j is not None:
                words[i] = w[:j] + w[j + 1:]
                break
        else:
            break
    return " ".join(words)[:NAME_WIDTH].rstrip()


def module_name(fur):
    """The song name stored in the module (Furnace's text export), or ''"""
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory(prefix="pd_fur_") as tmp:
        txt = Path(tmp) / "song.txt"
        subprocess.run([str(fur2gb.furtrace.DEFAULT_FURNACE), "-noreport", "-loglevel", "error",
                        "-txtout", str(txt), str(Path(fur).resolve())], capture_output=True)
        if not txt.exists():
            return ""
        for line in txt.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("- name:"):
                return line[7:].strip()
    return ""


def tool_hash():
    """What a converted song depends on besides the .fur: fur2gb, its Furnace, our settings"""
    h = hashlib.sha256(repr((FRAMES, CHUNKS, CHUNK_SIZE, 1)).encode())
    for f in sorted((FUR2GB / "tools").glob("*.py")) + sorted((FUR2GB / "driver").glob("*")):
        h.update(f.name.encode() + f.read_bytes().replace(b"\r\n", b"\n"))    # the same on any PC
    h.update(fur2gb.furtrace.DEFAULT_FURNACE.read_bytes())
    return h.hexdigest()[:16]


def song_key(fur):
    return hashlib.sha256(fur.read_bytes()).hexdigest()[:24]


def fetch_fur2gb():
    """Downloads the fixed version of fur2gb and its patched Furnace into .tools. True if it worked"""
    if os.name != "nt":
        print("  A song changed, but converting songs needs Windows: keeping the existing Furnace songs")
        return False
    print("  A song changed: downloading the song converter (only once)...", flush=True)
    url = "https://github.com/Soteris24/fur2gb/archive/%s.zip" % FUR2GB_COMMIT
    tools = ROOT / ".tools"
    tools.mkdir(exist_ok=True)
    archive = tools / "fur2gb.zip"
    try:
        urllib.request.urlretrieve(url, archive)
    except OSError as e:
        print(f"  Couldn't download the song converter ({e}): keeping the existing Furnace songs")
        return False
    shutil.rmtree(DOWNLOADED, ignore_errors=True)
    with zipfile.ZipFile(archive) as z:
        z.extractall(tools)
    archive.unlink()
    (tools / ("fur2gb-" + FUR2GB_COMMIT)).rename(DOWNLOADED)
    with zipfile.ZipFile(DOWNLOADED / "prebuilt" / "furnace-trace-windows.zip") as z:
        z.extractall(DOWNLOADED / ".build" / "furnace-0682-build")
    (DOWNLOADED / "COMMIT").write_text(FUR2GB_COMMIT + "\n")
    return True


def level_song_ids(levels, ident_of):
    """FUR_<id> of each level's song; ident_of: normalised song name -> id, or None if not in the game"""
    import build_levels
    ids = []
    for stem in levels:
        song = build_levels.level_song(stem)
        ident = ident_of(norm(song)) if song else None
        ids.append(f"FUR_{ident.upper()}" if ident else "FUR_NONE")
    return ids


def keep_level_songs(levels):
    """No conversion: the songs stay, but the levels can still pick any of them (the Song property)"""
    path = HDR / "furnace_songs.h"
    text = path.read_text()
    m = re.search(r"#define FUR_LEVEL_SONGS \{ (.*?) \}", text)
    lv = level_song_ids(levels, lambda n: song_ident(n) if f"#define FUR_{song_ident(n).upper()} " in text else None)
    new = text[:m.start(1)] + (", ".join(lv) or "FUR_NONE") + text[m.end(1):]
    if new != text:
        path.write_text(new)


def convert_song(fur, tools):
    """The converted song, cached: dict(song, beats, name, approx), or dict(skip=reason)"""
    cache = CACHE / f"{song_key(fur)}_{tools}.pkl"
    if cache.exists():
        try:
            return pickle.loads(cache.read_bytes())
        except Exception:
            pass
    print(f"  {fur.name}: new or changed, converting (tracing it in Furnace can take a few minutes)...",
          flush=True)
    for approx in (False, True):
        try:
            trace, song = fur2gb.compile_song(fur, 4, approx_loop=approx)
        except SystemExit as e:
            msg = str(e)
            if not approx and "--approx-loop" in msg:
                continue   # doesn't repeat exactly: first pass exact, then jump back
            if "not a Game Boy song" in msg or "Game Boy Advance" in msg:
                res = dict(skip=msg)
                break
            return dict(skip=msg)   # not cached: tried again next time
        res = dict(song=song, beats=beats(trace, song), name=module_name(fur), approx=approx)
        break
    CACHE.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(pickle.dumps(res))
    return res


def convert(levels=None):
    """Convert music/Furnace for these levels (TMX stems in game order; default: the levels
    tools/build_levels.py finds)"""
    global fur2gb
    import build_levels
    if levels is None:
        levels = [p.stem.lower() for p in build_levels.level_files()]
    if not has_converter(FUR2GB):
        changed = [f for f in SRC.glob("*.fur") if not any(CACHE.glob(song_key(f) + "_*.pkl"))]
        if not changed or not fetch_fur2gb():
            keep_level_songs(levels)
            return
    sys.path.insert(0, str(FUR2GB / "tools"))
    import fur2gb as f2g
    fur2gb = f2g
    exe = fur2gb.furtrace.DEFAULT_FURNACE
    if not exe.exists():
        print(f"  Furnace build not found at {exe} (set FUR2GB_FURNACE): keeping the existing Furnace songs")
        return
    fur2gb.CHUNK_SIZE = CHUNK_SIZE
    fur2gb.MAX_DEPTH = FRAMES
    fur2gb.MAX_CHUNKS = CHUNKS + 1   # the wave pool on top (see CHUNKS); song chunks checked in convert()
    tools = tool_hash()

    src = next((d for d in (ROOT / "music").glob("*") if d.is_dir() and d.name.lower() == "furnace"), SRC)
    furs = sorted(src.glob("*.fur"), key=lambda p: p.name.lower()) if src.exists() else []

    wanted = {f"{song_key(f)}_{tools}.pkl" for f in furs}
    for old in CACHE.glob("*.pkl"):
        if old.name not in wanted:
            old.unlink()    # a song's old versions

    # the first level that plays each song (it names the song in the music test)
    first_user = {}
    for i, stem in enumerate(levels):
        song = build_levels.level_song(stem)
        if song:
            first_user.setdefault(norm(song), i)

    menu, by_level, extras = None, {}, []
    for fur in furs:
        conv = convert_song(fur, tools)
        if "skip" in conv:
            print(f"  ! {fur.name} skipped: {conv['skip']}")
            continue
        lvl = first_user.get(norm(fur.stem))
        if norm(fur.stem) in build_levels.MENU_SONGS and not menu:
            menu = (fur, conv)
        elif lvl is not None and lvl not in by_level:
            by_level[lvl] = (fur, conv)
        else:
            extras.append((fur, conv))

    # song order (= ids, music test order): menu theme, level songs in level order, the others
    used = {"menuloop"}

    def ident_for(base):
        base = song_ident(base)
        n, i = base, 2
        while n in used:
            n, i = f"{base}{i}", i + 1
        used.add(n)
        return n

    songs = []   # (ident, name, level index or None, use, fur, conv)
    if menu:
        songs.append(("menuloop", "MENU THEME", None, "menu theme") + menu)
    for lvl in sorted(by_level):
        use = f"level {lvl + 1}"
        fur, conv = by_level[lvl]
        songs.append((ident_for(fur.stem), screen_name(build_levels.level_title(levels[lvl])), lvl, use, fur, conv))
    for fur, conv in extras:
        # the file name, or the song name in the module when the file name is its initials
        # (ToE.fur: Theory of Everything)
        initials = "".join(w[0] for w in re.findall(r"[a-z0-9]+", conv["name"].lower()))
        name = conv["name"] if initials and initials == norm(fur.stem) else fur.stem
        songs.append((ident_for(fur.stem), screen_name(name), None, "music test only", fur, conv))

    songs.sort(key=lambda sg: SONG_ORDER.index(sg[0]) if sg[0] in SONG_ORDER else len(SONG_ORDER))   # stable

    for sg in [sg for sg in songs if len(sg[5]["song"]["chunks"]) > CHUNKS]:   # before anything is deleted
        print(f"  ! {sg[4].name} skipped: song needs {len(sg[5]['song']['chunks'])} 16 KB chunks (waves aside), "
              f"the player has room for {CHUNKS}")
        songs.remove(sg)

    copy_player()
    for f in OUT.glob("fs_*.c"):
        f.unlink()
    # the song files are auto-banked (#pragma bank 255): GBDK's bankpack puts them in the free
    # space of any bank when the ROM is linked (Makefile: -autobank). Fixed song banks ran out
    # while a megabyte sat free in half-empty banks (a level's sprite list or a hUGE song takes a
    # whole bank).
    banks = lambda size: 255
    table, beat_arrays = [], []
    for ident, name, level, use, fur, conv in songs:
        song = dict(conv["song"], chunks=[nr43_ops(c) for c in conv["song"]["chunks"]])
        sym = f"fs_{ident}"
        files = fur2gb.emit_c(OUT, sym, song, bank_for=banks)
        (OUT / f"{sym}.h").unlink()
        bank = int(files[-2].read_text().split("\n")[1].split()[-1])
        hits, end, loop = conv["beats"]
        # the rods keep pulsing to the tempo where the drums are silent (make_music_beats.py)
        data, loop_ofs = timeline(make_music_beats.add_fake_beats(hits, end, song["hz"]), end, loop)
        beat_arrays.append((ident, data, loop_ofs))
        table.append((ident, sym, bank))
        print(f"  {fur.name} -> {name}: {use}; {song['bytes'] + song['wave_bytes']} B"
              + (", approximate loop (intro and first pass exact)" if conv["approx"] else ""))
    write_sources(songs, table, beat_arrays, levels, banks)
    if menu:
        _, end, loop = menu[1]["beats"]
        menu_voice.build(fur2gb, menu[1]["song"], end - loop)   # the menu theme's voice, over its wave part
    print(f"  {len(songs)} Furnace song(s), banks assigned when the ROM is linked")


def write_sources(songs, table, beat_arrays, levels, banks):
    # song table (bank FUR_CODE_BANK); a dummy entry when there are no songs (C has no empty
    # arrays)
    c = [f"#pragma bank {FUR_CODE_BANK}",
         "// Generated by tools/convert_furnace.py from music/Furnace. Do not edit.",
         "#include <gb/gb.h>", '#include "furplayer.h"', '#include "furnace_songs.h"', ""]
    for ident, sym, bank in table:
        c += [f"BANKREF_EXTERN({sym})", f"extern const fur_song_t {sym};"]
    c += ["", "const FurSong fur_songs[] = {"]
    c += [f"    {{ &{sym}, BANK({sym}) }}," for ident, sym, bank in table] or ["    { 0, 0 },"]
    c += ["};", ""]
    (OUT / "furnace_songs.c").write_text("\n".join(c))

    # the beat timelines, in song banks (they don't fit bank FUR_CODE_BANK): grouped into banks,
    # each group with its own start / poll functions; fur_beats_* (bank FUR_CODE_BANK) dispatch
    for f in OUT.glob("furnace_beats*.c"):
        f.unlink()
    groups, cur, cur_size = [], [], 0
    for i, (ident, data, loop_ofs) in enumerate(beat_arrays):
        n = len(data) + 4
        if cur and cur_size + n > CHUNK_SIZE - 600:
            groups.append(cur)
            cur, cur_size = [], 0
        cur.append(i)
        cur_size += n
    if cur:
        groups.append(cur)
    where = {}
    for g, members in enumerate(groups):
        size = sum(len(beat_arrays[i][1]) + 4 for i in members) + 400
        c = [f"#pragma bank {banks(size)}",
             "// Generated by tools/convert_furnace.py from music/Furnace. Do not edit.",
             "#include <gb/gb.h>", '#include "furnace_songs.h"', "",
             "// (delta ticks, code): 1 weak hit, 2 strong hit, 0 none (a gap over 255 ticks or the",
             "// loop start), 254 the song ends, 255 it loops (to the loop entry)"]
        for k, i in enumerate(members):
            ident, data, loop_ofs = beat_arrays[i]
            where[i] = (g, k)
            c.append(f"static const uint8_t fbeats_{ident}[] = {{")
            for o in range(0, len(data), 24):
                c.append("    " + ", ".join(str(b) for b in data[o:o + 24]) + ",")
            c.append("};")
        c += ["", "static const uint8_t * const fbeats[][2] = {"]
        for i in members:
            ident, data, loop_ofs = beat_arrays[i]
            lp = f"fbeats_{ident} + {loop_ofs}" if loop_ofs is not None else "0"
            c.append(f"    {{ fbeats_{ident}, {lp} }},")
        c += ["};", "",
              "extern volatile uint16_t music_ticks;",
              "// in HRAM (src/furnace/music_hram.s): WRAM is full",
              "extern const uint8_t *fur_bp, *fur_loop_p;",
              "extern uint16_t fur_next_t;",
              "#define bp fur_bp",
              "#define loop_p fur_loop_p",
              "#define next_t fur_next_t",
              "",
              f"void fur_beats_start_{g}(uint8_t k) BANKED {{",
              "    bp = fbeats[k][0];",
              "    loop_p = fbeats[k][1];",
              "    next_t = bp[0];",
              "}",
              "",
              "// The strongest hit since the last call (MUSIC_HIT_*, music_beats.h) of the Furnace song playing",
              f"uint8_t fur_beats_poll_{g}(void) BANKED {{",
              "    if (!bp) return 0;",
              "    uint16_t t;",
              "    do { t = music_ticks; } while (t != music_ticks);   // set by the timer interrupt",
              "    uint8_t hit = 0;",
              "    while ((int16_t)(t - next_t) > 0) {",
              "        uint8_t c = bp[1];",
              "        if (c == 254) { bp = 0; break; }",
              "        if (c == 255) bp = loop_p;",
              "        else {",
              "            if (c == 3 ? !hit : (c > hit || hit == 3)) hit = c;   // 3: a fake beat, only alone",
              "            bp += 2;",
              "        }",
              "        next_t += bp[0];",
              "    }",
              "    return hit;",
              "}", ""]
        (OUT / f"furnace_beats_{g}.c").write_text("\n".join(c))

    # dispatch (bank FUR_CODE_BANK)
    c = ["", "// beat timelines: group (bank file furnace_beats_<group>.c) and index of each song"]
    for g in range(len(groups)):
        c += [f"void fur_beats_start_{g}(uint8_t k) BANKED;", f"uint8_t fur_beats_poll_{g}(void) BANKED;"]
    gi = [where[i] for i in range(len(beat_arrays))] or [(0, 0)]
    c += ["static const uint8_t fbeat_group[] = { " + ", ".join(str(x[0]) for x in gi) + " };",
          "static const uint8_t fbeat_index[] = { " + ", ".join(str(x[1]) for x in gi) + " };",
          "extern const uint8_t *fur_bp;",
          "extern uint8_t fur_bgroup;   // music_select.c: the group of the song playing, 0xFF none",
          "",
          "void fur_beats_start(uint8_t id) BANKED {",
          "    fur_bp = 0;",
          "    fur_bgroup = 0xFF;",
          "    if (id >= FUR_NUM_SONGS) return;",
          "    fur_bgroup = fbeat_group[id];",
          "    switch (fur_bgroup) {"]
    c += [f"        case {g}: fur_beats_start_{g}(fbeat_index[id]); break;" for g in range(len(groups))]
    c += ["    }", "}", "",
          "uint8_t fur_beats_poll(void) BANKED {",
          "    switch (fur_bgroup) {"]
    c += [f"        case {g}: return fur_beats_poll_{g}();" for g in range(len(groups))]
    c += ["    }", "    return 0;", "}", ""]
    with open(OUT / "furnace_songs.c", "a") as f:
        f.write("\n".join(c))

    ident_of = {norm(s[4].stem): s[0] for s in songs}
    lv = level_song_ids(levels, ident_of.get)
    h = ["// Generated by tools/convert_furnace.py from music/Furnace. Do not edit.",
         "#ifndef FURNACE_SONGS_H", "#define FURNACE_SONGS_H", "", "#include <gb/gb.h>",
         '#include "furplayer.h"', "", f"#define FUR_CODE_BANK {FUR_CODE_BANK}",
         f"#define FUR_NUM_SONGS {len(songs)}", "#define FUR_NONE 0xFF"]
    h += [f"#define FUR_{s[0].upper()} {i}" for i, s in enumerate(songs)]
    if not any(s[0] == "menuloop" for s in songs):
        h.append("#define FUR_MENULOOP FUR_NONE   // no MenuLoop.fur: always the hUGE menu theme")
    # The tick where the song first wraps (end of its last pattern; the stream goes on for one more
    # pass after it, to the end of the loop): a level song stops there, like the hUGETracker ones.
    # 0 = loops (the menu theme) or ends by itself
    ends = [0 if (s[0] == "menuloop" or s[5]["beats"][2] is None) else s[5]["beats"][2] for s in songs]
    h += ["", "// ticks after which a song stops (0: it loops, or ends by itself)",
          "#define FUR_SONG_ENDS { " + (", ".join(str(e) for e in ends) or "0") + " }"]
    h += ["", "// music test names",
          "#define FUR_SONG_NAMES { " + (", ".join(f'"{s[1]}"' for s in songs) or '""') + " }",
          "// Furnace song of each level (FUR_NONE: silent)",
          "#define FUR_LEVEL_SONGS { " + (", ".join(lv) or "FUR_NONE") + " }", "",
          "typedef struct { const fur_song_t *song; uint8_t bank; } FurSong;",
          "extern const FurSong fur_songs[];",
          "void fur_beats_start(uint8_t id) BANKED;   // FUR_NONE: no timeline",
          "uint8_t fur_beats_poll(void) BANKED;", "", "#endif", ""]
    (HDR / "furnace_songs.h").write_text("\n".join(h))


if __name__ == "__main__":
    convert()


