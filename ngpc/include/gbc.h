#ifndef WS_GBC_H
#define WS_GBC_H
// The menus' screen (ws/src/gbc.c), the menus' loop (ws/src/menus.c)
#include <stdint.h>
extern uint8_t gbc_on;
void gbc_vblank(void);
void ws_title(uint8_t on);
void gbc_enter(void);
void gbc_leave(void);
void menus_run(void);
uint8_t joypad(void);
#endif
