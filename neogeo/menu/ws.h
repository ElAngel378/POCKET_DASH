#pragma once
#include <stdint.h>
extern uint8_t save_ram[2048];                          // the Game Boy's battery RAM (menus.c keeps it)
#define MK_FP(seg, off) (save_ram + (off))
#define outportb(a, b)
