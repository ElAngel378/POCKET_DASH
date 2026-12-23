// The memory card: the Game Boy's battery RAM (menus.c save_ram). Written by the game itself (the free BIOS's card call does
// nothing), so only to a blank card or its own: one with other games' saves stays as it is, and the progress is not kept
#include <ngdevkit/neogeo.h>
#define CARD ((volatile u16 *)0x800000) // 16 bits at a time, the low 8 are the card's (8 at a time: nothing happens in MAME)
#define CARD_BYTES 2048u
#define CARD_SIZE 0x480u                // the progress, the settings and the records
static const u8 mark[16] = "POCKET DASH NG 1";
extern u8 save_ram[2048];
static u8 seen_ram[CARD_SIZE] __attribute__((aligned(4)));

static u8 ours(void) {                  // 2: our card, 1: a blank one
    if (!ng_memory_card_inserted()) return 0;
    *REG_CRDNORMAL = 0;                 // (its bytes, not what it says about itself)
    u16 i = 0;
    while (i < 16u && (u8)CARD[i] == mark[i]) i++;
    if (i == 16u) return 2;
    u8 b = (u8)CARD[0];
    if (b && b != 0xFFu) return 0;
    for (i = 1; i < CARD_BYTES; i++) if ((u8)CARD[i] != b) return 0;
    return 1;
}
void card_load(void) {
    u8 ok = ours() == 2u;
    for (u16 i = 0; i < CARD_SIZE; i++) seen_ram[i] = save_ram[i] = ok ? (u8)CARD[i + 16u] : 0;
}
void card_save(void) {                  // only what is new
    u8 state = 0;
    for (u16 i = 0; i < CARD_SIZE; i++) {
        if (seen_ram[i] == save_ram[i]) continue;
        if (!state) {
            state = ours();
            if (!state) return;
            ng_memory_card_unlock();
            if (state == 1u) for (u16 k = 0; k < CARD_SIZE; k++) CARD[k + 16u] = save_ram[k];
        }
        CARD[i + 16u] = seen_ram[i] = save_ram[i];
        *REG_WATCHDOGW = 0;
    }
    if (state == 1u) for (u16 i = 0; i < 16u; i++) CARD[i] = mark[i];
    if (state) ng_memory_card_lock();
}
