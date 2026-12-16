# Q&A

### Graphics

**Q: Why are some colours wrong on Game Boy Color, mostly in the later 1.6 levels?**<br>
A: It's a hardware limit. The background is made of 8x8 pixel tiles, and each tile can only use one palette of 4 colours. Levels from 1.6 stack a lot of objects on top of each other, so objects that need different colours often end up in the same tile. Then one palette has to do for all of them, and some parts get the closest colour it has.

**Q: Why do only some parts of a saw spin?**<br>
A: On the Game Boy Color most saws now spin whole. Where a saw overlaps something else (a block, a spike, a decoration), that piece needs tiles of its own with both drawn in them, for every frame of the spin. Video memory only holds so many of those, so in very crowded places some pieces (and some other spinning objects) still stand still. On the original Game Boy there is no time to copy them, so there those pieces never spin.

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
