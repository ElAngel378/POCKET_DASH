# PC Engine music

`pce/music_smooth/*.fur` are the songs the port uses, made from the Game Boy songs in `music/Furnace`.
Edit the Game Boy song and convert again; changes made to a converted file are lost the next time.

    python pce/tools/fur_gb2pce.py music/Furnace/*.fur -o pce/music_smooth --smooth
    python pce/tools/check_convert.py music/Furnace/DryOut.fur -v

The first line converts (a few seconds for all songs). The second plays both versions in the
command-line Furnace that fur2gb builds, and compares pitch and loudness tick by tick. `--smooth`
smooths the wave channel from the GB's 16 heights to the PCE's 32; only waves that get cleaner are
changed. `pce/music` is the same without `--smooth`, no longer used: the smooth waves were picked by ear.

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

## Playing them

    sh pce/tools/build_trace.sh            # once: Furnace that also logs the chip's writes (needs fur2gb's build)
    python pce/tools/build_jukebox.py      # pce/bin/PDMUSIC.pce, the music test ROM
    python pce/tools/check_player.py       # plays every song in Mesen, compares it with Furnace tick by tick

- `tools/mus_compile.py` packs what Furnace writes into one byte stream per channel (format at its top),
  `src/music.s` plays them from the timer interrupt. About 450 KB for all songs.
- **Clicks:** a wave loaded into a sounding note must start where the old one was. The compiler works that
  out from the timer's real tick lengths and the player's own cycle counts (`COST`): after changing
  `music.s`, look at check_player.py's phase numbers. Nothing may hold up the timer interrupt either.
- Electrodynamix and Scheming weasel have an uneven tempo, so their loop is a tick off, as on the GB.
- check_player.py plays only what changed; everything takes about 2 minutes.
- Assembler: ca65 from famidash-main/BIN (`CC65_BIN` for another place).

## Samples

Play, quit and level complete are the Game Boy's own sounds, resampled by `samples()` in build_game.py to the timer's
fastest rate (6991 Hz), 4 bits; value 0 ends one. `smp_start` plays one on channel 3 (direct output). Meanwhile the timer
interrupt comes 6991 times a second and counts the song's ticks off itself, so the song keeps its tempo. Sound effects
wait while a sample plays (both use channel 3).

Practice mode plays `StayInsideMe.fur`; it goes on over deaths.

## In step with the level

A late frame or a mirror portal (5-6 frames without a picture) holds the level up, so the song waits too: `mus_ahead` in
music.s counts the time the song has played minus the pictures the level has made; while it is ahead, timer interrupts
don't count. They stay within 2 frames of each other in all levels. Not in menus and practice mode.
