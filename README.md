# Pocket Dash for PC Engine

The PC Engine version of [Pocket Dash](https://github.com/ElAngel378/POCKET_DASH), a demake of Geometry Dash for the Game Boy.
The Game Boy version is on the branch `main`; this branch has only what the PC Engine build needs from it (levels,
graphics, menus, songs).

The game: [pce/bin/POCKETDASH.pce](https://github.com/ElAngel378/POCKET_DASH/raw/refs/heads/pc-engine-port/pce/bin/POCKETDASH.pce)

How to build it and how it works: [pce/GAME.md](pce/GAME.md). Tools that compare it with the Game Boy version need that version's ROM and
symbols (`bin/POCKETDASH.gb`, `.noi`), built from `main`.

## Taking over changes from main

Merge `main` into this branch. Files that were removed here and changed there show up as conflicts: keep them removed
(`git rm`). Files new in `main` come along, remove those the PC Engine version doesn't use. Then build again.
