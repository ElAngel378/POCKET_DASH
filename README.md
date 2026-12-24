# Pocket Dash for Neo Geo

The Neo Geo version of [Pocket Dash](https://github.com/ElAngel378/POCKET_DASH), a demake of Geometry Dash for the Game Boy.
The Game Boy version is on the branch `main`; this branch has only what the Neo Geo build needs from it (levels,
graphics, menus, songs). It also uses tools, art and songs of the WonderSwan version (`ws/`).

The game: [neogeo/bin/pocketdash.zip](https://github.com/ElAngel378/POCKET_DASH/raw/refs/heads/neo-geo/neogeo/bin/pocketdash.zip)

How to build it and how it works: [neogeo/README.md](neogeo/README.md). Tools that compare it with the Game Boy version need that version's ROM and
symbols (`bin/POCKETDASH.gb`, `.noi`), built from `main`.

## Taking over changes from main

Merge `main` into this branch. Files that were removed here and changed there show up as conflicts: keep them removed
(`git rm`). Files new in `main` come along, remove those the Neo Geo version doesn't use. Then build again.
