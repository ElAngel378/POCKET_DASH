#!/usr/bin/env python3
"""The GBC's menus for the WonderSwan Color: their files from src/ as they are (ws/gen/menu/*.c), and what they need of the rest
of the game (consts.c: font, level list; help_tiles.c). ws/src/gbc.c draws them. A change to a file is a replacement below; it
has to be there exactly once. Their constants stay in the ROM (ws/menu/menu.h), so a table's texts get names of their own."""
import re
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
SRC, OUT = ROOT / "src", ROOT / "ws" / "gen" / "menu"
FILES = ["state_new_menu_select.c", "graphics/menu_select_bg.c", "state_level_select.c", "state_settings.c", "graphics/settings_bg.c",
         "state_icon_select.c", "graphics/icon_select_bg.c", "graphics/icon_catalog.c", "graphics/icon_pages.c", "graphics/icon_previews.c",
         "state_music_test.c", "state_intro.c", "graphics/logo.c", "state_menu.c", "graphics/menu_bg.c", "graphics/rainbow.c", "help_text.c",
         "stats.c", "stats_page.c", "save_manager.c", "look.c"]
FAR = ("volatile uint8_t *", "volatile uint8_t __far *")
SUBS = {
    "save_manager.c": [("((volatile uint8_t *)0xA000)", "((volatile uint8_t *)MK_FP(0x1000, 0))"), FAR + (0,)],
    "stats.c": [("static uint8_t *rec_addr", "static uint8_t __far *rec_addr"),
                ("uint8_t *p = (uint8_t *)(0xA000u + STATS_OFS);", "uint8_t __far *p = (uint8_t __far *)MK_FP(0x1000, STATS_OFS);"),
                ("        memcpy(rec_addr(slot), &r, STATS_REC);", "        uint8_t __far *to = rec_addr(slot);\n        for (uint8_t i = 0; i < STATS_REC; i++) to[i] = ((uint8_t *)&r)[i];")],
    "stats_page.c": [("    if (_cpu == CGB_TYPE) {\n        palette_color_t *p", "    ws_wide(0);\n    if (_cpu == CGB_TYPE) {\n        palette_color_t *p"),
                     ('#include "furplayer.h"\n', "#define fur_copy_banked(d, s, n, b) memcpy(d, s, n)\n")],
    "state_level_select.c": [("        set_bkg_attributes(0, 0, 20, 18, list_attr);\n", "        set_bkg_attributes(0, 0, 20, 18, list_attr);\n        ws_wide(0);\n")],
    "state_settings.c": [
        # (gcc calls through a table in the ROM with ds still there: the pointer comes from RAM)
        ("            item->on_change(*item->val_ptr);\n", "            void (* volatile change)(uint8_t) = item->on_change;\n            change(*item->val_ptr);\n"),
        ('    { "MUSIC FIX",    SETTING_TYPE_TOGGLE, &setting_music_fix,        0, 1, toggle_labels, on_music_fix, 0 },\n', ""),
        ("    sound_init();\n", ""),
        ('&ui_bg_mode,               0, 3,', '&ui_bg_mode,               0, 1,'),
        ("SETTINGS_BG_HEIGHT, settings_bg_attributes);\n", "SETTINGS_BG_HEIGHT, settings_bg_attributes);\n        ws_wide(0);\n")],
    "state_new_menu_select.c": [("        setup_cgb_attributes();\n", "        setup_cgb_attributes();\n        ws_wide(1);\n"),
        # (off the Game Boy's screen, but not off this one)
        ("    uint8_t fx = (uint8_t)((uint8_t)(FACE_SPR_X - scx) + 8);", "    int16_t s = ws_slide;\n    uint8_t fx = ws_x(FACE_SPR_X + 8 - s), fx2 = ws_x(FACE_SPR_X + 16 - s);"),
        ("(uint8_t)(fx + 8)", "fx2", 2),
        ("    uint8_t lx = (uint8_t)((uint8_t)(24 - scx) + 8);\n    uint8_t rx = (uint8_t)((uint8_t)(128 - scx) + 8);", "    uint8_t lx = ws_x(32 - s), rx = ws_x(136 - s);")],
    # (the card's way out is longer: over the wider screen's edge)
    "@state_new_menu_select.c": [
        ("static const uint8_t scx_table_right[SPRING_ANIM_FRAMES] = {\n    0, 35, 80, 120, 145, 180, 215, 242, 254, 6, 14, 18, 17, 13, 7, 0, 253, 251, 253, 255, 0",
         "static const int16_t scx_table_right[SPRING_ANIM_FRAMES] = {\n    0, 40, 98, 160, -160, -98, -46, -14, -2, 6, 14, 18, 17, 13, 7, 0, -3, -5, -3, -1, 0"),
        ("static const uint8_t scx_table_left[SPRING_ANIM_FRAMES] = {\n    0, 221, 176, 136, 111, 76, 41, 14, 2, 250, 242, 238, 239, 243, 249, 0, 3, 5, 3, 1, 0",
         "static const int16_t scx_table_left[SPRING_ANIM_FRAMES] = {\n    0, -40, -98, -160, 160, 98, 46, 14, 2, -6, -14, -18, -17, -13, -7, 0, 3, 5, 3, 1, 0"),
        ("extern const unsigned char FontPusab[];\n\nstatic void setup_menu_select_font", "#define level_banner_scx ws_slide\nextern const unsigned char FontPusab[];\n\nstatic void setup_menu_select_font")],
    "state_icon_select.c": [("(sel_slot - shown_page * ICONS_PER_PAGE)", "(sel_slot % ICONS_PER_PAGE)", 0),     # (gcc: "aad $-12")
                            ("    set_bkg_tiles(0, 0, 20, 18, icon_select_bg_map);\n", "    set_bkg_tiles(0, 0, 20, 18, icon_select_bg_map);\n    ws_wide(2);\n")],
    "state_music_test.c": [
        ("measure_levels(level, env, env_cnt, last_nrx2);\n\n        uint8_t joy", "ws_levels_get(level);\n\n        uint8_t joy"),
        ("static const char * const fur_names[] = FUR_SONG_NAMES;", "#undef FUR_NUM_SONGS\n#define FUR_NUM_SONGS ws_music_n\nextern const uint8_t ws_music_n;\nextern const char * const fur_names[];"),
        ("    music_play_fur(track_idx);", "    ws_song(track_idx);"),
        ("        NR41_REG = 0x00;\n        NR42_REG = 0xF2;\n        NR43_REG = 0x43;\n        NR44_REG = 0x80;\n", "        ws_crash();\n"),
        ('    draw_fixed_text(0, 2, "--------------------", 20);\n', '    draw_fixed_text(0, 2, "--------------------", 20);\n    ws_row(2);\n'),
        ('    draw_fixed_text(0, 13, "--------------------", 20);\n', '    draw_fixed_text(0, 13, "--------------------", 20);\n    ws_row(13);\n')],
    "state_intro.c": [('"`DEMAKE FOR THE",\n    "`GAME BOY AND",\n    "`GAME BOY COLOR",', '"`DEMAKE FOR THE",\n    "`WONDERSWAN COLOR",\n    "",')],
    "look.c": [("    famidash_set_bg_accent(p[2], p[1]);   // the background decorations too\n", "")],
    "state_menu.c": [
        ("(uint8_t)(-(int8_t)sky_scx) & 63u;", "(uint8_t)-sky_scx;", 2), ("(uint8_t)(-(int8_t)(frame_counter >> 1)) & 63u;", "(uint8_t)-(uint8_t)(frame_counter >> 1);", 2),     # (GDA's background: 256 px)
        ("#define GROUND_ROW ", "#undef GROUND_ROW\n#define GROUND_ROW "),
        ('#include "title_buttons.h"\n', '#include "title.h"\n'), ('#include "bg_parallax.h"\n', ""),
        ("static uint8_t tb_cgb_place(uint8_t slot) __nonbanked;\n", ""), ("        slot = tb_cgb_place(slot);\n", ""),
        ("static void ground_rows_hblank(uint8_t phase) __nonbanked;\n", ""),
        ("#define MC_START_X (-17)", "#define MC_START_X (-49)"), ("mc_x >= 161", "mc_x >= 193"),
        ("    draw_sky();\n    if (_cpu == CGB_TYPE) {\n        VBK_REG = 1;\n        fill_bkg_rect(0, 0, 20, 2, 1); ", "    draw_sky();\n    ws_title(2);\n    if (_cpu == CGB_TYPE) {\n        VBK_REG = 1;\n        fill_bkg_rect(0, 0, 32, 2, 1); "),
        ("fill_bkg_rect(0, GROUND_ROW, 20, GROUND_ROWS, 4);", "fill_bkg_rect(0, GROUND_ROW, 32, GROUND_ROWS, 4);", 3),
        ("fill_bkg_rect(0, 0, 20, CR_ROWS, CR_PAL_TEXT);", "fill_bkg_rect(0, 0, 32, CR_ROWS, CR_PAL_TEXT);"),
        ("fill_bkg_rect(0, 0, 20, CR_ROWS, HP_PAL_TEXT);", "fill_bkg_rect(0, 0, 32, CR_ROWS, HP_PAL_TEXT);"),
        ("        fill_bkg_rect(0, r, 20, 1, pal);", "        fill_bkg_rect(0, r, 32, 1, pal);"),
        ("    menu_load_playbutton_gfx();\n", ""), ("        tb_cgb_cores();\n", ""),
        ("        tb_cgb_load_gfx();\n        for (uint8_t i = 0; i < TB_CORE_PAL_COUNT; i++)   // BG palettes 2, 5, 6, 7\n            fade_set_bkg_palette(i ? (uint8_t)(4 + i) : 2, 1, &tb_core_pals_ram[i * 4]);\n", ""),
        ("        tb_dmg_init();\n        tb_dmg_sky_init();\n", ""), ("        tb_dmg_show(sky_scx);\n", ""),
        ("if (!popup) mc_update();", "if (!popup) mc_update(); else ws_run_y = 0;"),
        ("    mc_bank = BANK(cube_icon_frames);\n", "", 2),
        # the credits' spikes come from further out
        ("sp_x[i] = 184; ", "sp_x[i] = 248; "), ("(int16_t)sx - 24 - mc_x", "(int16_t)sx - 56 - mc_x"), ("(int16_t)(152 - ", "(int16_t)(184 - "),
        ("            uint8_t ox = (uint8_t)(sx - 16u + (c << 3));   // OAM x = screen x + 8\n            uint8_t on = sx && (uint8_t)(sx + (c << 3)) > 16u && ox < 168u;\n",
         "            uint8_t ox = ws_x((int16_t)sx - 48 + (c << 3));\n            uint8_t on = sx;\n"),
        ("#define CR_PASS  110", "#define CR_PASS  142"),
        ('"DEMAKE FOR THE", "GAME BOY", ""', '"DEMAKE FOR THE", "WONDERSWAN COLOR", ""'),
    ],
}
# from one text up to (not with) another: replaced
CUTS = {
    "state_menu.c": [
        ("static void menu_load_bg_gfx(void) __nonbanked {", "// The ground is a flat strip", """static void menu_load_bg_gfx(void) {
    set_bkg_data(LOGO_TILE_START, LOGO_TILE_COUNT, logo_tiles);
}

"""),
        ("static void build_ground_variants(void) {", "// phase = screen x of the first pillar", """static void build_ground_variants(void) { ws_ground_tiles(GROUND_TILE_BASE); }

"""),
        ("static void draw_ground(uint8_t phase) {", "// Music / settings button art", """static void draw_ground(uint8_t phase) {
    ws_ground = phase;
    if (!fade_hold) return;
    uint8_t row[32];                    // the whole map once, it scrolls by itself
    for (uint8_t k = 0; k < GROUND_ROWS; k++) {
        for (uint8_t x = 0; x < 32u; x++) row[x] = GROUND_TILE_BASE + (k << 3) + (x & 7u);
        set_bkg_tiles(0, (uint8_t)(GROUND_ROW + k), 32, 1, row);
    }
}

static void draw_sky(void) {
    ws_title(1);
    if (setting_show_bg_enabled) { ws_clear(0, 2, 32, GROUND_ROW - 2); return; }
    VBK_REG = 1;
    fill_bkg_rect(0, 2, 32, GROUND_ROW - 2, 3);
    VBK_REG = 0;
}

"""),
        ("    if (mc_mini) {\n        if (mc_mode == MODE_CUBE) {\n            mc_src", "    if (_cpu == CGB_TYPE) {             // (DMG: OBP0", """    if (mc_mode == MODE_CUBE) {
        uint8_t icon = mc_rnd() & 63u;
        if (icon >= NUM_CUBE_ICONS) icon -= NUM_CUBE_ICONS;
        mc_bank = icon;
    }
"""),
        ("// An image into RAM (it is in another ROM bank", "static void mc_update(void) {", ""),
        ("    if (mc_q_valid) {", "    if (mc_wait) {", "    ws_run_y = 0;\n"),
        ("    mc_q_id = id;\n", "// ---------------------------------------------------------------------------------------------\n// The help box:", """    uint8_t bank = ws_player_bank;
    uint16_t at = 0;
    if (mc_mode == MODE_CUBE) {
        const WsIcon *ic = ws_icons + mc_bank;
        bank = ic->bank; at = ic->at;
        id = mc_mini ? (uint8_t)(48u + (flip ? id + 12u : id)) : (uint8_t)(half_steps);
    } else if (mc_mini) {
        if (!flip) id += 200u;
        else id = (id >= MINI_UFO_FIRST) ? (uint8_t)(id + 240u - MINI_UFO_FIRST) : (uint8_t)(id + 243u - MINI_BALL_FIRST);
    } else id = (mc_mode == MODE_SHIP) ? (uint8_t)(id + 64u) : (mc_mode == MODE_UFO) ? (uint8_t)(id + 192u) : (uint8_t)(half_steps + 128u);
    ws_runner(bank, at + ((uint16_t)id << 7), mc_q_x, mc_q_y);
}

"""),
        ("// the page's icon: through mc_art_load", "#define hp_n", ""),
        ("    const uint8_t *icon;\n", "    hp_sprite_palettes(page);", "    help_load_icon(HP_T_ICON, page);\n"),
        ("// DMG sky below the band", "GameState update_credits_state", ""),
        ("        if (dmg_scroll) {", "        if ((frame_counter & 15) == 0) rainbow_due = 1;", ""),
        ("    if (dmg_sky_irq) {\n        menu_sky_scx = sky_scx;\n        disable_interrupts();\n        add_LCD(menu_stat_isr)", "    // DMG: the side buttons follow", ""),
        ("    if (dmg_sky_irq) {\n        menu_sky_scx = sky_scx;\n        disable_interrupts();\n        add_LCD(cr_stat_isr)", "    SHOW_BKG;\n    SHOW_SPRITES;\n    DISPLAY_ON;\n    bg_parallax_isr_start();", ""),
        ("        if (dmg_sky_irq && setting_parallax_enabled) menu_sky_scx", "        mc_update();", ""),
        ("    if (dmg_sky_irq) {\n        disable_interrupts();\n        remove_LCD(cr_stat_isr)", "    bg_parallax_isr_stop();\n    HIDE_SPRITES;\n    for", ""),
        ("            dmg_prep = sgb_title_sky", "        }\n        if (!popup)", ""),
        ("        sgb_title_load(", "    } else {", ""),
        # (no Scheming Weasel among GDA's songs: the menu's goes on)
        ("#ifdef FUR_SCHEMINGWEASEL", "    uint8_t page = 0, wipe = 0", ""),
        ("    if (setting_music_enabled) {   // back to the menu theme", "    return STATE_MENU;\n}\n\n// ----", ""),
    ],
    "state_music_test.c": [("static void measure_levels(", "static void update_cursor_sprite(", "")],
    "state_intro.c": [("#ifdef FUR_SPLASH", "    fade_from_black(2);\n\n    uint8_t prev_joy", "")],
}


