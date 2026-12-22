#!/usr/bin/env python3
"""The GBC's menus for the Game Gear build: their files from src/ as they are, each in its ROM bank here
(gg/gen/menu/*.c), and what they need of the rest of the game (menu_consts.h: font, level list).
gg/src/shim.c draws them. A change to a file is a replacement below; it has to be there exactly once."""
import re
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
SRC, OUT = ROOT / "src", ROOT / "gg" / "gen" / "menu"
# file: bank (slot 1). 7 is the shim's (slot 2)
FILES = {
    "state_new_menu_select.c": 2, "graphics/menu_select_bg.c": 2,
    "state_level_select.c": 3, "state_settings.c": 3, "graphics/settings_bg.c": 3,
    "state_icon_select.c": 4, "graphics/icon_select_bg.c": 4, "graphics/icon_catalog.c": 4,
    "graphics/icon_pages.c": 5, "graphics/icon_previews.c": 6,
    "state_music_test.c": 8, "state_intro.c": 8, "graphics/logo.c": 8,
    "state_menu.c": 10, "graphics/menu_bg.c": 10, "help_text.c": 11,
    "stats.c": 9, "stats_page.c": 9, "save_manager.c": 9, "look.c": 9,
}
# (the arrays: gg/src/shim.c. The table's inside is rows 4 to 14, a level every 3)
LIST_STEP = r"""extern uint8_t anim_tab[], level_ram[], row_new[], rw_ok[];
static uint8_t *rm_d, *rm_s;
static uint8_t rm_n;
static void rm_copy(void) __naked {      // rm_n x 8 bytes
    __asm
        ld      hl, (_rm_s)
        ld      de, (_rm_d)
        ld      a, (_rm_n)
    1$: .rept 8
        ldi
        .endm
        dec     a
        jp      nz, 1$
        ld      (_rm_s), hl
        ld      (_rm_d), de
        ret
    __endasm;
}
static void rm_copy_up(void) __naked {   // the same from the end down
    __asm
        ld      hl, (_rm_s)
        ld      de, (_rm_d)
        ld      a, (_rm_n)
    1$: .rept 8
        ldd
        .endm
        dec     a
        jp      nz, 1$
        ret
    __endasm;
}
static void rows_move(uint8_t *p, uint8_t w, uint8_t down) {     // w bytes a row
    uint16_t a = (uint16_t)w * 3u;
    p += a + w;                                                  // row 4
    rm_n = w;                                                    // (8 rows)
    if (down) { rm_d = p; rm_s = p + a; rm_copy(); }
    else { rm_s = p + ((uint16_t)w << 3) - 1; rm_d = rm_s + a; rm_copy_up(); }
}
// a row that is there already: only its colours and the cursor
static void row_select(uint8_t r, uint8_t idx, uint8_t sel) {
    uint8_t y = ROW_Y(r);
    fill_bkg_rect(COL0, y, 1, 1, sel ? CURSOR_TILE : 0);
    fill_bkg_rect(COL0, (uint8_t)(y + 1u), 1, 1, sel ? CURSOR_TILE + 1 : 0);
    if (sel) sel_palette(idx);
    VBK_REG = 1;
    fill_bkg_rect(COL0, y, COLS, 2, sel ? PAL_SEL : IS_DARK(idx) ? PAL_DARK : PAL_ROW);
    VBK_REG = 0;
}
static void list_step(uint8_t top, uint8_t old, uint8_t down) {
    rows_move(anim_tab, 20, down);
    rows_move(anim_tab + 360, 20, down);
    rows_move(level_ram + 960, 20, down);
    rows_move(level_ram, 40, down);
    rows_move(row_new, 1, down);
    rows_move(rw_ok, 1, down);
    for (uint8_t y = down ? 4u : 7u, k = 8; k; k--, y++) if (row_new[y] != 1u) row_new[y] = rw_ok[y] ? 2u : 1u;
    for (uint8_t r = 0; r < LIST_ROWS; r++) {                    // the faces that stay
        uint8_t s = (uint8_t)(((uint8_t)(top + r) & 3u) << 2), py = (uint8_t)(ROW_Y(r) * 8u + 16u), px = (COL0 + 1u) * 8u + 6u;
        if (r == (down ? LIST_ROWS - 1u : 0u)) continue;
        move_sprite(s, px, py); move_sprite((uint8_t)(s + 1u), px + 8u, py);
        move_sprite((uint8_t)(s + 2u), px, (uint8_t)(py + 8u)); move_sprite((uint8_t)(s + 3u), px + 8u, (uint8_t)(py + 8u));
    }
    row_select((uint8_t)(old - top), old, 0);
    draw_row((uint8_t)(selected - top), selected, 1, 1);
    uint8_t g = down ? LIST_ROWS - 2u : 0;
    fill_bkg_rect(COL0, (uint8_t)(ROW_Y(g) + 2u), COLS, 1, IS_DARK((uint8_t)(top + g)) ? GAP_DL : GAP_LD);
    draw_counter();
}

"""
# the battery RAM is at 0x8000 here
SUBS = {
    "save_manager.c": [("((volatile uint8_t *)0xA000)", "((volatile uint8_t *)0x8000)"),
                       # (the Z80 library has no 16 x 16 -> 32 multiplication)
                       ("((uint32_t)cam_x * 100u)", "(((uint32_t)cam_x << 6) + ((uint32_t)cam_x << 5) + ((uint32_t)cam_x << 2))")],
    "stats_page.c": [("#define BG_BANK 28 ", "#define BG_BANK 3 ")],
    "state_music_test.c": [("        measure_levels(level, env, env_cnt, last_nrx2);", "        sh_levels(level);")],
    # a level keeps its face's sprites and colours while the list scrolls: only the new row's are loaded
    "state_level_select.c": [
        ("static void draw_row(uint8_t r, uint8_t idx, uint8_t sel, uint8_t faces) {",
         """static void sel_palette(uint8_t idx) {      // the selected row's: colours 2, 3: the letters' grey corner pixels and white
    static const palette_color_t light[4] = { RGB8(214, 126, 24), RGB8(168, 94, 14), RGB8(173, 173, 173), RGB8(255, 255, 255) },
                                 dark[4] = { RGB8(168, 94, 14), RGB8(105, 52, 4), RGB8(173, 173, 173), RGB8(255, 255, 255) };
    memcpy(pal_buf, IS_DARK(idx) ? dark : light, 8);        // (a banked call: from RAM)
    fade_set_bkg_palette(PAL_SEL, 1, pal_buf);
}
""" + "static uint8_t face_of[4];                 // the level whose face is in sprites k * 4\nstatic void draw_row(uint8_t r, uint8_t idx, uint8_t sel, uint8_t faces) {"),
        ("    uint8_t spr = (uint8_t)(r << 2);\n", "    uint8_t fk = idx & 3u, spr = (uint8_t)(fk << 2);\n"),
        ("            if (_cpu == CGB_TYPE) {\n                palette_color_t *pals = pal_buf;   // fade_set_sprite", "            if (fade_hold || face_of[fk] != idx) {\n                face_of[fk] = idx;\n                palette_color_t *pals = pal_buf;   // fade_set_sprite"),
        ("fade_set_sprite_palette((uint8_t)(r << 1), 2, pals);", "fade_set_sprite_palette((uint8_t)(fk << 1), 2, pals);"),
        ("            } else {\n                if (!sgb_present) set_sprite_data(spr, 4, difficulty_face_dmg_tiles[diff]);\n            }\n", "            }\n"),
        ("(uint8_t)((r << 1) + (k >> 1)) : 0u);", "(uint8_t)((fk << 1) + (k >> 1)) : 0u);"),
        # one step of the list: the rows that stay are moved as they are, tiles and name table words
        ("GameState update_level_select_state(void) BANKED {", LIST_STEP + "GameState update_level_select_state(void) BANKED {"),
        ("                draw_list(top, 1);\n            } else {", "                list_step(top, old, top > old_top);\n            } else {"),
        ("                draw_row((uint8_t)(old - top), old, 0, 0);\n                draw_row((uint8_t)(selected - top), selected, 1, 0);\n",
         "                row_select((uint8_t)(old - top), old, 0);\n                row_select((uint8_t)(selected - top), selected, 1);\n"),
        ("        if (sel) {\n            palette_color_t *pals = pal_buf;", "        if (sel) sel_palette(idx);\n        if (0) {\n            palette_color_t *pals = pal_buf;"),
    ],
    "stats.c": [("(0xA000u + STATS_OFS)", "(0x8000u + STATS_OFS)")],
    "state_intro.c": [("#define PAGE_SCY    144 ", "#define PAGE_SCY    0 "), ("uint8_t mapy = t & 31u;", "uint8_t mapy = (uint8_t)(t - STRIP_ROWS);"),
                      ('"`GAME BOY AND",\n    "`GAME BOY COLOR",', '"`GAME GEAR",\n    "",')],
    "state_menu.c": [
        ('#include "title_buttons.h"\n', '#include "gg_title.h"\n'), ('#include "bg_parallax.h"\n', ""),
        ("static uint8_t tb_cgb_place(uint8_t slot) __nonbanked;\n", ""), ("slot = tb_cgb_place(slot);", ""),
        ("static void ground_rows_hblank(uint8_t phase) __nonbanked;\n", ""),
        ("        ground_rows_hblank(phase);   // the rows worked out offline (this took ~24 lines of a DMG frame)\n        return;\n", ""),
        ("    // A row at a time, the 20 visible columns", "    if (!fade_hold) { sh_ground(phase); return; }\n    // A row at a time, the 20 visible columns"),
        # the box has palettes 0, 6, 7: the ground keeps its 4, the darker ones are the others
        ("#define HB_PAL_EDGE   4u", "#define HB_PAL_EDGE   6u"), ("fade_dim_palettes(0x6Eu);", "fade_dim_palettes(0x3Eu);", 2),
        ("        tb_cgb_load_gfx();\n", ""),
        ("fade_set_bkg_palette(i ?", "sh_bkg_pal(i ?"),
        ("for (uint8_t i = 0; i < TB_CORE_PAL_COUNT; i++)", "for (uint8_t i = 0; i < 2u; i++)"),
        ("        tb_cgb_cores();\n", "        hb_palettes();\n"),
        ("        tb_dmg_init();\n        tb_dmg_sky_init();\n", ""), ("        tb_dmg_show(sky_scx);\n", ""),
        ("    fade_set_dmg_palettes(0xE4, 0xE4, 0xD2);\n\n    static uint16_t", "    sh_zone_start(16, 1);\n\n    static uint16_t"),
        ("    uint16_t frame_counter = 77 << 4;", "    sh_zone_start(CR_ROWS * 8, 0);\n    uint16_t frame_counter = 77 << 4;"),
        ("if (!popup) mc_update();", "if (!popup) mc_update(); else sh_run_y = 0;"),
        # the credits: each line's place worked out once a page (cr_attrs), the next page's letters drawn
        # one a frame while a page stands, no sprites moved for spikes that are not there
        ("    for (uint8_t r = 0; r < CR_ROWS; r++) col[r] = (p < CR_PAGES) ? cr_cell(p, r, x) : 0u;\n", """    if (p == CR_PAGES) for (uint8_t r = 0; r < CR_ROWS; r++) col[r] = 0;
    else for (uint8_t r = 0; r < CR_ROWS; r++) {
        sh_poll();
        uint8_t k = (uint8_t)(x - cr_x0[r]);
        col[r] = (k >= cr_len[r]) ? 0u : cr_str[r] ? cr_char(cr_str[r][k]) : (uint8_t)(cr_x1[r] + x);
    }
"""),
        ("static void cr_attrs(uint8_t p) {\n", """static void cr_lines(uint8_t p) {
    for (uint8_t r = 0; r < CR_ROWS; r++) {
        uint8_t lg = cr_is_logo(p, r);
        const char *s = cr_pages[p][r];
        if (lg) { cr_str[r] = 0; cr_x0[r] = 0; cr_len[r] = 20; cr_x1[r] = (uint8_t)(LOGO_TILE_START + ((lg == 2u) ? 20u : 0u)); continue; }
        if (*s == '~' || *s == '^') s++;
        cr_str[r] = s;
        cr_len[r] = (uint8_t)strlen(s);
        cr_x0[r] = (uint8_t)((20u - cr_len[r]) >> 1);
    }
}
static uint8_t cr_pal(uint8_t p, uint8_t r) {
    char c = cr_pages[p][r][0];
    return cr_is_logo(p, r) ? CR_PAL_LOGO : (c == '~') ? CR_PAL_HEAD : (c == '^') ? CR_PAL_ROLE : CR_PAL_TEXT;
}
static void cr_ahead(uint8_t p, uint8_t k) {        // cell k of page p: its tile ready
    uint8_t r = 0;
    while (k >= 20u) { k -= 20u; r++; }
    if (p < CR_PAGES && r < CR_ROWS) sh_tile(cr_cell(p, r, k), cr_pal(p, r));
}
static void cr_attrs(uint8_t p) {
    cr_lines(p);
"""),
        ("static void cr_column(uint8_t p, uint8_t x) {", "static const char *cr_str[CR_ROWS];\nstatic uint8_t cr_x0[CR_ROWS], cr_len[CR_ROWS], cr_x1[CR_ROWS];\nstatic void cr_column(uint8_t p, uint8_t x) {"),
        ("            if (++hold >= CR_HOLD)", "            cr_ahead((uint8_t)(page + 1u), hold);\n            if (++hold >= CR_HOLD)"),
        ("    bg_parallax_isr_start();\n    fade_from_black(2);\n\n#ifdef FUR_SCHEMINGWEASEL", "    bg_parallax_isr_start();\n    sh_commit();\n    for (uint8_t i = 0; i < 160u; i++) cr_ahead(0, i);\n    sh_fade_in(2);\n\n#ifdef FUR_SCHEMINGWEASEL"),
        ("        uint8_t up = (mc_s.sp_up >> i) & 1u;\n", "        if (!sx) { hide_sprite(o++); hide_sprite(o++); hide_sprite(o++); hide_sprite(o++); continue; }\n        uint8_t up = (mc_s.sp_up >> i) & 1u;\n"),
        ("#define CR_SPIKE_TILE 120u", "#define CR_SPIKE_TILE 40u"),
        ("    OAM_item_t *o = &shadow_OAM[cgb ? CR_SPIKE_OAM : CR_SPIKE_OAM + 4u];\n", "    uint8_t o = CR_SPIKE_OAM;\n"),
        ("o->y = on ? y : 0; o->x = ox; o->tile = (uint8_t)(t + up); o->prop = CR_SPIKE_PAL | fl; o++;", "sh_oam(o++, on ? y : 0, ox, (uint8_t)(t + up), CR_SPIKE_PAL | fl);"),
        ("o->y = on ? (uint8_t)(y + 8u) : 0; o->x = ox; o->tile = (uint8_t)(t + 1u - up); o->prop = CR_SPIKE_PAL | fl; o++;", "sh_oam(o++, on ? (uint8_t)(y + 8u) : 0, ox, (uint8_t)(t + 1u - up), CR_SPIKE_PAL | fl);"),
        ("o->y = on ? y : 0; o->x = ox; o->tile = t; o->prop = pal | fl; o++;", ""),
        ('"DEMAKE FOR THE", "GAME BOY", ""', '"DEMAKE FOR THE", "GAME GEAR", ""'),
        # (a sprite here is 8 x 8)
        ("    OAM_item_t *o = &shadow_OAM[hp_n++];\n    o->y = (uint8_t)(y + 16u); o->x = (uint8_t)(x + 8u); o->tile = tile; o->prop = prop;\n",
         "    uint8_t f = (prop & S_FLIPY) ? 1u : 0u;\n    sh_oam(hp_n++, (uint8_t)(y + 16u), (uint8_t)(x + 8u), (uint8_t)(tile + f), prop);\n"
         "    sh_oam(hp_n++, (uint8_t)(y + 24u), (uint8_t)(x + 8u), (uint8_t)(tile + 1u - f), prop);\n"),
        ("for (uint8_t i = hp_n; i < 40u; i++) shadow_OAM[i].y = 0;", "for (uint8_t i = hp_n; i < 40u; i++) hide_sprite(i);"),
        ("    menu_load_playbutton_gfx();\n", ""),
        ("    mc_bank = BANK(cube_icon_frames);\n", "", 2),
        ("fade_set_black();\n    fade_hold = 1;\n    fade_set_dmg_palettes(0xE4, 0xE4, 0x6C);", "fade_set_black();\n    fade_hold = 1;\n    bg_parallax_isr_stop();"),
        # the running icon: gg/tools/looks.py's pictures and the levels' ones
        ("            mc_src = MINI_CUBE_FRAME(mc_rnd() & 31u, 0);\n            mc_bank = BANK(mini_cube_frames);\n", "            mc_bank = (uint8_t)(gg_icon_bank + (mc_rnd() & 31u));\n"),
        ("        mc_s.no_flip = CUBE_NO_FLIP(icon);\n", "        mc_bank = (uint8_t)(gg_icon_bank + icon);\n"),
    ],
    # there is no parallax yet, nor a chip that needs the fix, nor a DMG look
    "state_settings.c": [
        ('    { "MUSIC FIX",    SETTING_TYPE_TOGGLE, &setting_music_fix,        0, 1, toggle_labels, on_music_fix, 0 },\n', ""),
        ('&ui_show_bg,               0, 2,', '&ui_show_bg,               0, 1,'), ('&ui_bg_mode,               0, 3,', '&ui_bg_mode,               0, 1,')],
    # (the levels take the colours themselves: gg/src/start.c)
    # (called in a level: the shim's functions are not there)
    "look.c": [("uint16_t r = ((uint16_t)DIV_REG << 8) ^ sys_time;", "extern volatile uint8_t vbl_n;\n    static uint16_t seed;\n    seed = seed * 5u + 1u + (((uint16_t)rnd_v << 8) ^ vbl_n);\n    uint16_t r = seed;"),
               ("#define DMG_SHADES 3u", "__sfr __at 0x7E rnd_v;       // the line counter\n#define DMG_SHADES 3u"), ("                 : pick(&r, DMG_SHADES, sgb_present ? 2u : look_1, LOOK_RANDOM);\n    look_palette();\n", "                 : pick(&r, DMG_SHADES, sgb_present ? 2u : look_1, LOOK_RANDOM);\n")],
}

