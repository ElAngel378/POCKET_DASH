#ifndef NGPC_MENU_H
#define NGPC_MENU_H
// What the GBC's menu files use of GBDK, for the Neo Geo Pocket Color (ngpc/src/gbc.c): the WonderSwan's list, whose screen was wider
#include "../../ws/menu/menu.h"
#undef ENABLE_RAM
#undef SAVE_RAM
#define ENABLE_RAM
extern uint8_t save_buf[];              // the Game Boy's battery RAM (save.c)
#define SAVE_AT(a)   MK_FP(0, (uint16_t)save_buf + 8u + (a))
#define SAVE_RAM(a)  ((uint8_t __far *)SAVE_AT(a))
#define ws_wide(page)
#define ws_row(y)
void music_play_fur(uint8_t id);
#endif
