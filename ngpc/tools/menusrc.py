#!/usr/bin/env python3
"""The GBC's menus for this console: ws/tools/menusrc.py makes their files (ngpc/gen/menu/*.c), here without what the WonderSwan's wider
screen needed."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "ws" / "tools"), str(ROOT / "tools")]
_s = importlib.util.spec_from_file_location("menusrc_ws", ROOT / "ws" / "tools" / "menusrc.py")
M = importlib.util.module_from_spec(_s)
_s.loader.exec_module(M)


def drop(d, f, *starts):
    """without the replacements of a text that has this in it"""
    for s in starts:
        k = [t for t in d[f] if s in t[0]]
        assert len(k) == 1, (f, s, len(k))
        d[f].remove(k[0])


def change(d, f, a, b):
    n = 0
    for i, t in enumerate(d[f]):
        j = 1 if d is M.SUBS else 2
        if a in t[j]:
            n += 1
            d[f][i] = t[:j] + (t[j].replace(a, b),) + t[j + 1:]
    assert n, (f, a)


def main():
    M.OUT = ROOT / "ngpc" / "gen" / "menu"
    M.OUT.parent.mkdir(parents=True, exist_ok=True)
    S, C = M.SUBS, M.CUTS
    change(S, "save_manager.c", "MK_FP(0x1000, 0)", "SAVE_AT(0)")
    change(S, "stats.c", "MK_FP(0x1000, STATS_OFS)", "SAVE_AT(STATS_OFS)")
    # the level card moves as on the Game Boy
    del S["@state_new_menu_select.c"]
    drop(S, "state_new_menu_select.c", "uint8_t fx = ", "(uint8_t)(fx + 8)", "uint8_t lx = ")
    f = "state_menu.c"
    drop(S, f, "#define MC_START_X", "mc_x >= 161", "sp_x[i] = 184", "(int16_t)sx - 24", "(int16_t)(152 - ", "uint8_t ox = ", "#define CR_PASS")
    change(S, f, '"DEMAKE FOR THE", "WONDERSWAN COLOR", ""', '"DEMAKE FOR THE", "NEO GEO POCKET", ""')
    change(S, "state_intro.c", '"`WONDERSWAN COLOR",\n    ""', '"`NEO GEO POCKET",\n    "`COLOR"')
    # the songs the WonderSwan does not have
    drop(C, f, "#ifdef FUR_SCHEMINGWEASEL", "    if (setting_music_enabled) {   // back to the menu theme")
    del C["state_intro.c"]
    S[f].append(("    if (_cpu == CGB_TYPE) draw_sky();   // (DMG: no sky, like DMG gameplay)\n",
                 "    draw_sky();\n    { extern uint8_t gbc_gap, gbc_clear; gbc_gap = 0; gbc_clear = 20; }\n"))
    S["help_text.c"] = [("*START* PAUSES", "*OPTION* PAUSES")]
    S["state_settings.c"].append(("PRESS $START$ AND $A$", "PRESS $OPTION$ AND $A$"))
    change(S if any("(uint16_t)id << 7" in t[1] for t in S[f]) else C, f, "(uint16_t)id << 7", "(uint16_t)id << 6")     # (a picture is 64 bytes here)
    change(S, "stats_page.c", "    ws_wide(0);\n", "    { extern uint8_t gbc_gap, gbc_clear; gbc_gap = 24; gbc_clear = 4; }\n")
    # there is no SELECT: Option opens the statistics, A alone starts a level
    for f in ("state_new_menu_select.c", "state_level_select.c"):
        S.setdefault(f, []).extend([("pressed & (J_A | J_START)", "pressed & J_A"), ("pressed & (J_B | J_SELECT)", "pressed & (J_B | J_START)")])
    M.main()


if __name__ == "__main__":
    main()
