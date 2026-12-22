#!/usr/bin/env python3
"""The game's songs as SN76489 streams (gg_songs.stream), several at a time: gg/gen/mu_songs.bin, one
after the other from a bank's start on (0x7F: on in the next bank), and mu_songs.json: {song: [bank, offset, the loop's
bank or -1, its offset]}. Cached in .cache/gg_streams."""
import json, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import gg_songs as S
OUT = S.REPO / "gg" / "gen"


def one(job):
    name, fur, once = job
    frames, loop = S.stream(Path(fur), once=once, force=False)
    return name, frames, loop


def main():
    furs = {S.song_ident(f.stem): f for f in (S.REPO / "music" / "Furnace").glob("*.fur")}
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("mu_*"):
        f.unlink()
    jobs = [(n, str(furs[n]), end != 0) for n, end in S.game_songs()]
    with ProcessPoolExecutor(8) as ex:
        res = list(ex.map(one, jobs))
    data, at = [bytearray()], {}
    for name, frames, loop in res:
        start, lp = None, (-1, 0)
        for f, ch in enumerate(frames):
            if len(data[-1]) + len(ch) + 2 > 16384:
                if start:
                    data[-1].append(0x7F)
                data.append(bytearray())
            here = (len(data) - 1, len(data[-1]))
            start = start or here
            if f == loop:
                lp = here
            data[-1] += ch
        data[-1].append(0x7E)
        at[name] = [*start, *lp]
    raw = b"".join(bytes(d).ljust(16384, b"\0") for d in data)
    (OUT / "mu_songs.bin").write_bytes(raw)
    (OUT / "mu_songs.json").write_text(json.dumps(at))
    # the hits of the songs that aren't the Game Boy ones (convert.py: beat_list)
    bt = {n: S.beats(Path(furs[n])) for n, _ in S.game_songs()}
    (OUT / "mu_beats.json").write_text(json.dumps({n: b for n, b in bt.items() if b}))
    print(len(at), "songs,", len(raw) // 1024, "KB")


if __name__ == "__main__":
    main()
