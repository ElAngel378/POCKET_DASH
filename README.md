<p align="center">
  <img src=".github/artwork/pocketdash_banner.png" width="500">
</p>

# Pocket Dash

### Pocket Dash (or Geometry Dash Pocket/GDP) is a demake of Geometry Dash for the DMG and GBC Game Boy!
Info: The project was renamed to Pocket Dash, and was formerly known as GB DASH

### Images:
<p align="center">
  <img src=".github/artwork/cgb_title.png" width="32%">
  <img src=".github/artwork/cgb_dryout_17.png" width="32%">
  <img src=".github/artwork/cgb_jumper_21.png" width="32%">
</p>

<p align="center">
  <img src=".github/artwork/cgb_cycles_45.png" width="32%">
  <img src=".github/artwork/cgb_clutterfunk_5.png" width="32%">
  <img src=".github/artwork/cgb_clutterfunk_56.png" width="32%">
</p>

<p align="center">
  <img src=".github/artwork/cgb_toe_1.png" width="32%">
  <img src=".github/artwork/cgb_electroman_35.png" width="32%">
  <img src=".github/artwork/cgb_electroman_57.png" width="32%">
</p>

<p align="center">
  <img src=".github/artwork/cgb_clubstep_27.png" width="32%">
  <img src=".github/artwork/cgb_clubstep_65.png" width="32%">
</p>

<p align="center">
  <img src=".github/artwork/dmg_polargeist_9.png" width="32%">
  <img src=".github/artwork/dmg_jumper_54.png" width="32%">
  <img src=".github/artwork/dmg_xstep_17.png" width="32%">
</p>

---
# About
Experience the ultimate rage-inducing rhythm platformer on a crisp 160x144 screen: in full colour on the Game Boy Color, or in 4 shades of green (or gray) on the original Game Boy! Built from scratch for real Game Boy hardware.

Unlike GB Dash by TiTi, this one features a Famidash-style gameplay with the actual original levels, and support for the original (DMG) Game Boy!

This game is being actively developed (coding and music) by Sotos_24 and ElAngel378

# Features
- Every main level from Stereo Madness to Clubstep, plus Extra Levels
- Game modes: Cube, Ship, Ball and UFO
- Accurate physics and collision
- Mechanics and objects up to Geometry Dash 1.6, including inverted gravity, mirror mode and fading blocks
- Practice mode with checkpoints (placed by hand or automatically)
- Music covers of every song, played by a Furnace-accurate Game Boy driver ([more info](docs/MUSIC.md)), and a music test
- Icon select, level complete screen, saved progress
- Settings for the look and the camera (background and parallax, background mode, cube and ship camera), flipped A and B buttons, and a help menu (how to play, credits)
- Runs on the original Game Boy (DMG), Game Boy Color and Super Game Boy
- Tested on Mesen, SameBoy, mGBA, Gambatte, BGB, Gearboy and VBA-M, with fixes for each emulator's sound quirks
- Make your own levels in Tiled ([guide](docs/MAKING_LEVELS.md))

---

# Download 
### Download the latest Nightly build here: <a href="https://github.com/ElAngel378/GBDASH/releases/download/nightly/POCKETDASH.gb"><ins>DOWNLOAD</ins></a>
**WARNING!** These are constantly changing and might be broken.
### Alternatively, download the latest stable build in the releases tab.
> **Note:** the latest release (Demo v0.3, September 2026) is very outdated now. Until the next release, the nightly build above is the way to play the current game.

---

# Q&A

### Graphics

**Q: Why are some colours wrong on Game Boy Color, mostly in the later 1.6 levels?**<br>
A: It's a hardware limit. The background is made of 8x8 pixel tiles, and each tile can only use one palette of 4 colours. Levels from 1.6 stack a lot of objects on top of each other, so objects that need different colours often end up in the same tile. Then one palette has to do for all of them, and some parts get the closest colour it has.

**Q: Why do only some parts of a saw spin?**<br>
A: The spinning parts are a set of tiles that all saws share. Where a saw overlaps something else (a block, a spike, a decoration), that piece needs a tile of its own with both drawn in it, and those tiles stand still. This one might be fixable in the future.

**Q: Why is there no moving background in the levels on the original Game Boy (DMG)?**<br>
A: It's too slow for it. The background moves by redrawing 48 tiles again and again, which the Game Boy Color does with a fast copy (HDMA) that the original doesn't have. The background tiles are also kept in the Game Boy Color's second bank of video memory, which the original doesn't have either.

**Q: Why do blocks and spikes have a plain box around them on Game Boy Color?**<br>
A: There is only one background layer, so a tile shows either the moving background or the object, not both. The empty part of an object's tile is filled with the sky colour.

### Emulators and consoles

**Q: Why does the music sound wrong?**<br>
A: It's most likely the emulator. The music uses some tricks of the real sound chip that not every emulator copies correctly. In mGBA, set the Game Boy model to Game Boy Color (CGB), or use a more accurate emulator like SameBoy or Mesen. If you use another one, update it first: older versions of Gambatte (also used by some phone emulators) can skip drum hits.

