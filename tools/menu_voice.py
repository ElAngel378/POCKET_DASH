"""The voice of the menu theme: music/samples/SIUMMM.wav mixed with what the song's wave channel plays
under it -> src/sfx/menu_voice.c, include/menu_voice.h

A Game Boy sample needs the wave channel, so the song's wave part would stop while the voice plays.
Instead the first 16 rows of that part are rendered here and mixed into the sample. The game plays
it at the start of patterns 0 and 2 of the loop's four (the part is the same in both) and gives the
wave channel back to the song on the row after it (step_music, main.c).

tools/convert_furnace.py runs this with the converted MenuLoop.fur, so a change to the song is in the
sample too. By hand, to hear the mix without the game:  python tools/menu_voice.py out.wav
"""
import math
import struct
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VOICE = ROOT / "music" / "samples" / "SIUMMM.wav"
RATE = 8192              # the sample player's (src/sfx/sample_player.c)
OVER = 8                 # the wave channel is rendered at RATE * OVER, then filtered down
VOICE_LEVEL = 0.38       # the voice's level (RMS) over loud notes, evened out: 4 bits have no room for quiet parts
VOICE_QUIET = 0.15       # and over quiet ones: the notes come first
VOICE_BOOST = 3.0        # at most this much louder than the recording
FADE = 0.35              # seconds the voice fades out over, to the recording's end
TAIL = 64                # bytes past the last row, in case the song's next tick is a little late


def lowpass(cut, half):
    """Windowed sinc, 2 * half + 1 taps, cut in cycles per input sample"""
    taps = []
    for i in range(-half, half + 1):
        s = 2 * cut if i == 0 else math.sin(2 * math.pi * cut * i) / (math.pi * i)
        taps.append(s * (0.42 + 0.5 * math.cos(math.pi * i / half) + 0.08 * math.cos(2 * math.pi * i / half)))
    total = sum(taps)
    return [t / total for t in taps]


def render_wave(ticks, hz, count):
    """count samples (-1..1) of the wave channel from the song's register writes, tick by tick"""
    level = {0: 0.0, 1: 1.0, 2: 0.5, 3: 0.25}
    ram, period, vol, on = [0] * 32, 2048, 0.0, False
    regs = {}
    start, out = 0.0, []       # start: time of the last restart
    n_ticks, step = 0, 1.0 / (RATE * OVER)
    for i in range((count + 64) * OVER):
        t = i * step
        while n_ticks < len(ticks) and n_ticks / hz <= t:
            for a, v in ticks[n_ticks]:
                regs[a] = v
                if 0x30 <= a < 0x40:
                    ram[(a - 0x30) * 2], ram[(a - 0x30) * 2 + 1] = v >> 4, v & 15
                elif a == 0x1A:
                    on = on and bool(v & 0x80)
                elif a == 0x1C:
                    vol = level[(v >> 5) & 3]
                elif a == 0x1E:
                    period = 2048 - (((v & 7) << 8) | regs.get(0x1D, 0))
                    if v & 0x80:
                        on, start = True, n_ticks / hz
            n_ticks += 1
        if not on:
            out.append(0.0)
            continue
        # the average over the step: no aliasing worth hearing at this rate
        a, b = (t - start) * 2097152 / period, (t - start + step) * 2097152 / period
        total, p = 0.0, a
        while p < b:
            q = min(b, math.floor(p) + 1)
            total += (ram[int(p) & 31] - 7.5) * (q - p)
            p = q
        out.append(total / (b - a) / 7.5 * vol)
    half = 48
    taps = lowpass(0.46 / OVER, half)
    pad = [0.0] * half + out + [0.0] * half
    return [sum(c * x for c, x in zip(taps, pad[i * OVER:i * OVER + len(taps)])) for i in range(count)]


