#pragma once
// What the menus' files want of the converted levels (ws/tools/menusrc.py)
#include <stdint.h>
typedef struct { uint16_t at; uint8_t bank, pad; } WsIcon;      // (gbc.c ws_runner: bank is the icon + 1, 0 the player's pictures)
#define ws_icons ((const WsIcon *)0)
#define ws_player_bank 0
#define _WS_FAR
extern uint8_t mus_on;
extern volatile uint8_t sfx_on;
