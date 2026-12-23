/* Records, in the backup memory of a CD unit, Duo, Tennokoe Bank ... (2 KB, shared by all games). Without one they last
 * until the console is switched off.
 *
 * Its format (from memory, not checked against a document): "HUBM", the address of its end, the address of the first
 * free byte (it is seen at $8000), 8 zeros; then the entries: size, checksum (minus the sum of the bytes after it),
 * a name of 12 bytes, the data; after the last one a size of 0. Ours goes behind the others, which stay as they are.
 */
#include "game.h"
#include "vram.h"

#pragma code-name("TABLES")
#pragma rodata-name("TABLES")

#define BRAM ((u8 *)0x4000)
#define W(p) (*(u16 *)(p))
#define SLOTS 64
#define DATA (8 + 3 * SLOTS)            /* settings; percent, practice, coins of each save slot */
#define ENTRY (16 + DATA)

u8 best[LEVELS], best_practice[LEVELS], best_coins[LEVELS];
/* icon, its 2 colours; 1 = no: automatic checkpoints, music, sounds, percent, death effect */
u8 settings[8];
extern const u8 save_slot[LEVELS];
static const u8 name[12] = { 0, 0, 'P', 'O', 'C', 'K', 'E', 'T', 'D', 'A', 'S', 'H' };
static const u8 head[16] = { 'H', 'U', 'B', 'M', 0x00, 0x88, 0x10, 0x80 };
static u8 i;
static u8 *e, *d;

void bram_on(void);                     /* engine.s: at page 2, and away again */
void bram_off(void);

/* e = our entry; 0: none */
static u8 find(void)
{
    static u16 n;
    for (i = 0; i < 4; ++i) if (BRAM[i] != head[i]) return 0;
    for (e = BRAM + 16; e < BRAM + 0x7F0; e += n) {
        n = W(e);
        if (n < 16 || n > 0x7F0) return 0;
        for (i = 0; i < 12 && e[4 + i] == name[i]; ++i) ;
        if (i == 12) return n == ENTRY;
    }
    return 0;
}

void save_load(void)
{
    bram_on();
    if (find()) {
        d = e + 16;
        for (i = 0; i < 8; ++i) settings[i] = d[i];
        for (i = 0; i < LEVELS; ++i) {
            d = e + 24 + save_slot[i] * 3;
            best[i] = d[0];
            best_practice[i] = d[1];
            best_coins[i] = d[2];
        }
    }
    bram_off();
}

void save_store(void)
{
    static u16 n, sum;
    bram_on();
    if (!find()) {
        BRAM[0x7FF] ^= 0xFF;            /* is there any? */
        i = BRAM[0x7FF];
        BRAM[0x7FF] ^= 0xFF;
        if (BRAM[0x7FF] == i) goto out;
        for (i = 0; i < 4 && BRAM[i] == head[i]; ++i) ;
        if (i < 4) {
            for (i = 0; i < 16; ++i) BRAM[i] = head[i];
            W(BRAM + 16) = 0;
        }
        n = W(BRAM + 6);
        if (n < 0x8010 || n > 0x8800 - ENTRY - 2) goto out;     /* full */
        e = BRAM + (n - 0x8000);
        if (W(e)) goto out;
        for (n = 4; n < ENTRY; ++n) e[n] = 0;
        for (i = 0; i < 12; ++i) e[4 + i] = name[i];
        W(e) = ENTRY;
        W(e + ENTRY) = 0;
        W(BRAM + 6) = W(BRAM + 6) + ENTRY;
    }
    d = e + 16;
    for (i = 0; i < 8; ++i) d[i] = settings[i];
    for (i = 0; i < LEVELS; ++i) {
        d = e + 24 + save_slot[i] * 3;
        d[0] = best[i];
        d[1] = best_practice[i];
        d[2] = best_coins[i];
    }
    sum = 0;
    for (n = 4; n < ENTRY; ++n) sum -= e[n];
    W(e + 2) = sum;
out:
    bram_off();
}
