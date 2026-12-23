#ifndef WS_COMPAT_PLATFORM_H
#define WS_COMPAT_PLATFORM_H
// What the GBC game's own files need of GBDK (ws/README.md)
#include <stdint.h>
#include <string.h>
#define BANKED
#define NONBANKED
#define BANKREF(x)
#define BANKREF_EXTERN(x)
#define CGB_TYPE 0x11
#define _cpu CGB_TYPE        // (what it shows is the Game Boy Color's)
#define J_RIGHT  0x01u
#define J_LEFT   0x02u
#define J_UP     0x04u
#define J_DOWN   0x08u
#define J_A      0x10u
#define J_B      0x20u
#define J_SELECT 0x40u
#define J_START  0x80u
#endif
