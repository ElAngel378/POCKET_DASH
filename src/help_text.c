#pragma bank 255
// How to play's text (the title's help box, state_menu.c), out of state_settings.c's full bank

#include <gb/gb.h>
#include <string.h>
#include "settings.h"

#define FONT_PUSAB_START 0xD0

// How to play (state_menu.c): row r (0..7) of page p of its text band into tiles (20) and, for
// CGB, attrs (20 palettes). Row 0: HOW TO PLAY, rows 1..6 the page's text, row 7 the page number.
// Centred; in the text *green*, #yellow#, $blue$ (GD's highlighted words), a / b the jump and
// the checkpoint button (FLIP A/B swaps them).
#define HP_PAGES 8
#define HP_PAL_TEXT  5
#define HP_PAL_GREEN 6
#define HP_PAL_GOLD  7
#define HP_PAL_BLUE  2
#define HP_PAL_HINT  1
#define HP_LT    (101u + 11u)   // state_menu.c HB_LT, HB_ARROW (help_box_load)
#define HP_GT    (101u + 12u)
static const char * const hp_text[HP_PAGES][6] = {
    { "", "*PRESS a* OR *UP*", "TO JUMP", "", "*HOLD* TO KEEP", "JUMPING" },
    { "", "*HOLD* TO FLY UP", "", "*RELEASE* TO", "FLY DOWN", "" },
    { "", "*PRESS* TO SWITCH", "GRAVITY", "", "", "" },
    { "", "*PRESS* TO JUMP", "IN THE AIR", "", "", "" },
    { "#JUMP ORBS# WORK", "WHEN YOU TOUCH THEM", "", "*PRESS* WHILE", "TOUCHING AN ORB", "TO USE IT" },
    { "", "#JUMP PADS# LAUNCH", "YOU AS SOON AS", "YOU TOUCH THEM", "", "" },
    { "*START* PAUSES", "", "PICK $PRACTICE MODE$", "IN THE PAUSE MENU", "TO PLAY WITH", "*CHECKPOINTS*" },
    { "*b* PLACES A", "CHECKPOINT", "*DOWN* REMOVES", "THE LAST ONE", "AUTO CHECKPOINTS", "ARE IN SETTINGS" },
};

static uint8_t hp_char(char c) {
    if (c == 'a') c = setting_flip_ab ? 'B' : 'A';
    else if (c == 'b') c = setting_flip_ab ? 'A' : 'B';
    if (c >= '0' && c <= '9') return (uint8_t)(FONT_PUSAB_START + 3 + (c - '0'));
    if (c >= 'A' && c <= 'Z') return (uint8_t)(FONT_PUSAB_START + 13 + (c - 'A'));
    if (c == '/') return (uint8_t)(FONT_PUSAB_START + 2);
    if (c == '<') return HP_LT;
    if (c == '>') return HP_GT;
    return 0;   // the band's blank tile
}

void help_text_row(uint8_t p, uint8_t r, uint8_t *tiles, uint8_t *attrs) BANKED {
    char hint[8] = { '<', ' ', (char)('1' + p), '/', (char)('0' + HP_PAGES), ' ', '>', 0 };
    const char *str;
    uint8_t pal = HP_PAL_TEXT;
    if (r == 0u) str = "HOW TO PLAY";
    else if (r < 7u) str = hp_text[p][r - 1u];
    else { if (p == 0u) hint[0] = ' '; str = hint; pal = HP_PAL_HINT; }
    uint8_t len = 0;
    for (const char *c = str; *c; c++) if (*c != '*' && *c != '#' && *c != '$') len++;
    memset(tiles, 0, 20);
    memset(attrs, pal, 20);
    uint8_t x = (uint8_t)((20u - len) >> 1);
    uint8_t cur = pal;
    for (; *str; str++) {
        char c = *str;
        if (c == '*' || c == '#' || c == '$') {
            uint8_t m = (c == '*') ? HP_PAL_GREEN : (c == '#') ? HP_PAL_GOLD : HP_PAL_BLUE;
            cur = (cur == m) ? pal : m;
            continue;
        }
        tiles[x] = hp_char(c);
        attrs[x] = cur;
        x++;
    }
}