**Q: How do I play it in colour?**<br>
A: It's the same ROM for every model. If it shows up in grey or green, set your emulator's model to Game Boy Color.

**Q: Does it work on a real Game Boy?**<br>
A: It's made for real hardware, but we mostly test on emulators. You need a flash cart that supports MBC5 and 4 MB (32 Mbit) ROMs. If something doesn't work on yours, tell us which console and cart you used.

### The game

**Q: The game is broken or a level is missing. What do I do?**<br>
A: Check that you have the latest nightly build: the last release is very old. If it still happens, open an issue with your emulator or console, the level and the percentage.

---

# Building from source

**Windows:** double-click **`build.bat`**. That's it. It downloads what it needs the first time (Python, Pillow and GBDK 4.5.0, all inside the project's `.tools` folder), and the ROM ends up at `bin/POCKETDASH.gb`.

**Linux and macOS:** run `./build.sh` (only `python3` has to be installed already).

Useful extras:

```
build my_level     builds the game and starts that level in your emulator
build --clean      throws away the temp files and builds everything again
build --jobs 4     compiles fewer files at once, if your computer struggles
```

**Pocket Dash needs GBDK 4.5.0 exactly.** GBDK 4.6.0 builds a ROM that breaks when you go high up in a level, and other versions are untested. If you already have GBDK 4.5.0, set the `GBDK` environment variable or keep it in `C:/gbdk` and it will be used instead; the build skips any other version and downloads 4.5.0. Developers can still use `make` (it needs GBDK 4.5.0 and GNU Make), after running `python tools/build_levels.py` if the levels changed.

## Making levels

Levels are made in [Tiled](https://www.mapeditor.org). Double-click **`new_level.bat`**, build your level, and press **F5** in Tiled to play it. The full guide, with pictures: **[docs/MAKING_LEVELS.md](docs/MAKING_LEVELS.md)**.

## Music

Every song is made in [Furnace](https://github.com/tildearrow/furnace) and played by [fur2gb](https://github.com/Soteris24/fur2gb), a Game Boy music driver made for this project. It plays each song exactly as Furnace does, register write for write. The build downloads it by itself, so you don't need to install anything extra.

How to add songs and how the driver works: **[docs/MUSIC.md](docs/MUSIC.md)**.

---

# Development Info

| Contributor | Contribution |
|---|---|
|[**Sotos_24**](https://github.com/Soteris24) **and** [**ElAngel378**](https://github.com/ElAngel378)|**Project creators and lead developers**|
|[Sotos_24](https://github.com/Soteris24) | Code (main code), Music, Graphics <sub>*when I feel like it*</sub> |
|[ElAngel378](https://github.com/ElAngel378) |Code (optimize), Music, Graphics|
|[Crafty Jumper](https://github.com/Crafty-Jumper) | Music, Graphics |
|[Ziqiangao](https://github.com/ziqiangao/)| Tools, Music, Graphics|
|PBaxx | Graphics |
|Finntendo | Graphics |
|[Switchroot](https://github.com/switchroot1) | Graphics |
|BobAJoeJoe | Graphics, Music |
|Ranedom | Graphics |
|NerdBoy628 | Music |
|[UserSniper](https://github.com/usersniper) | Music |
|[KirikkSiSq](https://github.com/KirikkSiSq) | Levels |
|Claude (LLM) | Code, NO music or graphics |

**Music credits:** which song was made by whom is listed in [docs/MUSIC.md](docs/MUSIC.md#music-credits).


---

# TODO
- Graphical improvements

---

# Contributing 

**Ways of Contributing**
1. Join the [Discord](https://discord.gg/cg8NRGxJTv)
2. Pull Requests
3. Contacting the main devs
4. Do NOT open issues for a discussion.
5. Any issues can be reported in the issues tab.

# Thank you
### To <a href="https://github.com/tfdsoft/famidash"><ins>TFDSoft</ins></a> , the Famidash team for assets (such as level files, graphics)
### To <a href="https://github.com/AleFunky/geometry_dash_advance"><ins>Geometry Dash Advance</ins></a> (AleFunky and the GDA team), for graphics of the 1.6 objects, level colours and physics
### And, of course, the game we all love: Geometry Dash by RobTop Games.
### AI Disclosure

AI tools (LLMs) are used in this project. Up to release 0.3 they were only used for things like boilerplate code, optimizing parts of the code and brainstorming solutions.

After release 0.3 there is some vibecoding. Development is much faster that way, and as I have school and other things going on, it lets me keep working on the game while focusing on my studies. It also generally makes the whole process easier, and in my experience it leads to fewer bugs and optimizes very well.

Developing for the original 1989 Game Boy with GBDK 2020 still requires a solid understanding of things like memory management, bank switching, hardware registers and low-level C/Assembly optimization, so the direction, decisions, testing and debugging are still done by us.
