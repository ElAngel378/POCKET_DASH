/* What game.c, effects.c and menu.c share. */
#ifndef GAME_H
#define GAME_H
#include "engine.h"

enum { CUBE, SHIP, BALL, UFO };
#define VIEW_H 224u
#define DEATH_FRAMES 38
#define PULL_FRAMES 60

/* game.c */
extern u8 mode, mini, flipped, dead, noclip, coins, step, step_t, practice, percent;
extern u16 px, cam_py, attempts, cam_px_max;
#pragma zpsym("mode")
#pragma zpsym("mini")
#pragma zpsym("flipped")
#pragma zpsym("px")
extern int player_x, player_y;                  /* where the player's picture is on the screen */

/* effects.c */
void fx_start(void);                            /* a new try */
void hud(void);
void beat_start(void);                          /* with the song */
void beat_tick(void);                           /* once a frame: pulse */
void death_draw(u8 frame);
void end_begin(void);
void end_draw(u8 frame);                        /* the level's end: LEVEL COMPLETE! */
u8 pull(u8 frame);                              /* player_x, player_y on the way into the wall; 0: behind it */
void pause_draw(void);
void checkpoint_draw(void);                     /* at sx, sy */
void __fastcall__ fx(u8 pattern);               /* a sprite at sx, sy */
void text_at(const char *s);
extern u8 fx_pal, fx_flip, pause_at;

enum { SFX_NONE, SFX_CRASH, SFX_MOVE, SFX_OK };
enum { SMP_PLAY, SMP_QUIT, SMP_DONE };
void __fastcall__ sample(u8 n);                 /* over the song */
void __fastcall__ sfx(u8 n);
void sfx_tick(void);

/* icon.c */
extern u8 icon_flips;
extern const u16 icon_colours[12];
void icon_up(void);
void icon_paint(void);
void __fastcall__ icon_first(u8 icon);          /* its upright picture to v_to */

/* save.c */
extern u8 best[], best_practice[], best_coins[], settings[8];
void save_load(void);
void save_store(void);
#endif
