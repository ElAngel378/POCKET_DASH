"""Game Gear music for the whole game: every Furnace song the game plays, converted for the SN76489
(gg_arrange.py), or arranged by hand (music/GameGear/<same name>.fur, a Furnace Game Gear song), in the game's song order (include/furnace_songs.h ids).

    python tools/gg_songs.py            convert what changed, write temp_gg/music/
    python tools/gg_songs.py --force    convert every song again
    (make TARGET=gg runs it with --if-needed: nothing to do when temp_gg/music is up to date)

Output (temp_gg/music/, compiled by `make TARGET=gg`; not src/: the Game Boy build compiles that):
    gg_music_c<k>.c    the streams, in chunks of up to CHUNK_MAX bytes, a free ROM bank each (free_banks)
    gg_music_index.c   the chunks' banks and addresses, each song's start and loop (banked)
    gg_music.h         GG_NUM_SONGS, gg_pos_t, the player's calls

Stream format (src/plat/gg/gg_music_player.c), per video frame: header byte h
    0x7E  end of the song: back to its loop, or the song stops (songs that play once on the GB)
    0x7F  end of the chunk: on in the next one
    else  n = h & 0x7F PSG bytes follow; if bit 7 is set, one stereo byte (port 0x06) first
A loop's first frame writes every register (the chip holds the song's end state when it jumps back).

Converted streams are cached in .cache/gg_streams/ (by the converted song and the converter's code).
"""
import argparse
import hashlib
import pickle
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gg_arrange  # noqa: E402
import gg_from_gb  # noqa: E402
import gg_music_analyse as gba  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "gg" / "temp" / "music"
CACHE = REPO / ".cache" / "gg_streams"
HAND = REPO / "music" / "GameGear"
NES = HAND / "nes"            # NES songs (gg_nes_extract.py): closer to this chip than the Game Boy ones
HEADER = REPO / "include" / "furnace_songs.h"
CHUNK_MAX = 16000           # bytes in a chunk (a ROM bank is 16384)
FRAME_RATE = gg_from_gb.FRAME_RATE


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def song_ident(name):
    """tools/convert_furnace.py's id of a .fur file name (FUR_<ID> in furnace_songs.h)"""
    base = norm(name) or "song"
    return "s" + base if base[0].isdigit() else base


def game_songs():
    """(ident, end ticks) per song id, from include/furnace_songs.h"""
    text = HEADER.read_text()
    ids = {}
    for name, v in re.findall(r"#define FUR_([A-Z0-9_]+) (\d+)\n", text):
        if name not in ("NUM_SONGS", "CODE_BANK"):
            ids[int(v)] = name.lower()
    n = int(re.search(r"#define FUR_NUM_SONGS (\d+)", text).group(1))
    ends = [int(x) for x in re.search(r"#define FUR_SONG_ENDS \{ (.*?) \}", text).group(1).split(",")]
    return [(ids[i], ends[i]) for i in range(n)]


def gg_build_sources():
    """The C files of the Game Gear build other than the music (makefile, TARGET=gg): the backend
    src/plat/gg, every game source but the ones in tools/gg_exclude.txt, generated GG data in
    temp_gg/*/"""
    skip = set()
    for line in (REPO / "tools" / "gg_exclude.txt").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            skip.add(line)
    files = list((REPO / "src" / "plat" / "gg").glob("*.c"))
    import fnmatch
    pats = [x.replace("%", "*") for x in skip]     # (makefile filter-out patterns)
    for f in list((REPO / "src").glob("*.c")) + list((REPO / "src").glob("*/*.c")):
        if not any(fnmatch.fnmatchcase(f.relative_to(REPO).as_posix(), x) for x in pats):
            files.append(f)
    for d in (REPO / "gg" / "temp").glob("*"):
        if d.is_dir() and d.name not in ("music", "obj", "try"):
            files += list(d.glob("*.c"))
    return files


def free_banks():
    """ROM banks no source of the Game Gear build uses (#pragma bank N; 255: the 'bank 255' ones)"""
    used = {0, 1, 255}
    for f in gg_build_sources():
        m = re.search(r"^#pragma bank (\d+)", f.read_text(errors="replace"), re.M)
        if m:
            used.add(int(m.group(1)))
    # from the top down: the linker packs the "bank 255" files into the low banks, and a fixed bank
    # there collided with them (overlapping writes at link time)
    return [b for b in range(254, 1, -1) if b not in used]


