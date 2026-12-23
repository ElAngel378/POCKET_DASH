#!/usr/bin/env python3
"""Is the song in time? Plays Stereo Madness (or the level named) in MAME, records the sound, and finds where in the song each piece of the
recording is: how many milliseconds it is off the level's own time, measured in frames. Usage: python neogeo/tools/check_sound.py [level]"""
import sys
import wave

import numpy as np

import music
from play_ng import NG, level_names, run


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "stereomadness"
    import re
    text = (NG.parent / "src" / "assets.c").read_text()
    sys.path.insert(0, str(NG.parent / "ws" / "tools"))
    order = re.findall(r"&level_(\w+)", text.split("game_levels[] = {")[1].split("};")[0])
    songs = re.search(r"FUR_LEVEL_SONGS \{ (.*?) \}", (NG.parent / "include" / "furnace_songs.h").read_text()).group(1).split(", ")
    song = songs[order.index(name)][4:].lower()
    d = music.song(song)
    v = music.tool().ym2610_adpcmb().decode([x for b in d for x in (b >> 4, b & 15)])
    ref = np.array(v, float)
    wav = NG / "build" / "sound.wav"
    out, _ = run(12000, '''
taps[4] = M:install_write_tap($level_no, $level_no + 1, "l", function(o, d, m) if not on then return (d & ~m) | (%d & m) end end)
every = function() set($debug_mode, 1) if not on and w($player) > 0 then on = true print("T " .. mc.time:as_double() .. " " .. w($mus_frame)) end
  if on and r($end_st) > 1 then print("Z " .. mc.time:as_double() .. " " .. w($mus_frame)) mc:exit() end end''' % level_names().index(name), wav=wav)
    t, z = ([float(x) for x in next(o for o in out if o.startswith(k)).split()[1:]] for k in ("T ", "Z "))
    w = wave.open(str(wav))
    hz, ch = w.getframerate(), w.getnchannels()
    x = np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(-1, ch).mean(1)
    rate = music.STEP_B / 65536 * 8e6 / 144
    print("recording %.1f s, %d Hz, loudest %d; the song %.1f s; frames of the song / seconds: %.3f" % (len(x) / hz, hz, abs(x).max(), len(ref) / rate, (z[1] - t[1]) / (z[0] - t[0])))
    start = t[0] - t[1] / 59.1856                       # where frame 0 of the song was
    N = 1 << 17
    for at in np.arange(5, min(z[0] - t[0], len(ref) / rate) - 5, 10):
        n = int(2 * hz)
        i = int((start + at) * hz)
        a = x[i:i + n]
        b = np.interp((at - 1 + np.arange(2 * n) / hz) * rate, np.arange(len(ref)), ref)
        c = np.fft.irfft(np.fft.rfft(b, 4 * n) * np.conj(np.fft.rfft(a - a.mean(), 4 * n)))[:n]
        k = int(np.argmax(c))
        r = c[k] / np.sqrt((a ** 2).sum() * (b[k:k + n] ** 2).sum() + 1)
        print("  at %3d s: the sound is %+.0f ms off (likeness %.2f)" % (at, (k / hz - 1) * 1000, r))


if __name__ == "__main__":
    main()
