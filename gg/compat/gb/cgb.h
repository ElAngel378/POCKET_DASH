#ifndef GG_COMPAT_CGB_H
#define GG_COMPAT_CGB_H
#include <stdint.h>
typedef uint16_t palette_color_t;
#define RGB(r, g, b) ((uint16_t)(((r) & 0x1f) | (((uint16_t)((g) & 0x1f)) << 5) | (((uint16_t)((b) & 0x1f)) << 10)))
#define RGB8(r, g, b) ((uint16_t)(((r) >> 3) & 0x1f) | ((uint16_t)(((g) >> 3) & 0x1f) << 5) | ((uint16_t)(((b) >> 3) & 0x1f) << 10))
#endif