def tool_hash():
    h = hashlib.sha256()
    for f in ("gg_from_gb.py", "gg_music_analyse.py", "gg_songs.py", "gg_arrange.py", "gg_psg.py", "gg_stream.py",
              "gg_song_settings.json", "gg_nes.py", "gg_nes_samples.json"):
        if (Path(__file__).parent / f).exists():
            h.update((Path(__file__).parent / f).read_bytes())
    return h.hexdigest()[:16]


def nes_file(fur):
    """The song's NES version, unless its settings ask for the Game Boy one ({"source": "gb"})"""
    f = NES / (song_ident(fur.stem) + ".json.gz")
    return f if f.exists() and gg_arrange.options(song_ident(fur.stem)).get("source") != "gb" else None


def nes_stream(path, ident, once):
    import gg_nes
    over = gg_arrange.settings(ident)
    secs, samples, log = gg_nes.load(path)
    L = gg_nes.length(log, secs)
    if once:
        return gg_arrange.convert_nes(log[:L], bass_samples=samples, **over)[0], None
    chunks = gg_arrange.convert_nes(log[:L], bass_samples=samples, key_frame=0, **over)[0]
    return chunks, 0


def beats(fur):
    """The hits of a song's NES version as [(frame, code)] (2 strong: the kick, 1 weak, 3 filled in where
    it is silent: include/music_beats.h), or None if the game plays another version of it"""
    import gg_nes
    nes = nes_file(fur)
    if (HAND / fur.name).exists() or not nes:
        return None
    secs, samples, log = gg_nes.load(nes)
    n = gg_nes.length(log, secs)
    hits = gg_nes.hits(log[:n], samples)
    kicks = [f for f, c in hits if c == 2]
    gaps = sorted(b - a for a, b in zip(kicks, kicks[1:]) if 15 <= b - a <= 60)
    step = gaps[len(gaps) // 2] if gaps else 30
    out, last = [], 0
    for f, c in hits + [(n, 0)]:
        while f - last > 60:
            last += step
            out.append((last, 3))
        if c:
            out.append((f, c))
        last = f
    return out


def stream(fur, once, force):
    """(frames, loop frame or None) of one song, cached"""
    hand, nes = HAND / fur.name, nes_file(fur)
    key = hashlib.sha256((hand if hand.exists() else nes or fur).read_bytes()).hexdigest()[:24] + "_" + tool_hash() + ("_once" if once else "")
    cached = CACHE / (key + ".pkl")
    if cached.exists() and not force:
        return pickle.loads(cached.read_bytes())
    CACHE.mkdir(parents=True, exist_ok=True)
    if hand.exists():                     # it ends, or starts again
        vgm = CACHE / (key + ".vgm")
        subprocess.run([str(gg_from_gb.FURNACE), "-loops", "0", "-vgmout", str(vgm), str(hand)],
                       capture_output=True, timeout=300)
        chunks, loop = gg_arrange.hand_made(vgm), None if once else 0
        vgm.unlink()
        cached.write_bytes(pickle.dumps((chunks, loop)))
        return chunks, loop
    if nes:
        gb = next((s for n, s in gba.songs(fur.stem) if n == fur.stem), {})
        chunks, loop = nes_stream(nes, song_ident(fur.stem), once or gb.get("loop_tick") is None)
        cached.write_bytes(pickle.dumps((chunks, loop)))
        return chunks, loop
    song = next(s for n, s in gba.songs(fur.stem) if n == fur.stem)
    lt = song.get("loop_tick")
    loop = None if once or lt is None else round(lt * FRAME_RATE / song["hz"])   # (no loop point: it ends)
    _, _, chunks = gg_arrange.convert(fur.stem, key_frame=loop)
    if loop is not None and loop >= len(chunks):
        loop = 0
    cached.write_bytes(pickle.dumps((chunks, loop)))
    return chunks, loop


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--if-needed", action="store_true",
                    help="nothing if temp_gg/music is newer than the songs and these tools (make TARGET=gg)")
    a = ap.parse_args()
    if a.if_needed and (OUT / "gg_music.h").exists():
        made = (OUT / "gg_music.h").stat().st_mtime
        inputs = ([HEADER] + list((REPO / "music" / "Furnace").glob("*.fur")) +
                  [REPO / "tools" / f for f in ("gg_from_gb.py", "gg_music_analyse.py", "gg_songs.py")] +
                  gg_build_sources())   # (their banks decide the music's banks)
        if all(f.stat().st_mtime <= made for f in inputs):
            return

    furs = {song_ident(f.stem): f for f in (REPO / "music" / "Furnace").glob("*.fur")}
    data = [bytearray()]                 # the chunks
    songs = []                           # (ident, start, loop): positions (chunk, offset)

    def pos():
        return len(data) - 1, len(data[-1])

    for ident, end in game_songs():
        fur = furs.get(ident)
        if fur is None:
            sys.exit(f"no .fur for FUR_{ident.upper()} in music/Furnace")
        frames, loop = stream(fur, once=end != 0, force=a.force)
        start, loop_pos = None, None
        for f, ch in enumerate(frames):
            if len(data[-1]) + len(ch) + 2 > CHUNK_MAX:   # room for 0x7E and 0x7F
                data[-1].append(0x7F)
                data.append(bytearray())
            if f == 0:
                start = pos()
            if f == loop:
                loop_pos = pos()
            data[-1] += ch
        data[-1].append(0x7E)
        songs.append((ident, start, loop_pos))
        size = sum(map(len, frames))
        print(f"{ident:24} {len(frames) / FRAME_RATE:6.1f} s {size:7d} bytes "
              f"{'loops at %.1f s' % (loop / FRAME_RATE) if loop is not None else 'plays once'}")

    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("gg_music*"):
        old.unlink()
    gen = "/* Generated by tools/gg_songs.py - do not edit. */\n"
    banks = free_banks()
    if len(banks) < len(data):
        sys.exit(f"{len(data)} music chunks, but only {len(banks)} free ROM banks")
    for k, d in enumerate(data):
        with open(OUT / f"gg_music_c{k}.c", "w", newline="\n") as f:
            f.write(gen + f"#pragma bank {banks[k]}\n\n#include <stdint.h>\n\n")
            f.write(f"const uint8_t gg_music_c{k}[{len(d)}] = {{\n")
            for j in range(0, len(d), 24):
                f.write("    " + ", ".join("0x%02x" % v for v in d[j:j + 24]) + ",\n")
            f.write("};\n")
    n = len(data)
    idx = [gen, "#pragma bank 255\n\n#include <gbdk/platform.h>\n#include \"gg_music.h\"\n\n"]
    for k in range(n):
        idx.append(f"extern const uint8_t gg_music_c{k}[];   // bank {banks[k]}\n")
    idx.append("\nstatic const struct { const uint8_t *ptr; uint8_t bank; } chunk_at[] = {\n")
    idx += [f"    {{ gg_music_c{k}, {banks[k]} }},\n" for k in range(n)]
    idx.append("};\n// per song: start chunk, offset, loop chunk (0xFF: plays once), offset\n")
    idx.append("static const uint16_t song_pos[GG_NUM_SONGS][4] = {\n")
    for ident, (sc, so), lp in songs:
        lc, lo = lp if lp else (0xFF, 0)
        idx.append(f"    {{ {sc}, {so}, {lc}, {lo} }},   // {ident}\n")
    idx.append("};\n\n")
    idx.append("""// Chunk c's start
void gg_music_chunk(uint8_t c, gg_pos_t *p) BANKED {
    p->chunk = c;
    p->bank = chunk_at[c].bank;
    p->ptr = chunk_at[c].ptr;
}

// Song id's start, and its loop (returns 0 if it plays once)
uint8_t gg_music_song(uint8_t id, gg_pos_t *start, gg_pos_t *loop) BANKED {
    const uint16_t *s = song_pos[id];
    gg_music_chunk((uint8_t)s[0], start);
    start->ptr += s[1];
    if (s[2] == 0xFF) return 0;
    gg_music_chunk((uint8_t)s[2], loop);
    loop->ptr += s[3];
    return 1;
}
""")
    (OUT / "gg_music_index.c").write_text("".join(idx), newline="\n")
    (OUT / "gg_music.h").write_text(gen + f"""#ifndef GG_MUSIC_H
#define GG_MUSIC_H

#include <gbdk/platform.h>
#include <stdint.h>

#define GG_NUM_SONGS {len(songs)}
#define GG_MUSIC_CHUNKS {n}

typedef struct {{
    const uint8_t *ptr;
    uint8_t bank, chunk;
}} gg_pos_t;

void gg_music_chunk(uint8_t c, gg_pos_t *p) BANKED;
uint8_t gg_music_song(uint8_t id, gg_pos_t *start, gg_pos_t *loop) BANKED;

void gg_music_play(uint8_t id) BANKED;   // src/plat/gg/gg_music_start.c
void gg_music_stop(void);
void gg_music_tick(void);         // one frame of the song (the timer handler, 60 Hz)
void gg_music_frame(void);        // every VBlank: mutes the chip once the ticks stop (pause)

#endif
""", newline="\n")
    total = sum(map(len, data))
    print(f"{len(songs)} songs, {total} bytes in {n} chunks")


if __name__ == "__main__":
    main()