# from one text up to (not with) another: replaced
CUTS = {
    "state_menu.c": [
        ("static void menu_load_bg_gfx(void) __nonbanked {", "// The ground is a flat strip", """static void menu_load_bg_gfx(void) {
    for (uint8_t i = 0; i < GROUND_TILE_COUNT * 16; i++) ground_src[i] = menu_ground_tiles[i];
    sh_bkg_data(8, LOGO_TILE_START, LOGO_TILE_COUNT, logo_tiles);
}

"""),
        ("// The interrupt comes a few lines early", "// Sky rows 2..14:", ""),
        ("static void draw_sky(void) {", "// CGB: the sky's parallax GDMA", """static void draw_sky(void) {
    if (setting_show_bg_enabled) {
        static const uint8_t row_to_ty0[3] = { 0, 16, 32 };
        uint8_t tiles[20];
        sh_bkg_data((uint8_t)(gg_title_bank + 6u), DMG_SKY_TILE, 48, (const uint8_t *)(0x4000u + TITLE_SKY_AT));
        for (uint8_t ty = 2; ty < GROUND_ROW; ty++) {
            uint8_t ty0 = (uint8_t)(DMG_SKY_TILE + row_to_ty0[(ty >> 1) % 3] + ((ty & 1) << 3));
            for (uint8_t x = 0; x < 20; x++) tiles[x] = (uint8_t)(ty0 + (x & 7));
            set_bkg_tiles(0, ty, 20, 1, tiles);
        }
    }
    VBK_REG = 1;
    fill_bkg_rect(0, 2, 20, GROUND_ROW - 2, 3);
    VBK_REG = 0;
}

"""),
        ("static void sky_upload(uint8_t phase) {", "// big buttons (generated data)", "#define sky_upload(p) request_bg_parallax(p)\n\n"),
        ("// big buttons (generated data)", "// Music / settings button art", "#define sky_ty0_init()\n#define menu_stop_irqs(x)\n\n"),
        ("    if (mc_mini) {\n        if (mc_mode == MODE_CUBE) {\n            mc_bank", "    if (_cpu == CGB_TYPE) {             // (DMG: OBP0",
         """    if (mc_mode == MODE_CUBE) {
        uint8_t icon = mc_rnd() & 63u;
        if (icon >= NUM_CUBE_ICONS) icon -= NUM_CUBE_ICONS;
        mc_bank = (uint8_t)(gg_icon_bank + icon);
    }
"""),
        ("// An image into RAM (it is in another ROM bank", "static void mc_update(void) {", ""),
        ("    if (mc_q_valid) {", "    if (mc_wait) {", "    sh_run_y = 0;\n"),
        ("    mc_q_id = id;\n", "// ---------------------------------------------------------------------------------------------\n// The help box:", """    uint8_t bank = mc_bank, n = 128;
    uint16_t at;
    if (mc_mini) {
        n = 64;
        if (mc_mode == MODE_CUBE) at = 12288u + ((uint16_t)(flip ? id + 12u : id) << 6);
        else {
            if (!flip) id += 200u;
            else id = (id >= MINI_UFO_FIRST) ? (uint8_t)(id + 240u - MINI_UFO_FIRST) : (uint8_t)(id + 243u - MINI_BALL_FIRST);
            bank = (uint8_t)(gg_player_bank + 1u);
            at = (uint16_t)(id & 127u) << 7;
        }
    } else {
        if (mc_mode != MODE_CUBE) {
            id = (mc_mode == MODE_SHIP) ? (uint8_t)(id + 64u) : (mc_mode == MODE_UFO) ? (uint8_t)(id + 192u) : (uint8_t)(half_steps + 128u);
            bank = (uint8_t)(gg_player_bank + (id >> 7));
            id &= 127u;
        } else if (flip) id += 24u;
        at = (uint16_t)id << 7;
    }
    sh_runner(bank, at + 0x4000u, n, mc_q_x, mc_q_y, !mc_credits);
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
        ("            dmg_prep = sgb_title_sky", "            if (!dmg_prep) sky_scx++;", ""),
        ("            if (!dmg_prep) sky_scx++;", "        }", ""),
        ("        sgb_title_load(", "    } else {", ""),
    ],
}


def help_tiles():
    """How to Play's sprite tiles (src/graphics/pause_button_tiles.c help_load_tiles, its kinds 0..7)"""
    import sys
    sys.path.insert(0, str(ROOT / "gg/tools"))
    from gg_convert import c_bytes
    t = (SRC / "graphics/pause_button_tiles.c").read_text(encoding="utf8")
    pr = (SRC / "graphics/practice_button_cgb.inc").read_text(encoding="utf8")
    sp = (ROOT / "levels/chr_data/game_art/sprite_tiles.bin").read_bytes()
    obj = int(re.search(r"HELP_OBJ_BIN (\d+)", t)[1])
    o = c_bytes(t, "help_outline_tiles[2][64] =")
    k = [sp[(obj + a) * 16:(obj + a + n) * 16] for a, n in ((0, 12), (20, 4), (24, 4))]
    k += [c_bytes(t, "checkpoint_diamond_tiles[64] ="), c_bytes(pr, "practice_button_tiles_cgb[192] =") + c_bytes(pr, "practice_diamond_tiles_cgb[64] ="),
          o[:64], o[64:], c_bytes(t, "help_arrow_tiles[64] =")]
    fr = c_bytes(next(SRC.rglob("cube_icon_frames.c")).read_text(), "cube_icon_frames[")
    at = [sum(len(x) for x in k[:i]) for i in range(8)]
    return "\n".join(["#pragma bank 11", "/* Generated by gg/tools/menusrc.py - do not edit */", "#include <gb/gb.h>",
                      "static const uint8_t tiles[] = { " + ", ".join(map(str, b"".join(k))) + " };",
                      "static const uint16_t at[8] = { " + ", ".join(map(str, at)) + " };",
                      "static const uint8_t n[8] = { " + ", ".join(str(len(x) // 16) for x in k) + " };",
                      "void help_load_tiles(uint8_t dst, uint8_t what) BANKED { set_sprite_data(dst, n[what], tiles + at[what]); }",
                      "static const uint8_t icon[] = { " + ", ".join(map(str, b"".join(fr[i * 64:i * 64 + 64] for i in (0, 3, 24 + 19, 55, 81)))) + " };",
                      "static const uint16_t of[8] = { 64, 128, 192, 256, 0, 64, 0, 0 };",
                      "void help_load_icon(uint8_t dst, uint8_t page) BANKED { set_sprite_data(dst, 4, icon + of[page]); }", ""])


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    keep = set()

    def write(name, t):
        keep.add(name)
        p = OUT / name
        if not p.exists() or p.read_text(encoding="utf8") != t:
            p.write_text(t, encoding="utf8", newline="\n")
    for f, bank in FILES.items():
        t = (SRC / f).read_text(encoding="utf8")
        t, n = re.subn(r"^#pragma bank \d+", "#pragma bank %d" % bank, t, flags=re.M)
        assert n == 1, f
        for a, b, *k in SUBS.get(f, ()):
            assert t.count(a) == (k or [1])[0], (f, a, t.count(a))
            t = t.replace(a, b)
        for a, b, c in CUTS.get(f, ()):
            assert t.count(a) == 1, (f, a, t.count(a))
            i = t.index(a)
            t = t[:i] + c + t[t.index(b, i + 1):]
        write(Path(f).name, "/* Generated by gg/tools/menusrc.py from src/%s - do not edit */\n" % f + t)
    write("help_tiles.c", help_tiles())
    a = (SRC / "assets.c").read_text(encoding="utf8")
    order = re.findall(r"&level_(\w+)", a.split("game_levels[] = {")[1].split("};")[0])
    levels = [n for n in order if not re.fullmatch(r"test\d*", n)]
    assert order[:len(levels)] == levels

    def table(name):
        v = re.search(name + r"\[\] = \{(.*?)\};", a, re.S)[1]
        return re.findall(r"^\s*(\d+)u,", v, re.M)[:len(levels)]
    names = [re.search(r'level_%s = \{[^"]*"([^"]*)"' % n, all_levels(n))[1] for n in levels]
    font = (SRC / "graphics" / "Font.c").read_text(encoding="utf8")
    font = re.search(r"FontPusab\[\][^{]*\{(.*?)\};", font, re.S)[1]
    H = ["/* Generated by gg/tools/menusrc.py - do not edit */", '#include "assets.h"', '#include "states.h"',
         "const unsigned char FontPusab[] = {" + font + "};"]
    gp = (SRC / "graphics" / "gbc_palettes.c").read_text(encoding="utf8")
    H += ["const uint16_t gbc_sprite_palettes[32] = {" + re.search(r"gbc_sprite_palettes\[[^{]*\{(.*?)\};", gp, re.S)[1] + "};"]
    H += ['static const Level lv_%d = { "%s" };' % (i, n) for i, n in enumerate(names)]
    H += ["const Level * const game_levels[] = { " + ", ".join("&lv_%d" % i for i in range(len(names))) + " };",
          "const uint8_t MAX_LEVELS = %d;" % len(levels),
          "const uint8_t NUM_MAIN_LEVELS = %s;" % re.search(r"NUM_MAIN_LEVELS = (\d+)", a)[1],
          "const uint8_t level_save_slot[] = { " + ", ".join(table("level_save_slot")) + " };",
          "const uint8_t level_difficulty[] = { " + ", ".join(table("level_difficulty")) + " };", ""]
    write("menu_consts.h", "\n".join(H))
    for p in OUT.glob("*"):
        if p.name not in keep:
            p.unlink()


_all = {}


def all_levels(n):
    if not _all:
        for p in [SRC / "assets.c", *sorted((SRC / "levels").glob("*.c"))]:
            t = p.read_text(encoding="utf8", errors="replace")
            for m in re.finditer(r"const Level level_(\w+) = \{", t):
                _all[m[1]] = t[m.start() + 12:m.start() + 400]
    return _all[n]


main()
