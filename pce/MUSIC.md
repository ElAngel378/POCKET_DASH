# PC Engine music

`pce/music/*.fur` are made from the Game Boy songs in `music/Furnace`. Edit the Game Boy song and
convert again; changes made to a converted file are lost the next time.

    python pce/tools/fur_gb2pce.py music/Furnace/*.fur -o pce/music
    python pce/tools/check_convert.py music/Furnace/DryOut.fur -v
    python pce/tools/fur_gb2pce.py music/Furnace/*.fur -o pce/music_smooth --smooth

The first line converts (a few seconds for all songs). The second plays both versions in the
command-line Furnace that fur2gb builds, and compares pitch and loudness tick by tick. The third makes a second set whose wave channel is
smoothed from the GB's 16 heights to the PCE's 32; only waves that get cleaner are changed.

## Channels

| Game Boy | PC Engine |
|---|---|
| Pulse 1, Pulse 2 | 1, 2 (four pulse waves for the duties) |
| Wave | 3 |
| Noise | 5, in noise mode |
| - | 4 and 6 are free (sound effects; 6 can do noise too) |

## What is not one to one

- **Instruments split.** The PCE has no hardware envelopes, so an instrument that uses one becomes a
  volume macro per start volume ("Lead v12"); noise becomes one per note ("Snare n108").
- **Volume** is logarithmic on the PCE, 1.5 dB a step, so levels are up to 0.75 dB off.
- **Short noise** does not exist. The tick where a drum uses it plays a buzz wave instead.
- **Low noise** (under 1.8 kHz) does not exist either; it plays at the lowest rate and sounds
  brighter. The converter says which songs have it.
- **Very fast noise** plays at the PCE's highest rate, turned down to match, since slower noise is louder.
- **Extra subsongs** are left out (Deadlocked has two).
- The files ask for the HuC6280A (fewer pops). Chip Manager in Furnace can switch it.
