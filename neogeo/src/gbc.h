#ifndef GBC_H
#define GBC_H
// The menus' screen (gbc.c) and their loop (menus.c)
#include <stdint.h>
extern uint8_t gbc_on;
void gbc_vblank(void);
void ws_title(uint8_t on);
void gbc_enter(void);
void gbc_leave(void);
void menus_run(void);
#endif
