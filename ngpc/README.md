# Pocket Dash, Neo Geo Pocket Color (being made)

The WonderSwan Color version's code (`ws/`) on SNK's handheld. Notes while it is made:

## C for this processor
No free C compiler for the TLCS-900/H is good enough yet, so gcc for the 8086 (the WonderSwan's, `ia16-elf-gcc -S -masm=intel
-march=i80186 -mregparmcall -mcmodel=medium -msegelf -fno-jump-tables`) compiles, and `tools/translate.py` turns its assembly into
TLCS-900/H: registers, flags and calls are nearly the same. `tools/link.py` puts code and data in the ROM (from 0x200000). A far
pointer is segment = address >> 16, offset = address & 0xFFFF; no object crosses 64 KB. Main code runs in register bank 0; bank 1
holds es / ds, bank 3 is the BIOS's. The upper halves of XHL XIX XIY XIZ must be 0 at any time (interrupts have to keep all this).

## Graphics plan
- Screen 160 x 152; plane 1 the level, plane 2 the background (its own speed), 64 sprites, 512 tiles (0xA000) for all of them.
- A map tile has 3 colours + see-through, 16 palettes a plane. The WonderSwan's map pixels are numbers of 16 (+ 16 shaded) level
  colours (`pal_take` in `ws/src/start.c`): a palette here is three of those numbers, filled in at each colour step. The converter packs
  the tiles' sets of colours into 16 triples and joins the nearest colours of tiles with more.
- Player at x 32 as on the Game Boy.

## Tests
`tools/emu.py` (to write) uses NgpCraft's emulator core (`core/native.py`, NativeMachine: run_frames, read, framebuffer, hygiene checks).
