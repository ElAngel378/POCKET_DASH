# Pocket Dash for Game Gear

The Game Gear version of [Pocket Dash](https://github.com/ElAngel378/POCKET_DASH), a demake of Geometry Dash for the Game Boy.
The Game Boy version is on the branch `main`; this branch has only what the Game Gear build needs from it (levels,
graphics, menus, songs).

The ROM: [gg/build/POCKETDASH.gg](gg/build/POCKETDASH.gg).
A first try for the Master System, with borders (made from the same code): [gg/build/POCKETDASH.sms](gg/build/POCKETDASH.sms).

How to build it and how it works: [gg/README.md](gg/README.md).

## Taking over changes from main

Merge `main` into this branch. Files that were removed here and changed there show up as conflicts: keep them removed
(`git rm`). Files new in `main` come along, remove those the Game Gear doesn't use. Then convert and build again.
