// What gcc calls for 32 bit divisions (the menus: records, percentages)
#include <stdint.h>
static uint32_t rest;
uint32_t __udivsi3(uint32_t n, uint32_t d) {
    uint32_t r = 0;
    for (uint8_t i = 32; i; i--) {
        r = r << 1 | (uint16_t)((uint16_t)(n >> 16) >> 15);
        n <<= 1;
        if (r >= d) { r -= d; n |= 1u; }
    }
    rest = r;
    return n;
}
uint32_t __umodsi3(uint32_t n, uint32_t d) { __udivsi3(n, d); return rest; }
