# Pocket Dash for Neo Geo Pocket Color

The Neo Geo Pocket Color version of [Pocket Dash](https://github.com/ElAngel378/POCKET_DASH), a demake of Geometry Dash for the Game Boy.
The Game Boy version is on the branch `main`; this branch has only what the Neo Geo Pocket Color build needs from it (levels,
graphics, menus, songs). It also uses code and tools of the WonderSwan and Neo Geo versions (`ws/`, `neogeo/`).

The game: [ngpc/bin/POCKETDASH.ngc](https://github.com/ElAngel378/POCKET_DASH/raw/refs/heads/ngpc/ngpc/bin/POCKETDASH.ngc)

How to build it and how it works: [ngpc/README.md](ngpc/README.md). Tools that compare it with the Game Boy version need that version's ROM and
symbols (`bin/POCKETDASH.gb`, `.noi`), built from `main`.

## Taking over changes from main

Merge `main` into this branch. Files that were removed here and changed there show up as conflicts: keep them removed
(`git rm`). Files new in `main` come along, remove those the Neo Geo Pocket Color version doesn't use. Then build again.