def strings(t):
    """the texts of tables: far arrays of their own before the table"""
    n = [0]

    def table(m):
        at, decl = {}, []

        def one(s):
            if s[0] not in at:
                at[s[0]] = "txt_%d" % n[0]
                decl.append("static const char txt_%d[] = %s;\n" % (n[0], s[0]))
                n[0] += 1
            return at[s[0]]
        body = re.sub(r'"(?:[^"\\\n]|\\.)*"', one, m[0])
        return "".join(decl) + body
    # (a declaration at a line's start with = { ... };)
    return re.sub(r"^[ ]*(?:static )?const (?:char \*|SettingItem|SfxItem|Level )[^;={]*= \{.*?\};", table, t, flags=re.S | re.M)


def help_tiles():
    """How to Play's sprite tiles (src/graphics/pause_button_tiles.c help_load_tiles, its kinds 0..7)"""
    from gbc_tiles import c_bytes
    t = (SRC / "graphics/pause_button_tiles.c").read_text(encoding="utf8")
    pr = (SRC / "graphics/practice_button_cgb.inc").read_text(encoding="utf8")
    sp = (ROOT / "levels/chr_data/game_art/sprite_tiles.bin").read_bytes()
    obj = int(re.search(r"HELP_OBJ_BIN (\d+)", t)[1])
    o = c_bytes(t, "help_outline_tiles[2][64] =")
    k = [sp[(obj + a) * 16:(obj + a + n) * 16] for a, n in ((0, 12), (20, 4), (24, 4))]
    k += [c_bytes(t, "checkpoint_diamond_tiles[64] ="), c_bytes(pr, "practice_button_tiles_cgb[192] =") + c_bytes(pr, "practice_diamond_tiles_cgb[64] ="),
          o[:64], o[64:], c_bytes(t, "help_arrow_tiles[64] =")]
    k = [bytes(x) for x in k]
    fr = bytes(c_bytes(next(SRC.rglob("cube_icon_frames.c")).read_text(), "cube_icon_frames["))
    at = [sum(len(x) for x in k[:i]) for i in range(8)]
    return "\n".join(["/* Generated by ws/tools/menusrc.py - do not edit */",
                      "static const uint8_t tiles[] = { " + ", ".join(map(str, b"".join(k))) + " };",
                      "static const uint16_t at[8] = { " + ", ".join(map(str, at)) + " };",
                      "static const uint8_t n[8] = { " + ", ".join(str(len(x) // 16) for x in k) + " };",
                      "void help_load_tiles(uint8_t dst, uint8_t what) { set_sprite_data(dst, n[what], tiles + at[what]); }",
                      "static const uint8_t icon[] = { " + ", ".join(map(str, b"".join(fr[i * 64:i * 64 + 64] for i in (0, 3, 24 + 19, 55, 81)))) + " };",
                      "static const uint16_t of[8] = { 64, 128, 192, 256, 0, 64, 0, 0 };",
                      "void help_load_icon(uint8_t dst, uint8_t page) { set_sprite_data(dst, 4, icon + of[page]); }", ""])


_all = {}


def all_levels(n):
    if not _all:
        for p in [SRC / "assets.c", *sorted((SRC / "levels").glob("*.c"))]:
            t = p.read_text(encoding="utf8", errors="replace")
            for m in re.finditer(r"const Level level_(\w+) = \{", t):
                _all[m[1]] = t[m.start() + 12:m.start() + 400]
    return _all[n]


def consts():
    a = (SRC / "assets.c").read_text(encoding="utf8")
    order = re.findall(r"&level_(\w+)", a.split("game_levels[] = {")[1].split("};")[0])
    levels = [n for n in order if not re.fullmatch(r"test\d*", n)]
    assert order[:len(levels)] == levels

    def table(name):
        v = re.search(name + r"\[\] = \{(.*?)\};", a, re.S)[1]
        return re.findall(r"^\s*(\d+)u,", v, re.M)[:len(levels)]
    names = [re.search(r'level_%s = \{[^"]*"([^"]*)"' % n, all_levels(n))[1] for n in levels]
    font = re.search(r"FontPusab\[\][^{]*\{(.*?)\};", (SRC / "graphics" / "Font.c").read_text(encoding="utf8"), re.S)[1]
    gp = (SRC / "graphics" / "gbc_palettes.c").read_text(encoding="utf8")
    H = ["/* Generated by ws/tools/menusrc.py - do not edit */", '#include "assets.h"', '#include "states.h"',
         "const unsigned char FontPusab[] = {" + font + "};",
         "const uint16_t gbc_sprite_palettes[32] = {" + re.search(r"gbc_sprite_palettes\[[^{]*\{(.*?)\};", gp, re.S)[1] + "};"]
    H += ['static const char ln_%d[] = "%s";\nstatic const Level lv_%d = { ln_%d };' % (i, n, i, i) for i, n in enumerate(names)]
    H += ["const Level * const game_levels[] = { " + ", ".join("&lv_%d" % i for i in range(len(names))) + " };",
          "const uint8_t MAX_LEVELS = %d;" % len(levels),
          "const uint8_t NUM_MAIN_LEVELS = %s;" % re.search(r"NUM_MAIN_LEVELS = (\d+)", a)[1],
          "const uint8_t level_save_slot[] = { " + ", ".join(table("level_save_slot")) + " };",
          "const uint8_t level_difficulty[] = { " + ", ".join(table("level_difficulty")) + " };", ""]
    return "\n".join(H)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    keep = set()

    def write(name, t):
        keep.add(name)
        p = OUT / name
        if not p.exists() or p.read_text(encoding="utf8") != t:
            p.write_text(t, encoding="utf8", newline="\n")
    for f in FILES:
        t = (SRC / f).read_text(encoding="utf8")
        for a, b, *k in SUBS.get(f, []) + SUBS.get("@" + f, []):
            assert k == [0] or t.count(a) == (k or [1])[0], (f, a, t.count(a))
            t = t.replace(a, b)
        t = re.sub(r'INCBIN\((\w+), "([^"]*)"\)', lambda m: "const uint8_t %s[] = { %s };" % (m[1], ", ".join(map(str, (ROOT / m[2]).read_bytes()))), t)
        t = re.sub(r"INCBIN_EXTERN\(\w+\)|#include <gbdk/(incbin|metasprites).h>", "", t)
        for a, b, c in CUTS.get(f, ()):
            assert t.count(a) == 1, (f, a, t.count(a))
            i = t.index(a)
            t = t[:i] + c + t[t.index(b, i + 1):]
        write("m_" + Path(f).name, "/* Generated by ws/tools/menusrc.py from src/%s - do not edit */\n" % f + strings(t))
    write("m_help_tiles.c", help_tiles())
    write("m_consts.c", consts())
    for p in OUT.glob("*"):
        if p.name not in keep:
            p.unlink()


if __name__ == "__main__":
    main()