def load_voice(count):
    """The recording at RATE (-1..1), silence after it"""
    with wave.open(str(VOICE)) as w:
        assert w.getsampwidth() == 2, "16 bit WAV"
        ch, rate = w.getnchannels(), w.getframerate()
        data = w.readframes(w.getnframes())
    x = [v / 32768 for v in struct.unpack("<%dh" % (len(data) // 2), data)][::ch]
    out, half, cut = [], 16, 0.5 * min(1.0, RATE / rate)
    for i in range(count):
        p = i * rate / RATE
        k, total, norm = int(p), 0.0, 0.0
        for j in range(k - half + 1, k + half + 1):
            d = p - j
            s = 2 * cut if abs(d) < 1e-9 else math.sin(2 * math.pi * cut * d) / (math.pi * d)
            s *= 0.5 + 0.5 * math.cos(math.pi * d / half)
            norm += s
            if 0 <= j < len(x):
                total += s * x[j]
        out.append(total / norm)
    n = min(count, int(len(x) * RATE / rate))
    for i in range(200):       # its ends down to silence
        out[i] *= i / 200
        if n - 1 - i >= 0:
            out[n - 1 - i] *= i / 200
    return out


def loudness(x, ahead=80):
    """RMS level around each sample: up in 10 ms, down in 80 ms, a little ahead of the sound"""
    up, down = 1 - math.exp(-1 / (0.010 * RATE)), 1 - math.exp(-1 / (0.080 * RATE))
    out, e = [], 0.0
    for v in x + [0.0] * ahead:
        e += (v * v - e) * (up if v * v > e else down)
        out.append(math.sqrt(e))
    return out[ahead:]


def mix(ticks, hz, rows16):
    count = (int(rows16 / hz * RATE) + 1) // 2 * 2 + TAIL * 2
    part, voice = render_wave(ticks, hz, count), load_voice(count)
    with wave.open(str(VOICE)) as w:
        end = w.getnframes() / w.getframerate()
    out = []
    for i, (a, b, e, f) in enumerate(zip(part, voice, loudness(voice), loudness(part))):
        level = VOICE_QUIET + (VOICE_LEVEL - VOICE_QUIET) * min(1.0, f / 0.6)
        gain = min(VOICE_BOOST, level / max(e, 0.01))
        # after the evening out, which would bring a fade in the recording up again
        left = min(1.0, max(0.0, (end - i / RATE) / FADE))
        gain *= 0.5 - 0.5 * math.cos(math.pi * left)
        # the notes as loud as the song plays them: the voice gets the room they leave
        out.append(max(-1.0, min(1.0, a + gain * b)))
    return out


def nibbles(samples):
    return [max(0, min(15, int(math.floor(x * 7.5 + 7.5 + 0.5)))) for x in samples]


def song_ticks(fur2gb, song, n):
    """The first n ticks of the converted song: [(register, value), ...] each"""
    m = fur2gb.PlayerModel(song["chunks"], song["entries"], song["waves"], song["hz"], song["anticlick"])
    return [m.tick() for _ in range(n)]


def build(fur2gb, song, loop_ticks):
    """Writes the sample of this version of the menu song (loop_ticks: its four patterns)"""
    rows16 = loop_ticks // 16
    data = nibbles(mix(song_ticks(fur2gb, song, rows16 + 8), song["hz"], rows16))
    data = [a << 4 | b for a, b in zip(data[0::2], data[1::2])]
    note = "// Generated by tools/menu_voice.py from music/samples/SIUMMM.wav and MenuLoop.fur. Do not edit."
    c = ["#pragma bank 255", note, "#include <gb/gb.h>", '#include "menu_voice.h"', "",
         "BANKREF(menu_voice_data)", "const uint8_t menu_voice_data[MENU_VOICE_LEN] = {"]
    c += ["    " + ", ".join("0x%02X" % b for b in data[i:i + 16]) + "," for i in range(0, len(data), 16)]
    (ROOT / "src" / "sfx" / "menu_voice.c").write_text("\n".join(c + ["};", ""]))
    (ROOT / "include" / "menu_voice.h").write_text("\n".join([
        note, "#ifndef MENU_VOICE_H", "#define MENU_VOICE_H", "", "#include <gb/gb.h>", "",
        "// in the menu song's ticks: patterns 0 and 2 start this far apart, and the sample stands in for",
        "// the wave channel for its first 16 rows",
        f"#define MENU_VOICE_EVERY {loop_ticks // 2}u", f"#define MENU_VOICE_TICKS {rows16}u",
        f"#define MENU_VOICE_LEN {len(data)}u", "BANKREF_EXTERN(menu_voice_data)",
        "extern const uint8_t menu_voice_data[MENU_VOICE_LEN];", "", "#endif", ""]))
    print(f"  menu voice: {len(data)} B, {rows16} ticks")


if __name__ == "__main__":
    import re
    text = (ROOT / "src" / "sfx" / "menu_voice.c").read_text()
    data = [int(b, 16) for b in re.findall(r"0x([0-9A-F]{2})", text)]
    with wave.open(sys.argv[1], "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", ""))
        w.writeframes(b"".join(struct.pack("<h", int((n - 7.5) * 4000)) for b in data for n in (b >> 4, b & 15)))
