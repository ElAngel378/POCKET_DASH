# Pocket Dash for WonderSwan Color

The WonderSwan Color version of [Pocket Dash](https://github.com/ElAngel378/POCKET_DASH), a demake of Geometry Dash for the Game Boy.
The Game Boy version is on the branch `main`; this branch has only what the WonderSwan Color build needs from it (levels,
graphics, menus, songs).

The game: [ws/bin/POCKETDASH.wsc](https://github.com/ElAngel378/POCKET_DASH/raw/refs/heads/wonderswan/ws/bin/POCKETDASH.wsc)

How to build it and how it works: [ws/README.md](ws/README.md). Tools that compare it with the Game Boy version need that version's ROM and
symbols (`bin/POCKETDASH.gb`, `.noi`), built from `main`.

## Taking over changes from main

Merge `main` into this branch. Files that were removed here and changed there show up as conflicts: keep them removed
(`git rm`). Files new in `main` come along, remove those the WonderSwan Color version doesn't use. Then build again.
