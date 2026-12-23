# 8 channels of samples on the WonderSwan Color

An experiment: Geometry Dash Advance's songs (`ws/music`) played as Maxmod does on the GBA, in `ws/bin/MIXTEST.wsc`.
A: the next way of playing them. Left, right: the song.

The processor mixes 8 samples at 12000 values a second, exactly 201 a frame, one a screen line. Three ways out:

1. all in channel 2, which plays 8-bit samples by itself (sound DMA)
2. two in each of the four waveform channels, whose waveforms are replaced all the time: every 32 lines one port write moves all four on
3. four in channel 2, four in channels 1 and 3 together: the upper 4 bits at volume 15, the lower 4 at volume 1

| | |
|---|---|
| `xm.py` | a module, played tick by tick; its samples, resampled so that nothing whistles |
| `mix.S`, `main.c` | the mixer: 9 clocks a sample plus memory waits |
| `mixtest.py` | builds the ROM |
| `check.py` | the converted songs against libopenmpt |
| `test.py` | the console's sound memory in Mesen against the calculated samples; processor time |
| `listen.py` | sound files of the three ways, and their noise |

Not known: the place in a waveform where a real console starts (ways 2 and 3 need it, `START_WAIT`); found out in Mesen only.
