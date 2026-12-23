/* What engine.s gives the C code. */
#ifndef ENGINE_H
#define ENGINE_H

typedef unsigned char u8;
typedef unsigned int u16;
typedef signed char s8;

/* pad and held */
#define PAD_UP    0x01
#define PAD_RIGHT 0x02
#define PAD_DOWN  0x04
#define PAD_LEFT  0x08
#define PAD_I     0x10
#define PAD_II    0x20
#define PAD_SEL   0x40
#define PAD_RUN   0x80

extern u16 cam, camy, seed, satp, obj_ptr;
extern u8 drift, mirror, pad, held, lvl, satn, drops, busy, most, starved, obj_idx;
extern s8 shake[2];
#pragma zpsym("cam")
#pragma zpsym("camy")
#pragma zpsym("seed")
#pragma zpsym("satp")
#pragma zpsym("obj_ptr")
#pragma zpsym("drift")
#pragma zpsym("mirror")
#pragma zpsym("pad")
#pragma zpsym("held")
#pragma zpsym("lvl")
#pragma zpsym("satn")
#pragma zpsym("drops")
#pragma zpsym("busy")
#pragma zpsym("most")
#pragma zpsym("starved")
#pragma zpsym("obj_idx")
#pragma zpsym("shake")
extern int sx, sy;              /* put_picture's place on the screen */
extern u8 flip;                 /* 8: mirrored */
#pragma zpsym("sx")
#pragma zpsym("sy")
#pragma zpsym("flip")

/* the level being played */
extern u16 lv_w;
extern u8 lv_h, lv_flags, lv_objs[3], lv_rows;
extern u8 win[32];              /* kinds of the cells around the player: 2 columns of 16 */
extern u16 cx;                  /* ... from this column and row on */
extern u8 cy;
extern u8 activated[128], anim4, anim6, pulse, coins_had, plx, new_song, plain;
extern u16 obj_top;
extern u8 satb[512];
extern u16 colours[256];
void sprite_colours_up(void);
extern u8 v_bank;
extern u16 v_from, v_to, v_len;

extern u8 brick, brick_y;        /* a brick breaks: its cell in the level */
extern u16 brick_x;

extern u16 beat_at;             /* a song's beats: beat_read gets the pair there */
extern u8 beat_in, beat_d, beat_c, lv_song;
void beat_read(void);

extern u8 win_next;             /* 1: cx is one more than the last time and cy the same */
#pragma zpsym("win_next")
void load_window(void);
void draw_objects(void);
void __fastcall__ put_picture(u8 n);
void screen_off(void);
void screen_on(void);
void wait_frame(void);
void wait_still(void);          /* ... with the sprites as they are */
extern u8 smp_on, smp_bank;     /* a sample plays; where it is (page 2) */
extern u16 smp_ptr;
#pragma zpsym("smp_on")
#pragma zpsym("smp_bank")
#pragma zpsym("smp_ptr")
void smp_start(void);
void __fastcall__ play_level(u8 n);
void __fastcall__ song(u8 n);
void song_stop(void);
void __fastcall__ music_pause(u8 on);
void __fastcall__ vram_point(u8 write);
void vram_copy(void);
void vram_fill(void);
void __fastcall__ set_colours(u8 sprites);
/* a screen without a level: where the background is; from line split - 64 on (0: none) at split_x */
extern u16 scx, scy, split, split_x;
#pragma zpsym("scx")
#pragma zpsym("scy")
void bg_at(void);               /* the next bg_put goes to v_to, the ones after it on from there */
void __fastcall__ bg_put(u16 v);

#endif
