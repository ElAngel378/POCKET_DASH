#pragma bank 10

#include "bg_stream.h"
#include <gb/gb.h>
#include "music.h"
#include <gbdk/font.h>
#include <gbdk/console.h>
#include <stdio.h>
#include <string.h>

#include "end_wall.h"
#include "gameplay.h"
#include "player.h"
#include "assets.h"
#include "famidash_sprites.h"
#include "famidash_bg.h"
#include "gbc_palettes.h"
#include "bg_tiles.h"
BANKREF_EXTERN(chr_gb)   // base level tile sheet (src/graphics/tileset.c)

#define DEBUG_MODE
#include "famidash_metatiles.h"
#include "sample_player.h"
#include "sfx_data.h"
#include "level_complete_sfx.h"
#include "fade.h"
#include "sgb.h"
#include "sgb_border.h"
#include "dmg_look.h"
#include "death_effect.h"
#include "save_manager.h"
#include "icon_catalog.h"
#include "sp_draw.h"

#include "look.h"
#include "pause_buttons.h"
#include "debug_mode.h"
#include "percent_hud.h"
#include "trail.h"
#include "stats.h"
#include "bg_parallax.h"
#include "cube_icon_frames.h"
#include "mini_cube_frames.h"
#include "collision.h"
#include "settings.h"
#include "level_complete.h"


#define BKG_MT_W 16

#define BKG_MT_H 16
#define VIEW_MT_W 10
#define VIEW_MT_H 9

// Level end animation timings
#define LEVEL_END_SHAKE_FRAMES 108  // Screen shake duration (1.8s at 60fps)

// End-animation state — non-static so sp_draw.c can reference them via gameplay.h externs
uint8_t  end_anim_state;
uint8_t  end_anim_frame;
uint8_t  end_shake_timer;
uint8_t  end_trigger_requested;

static uint16_t locked_scroll_px;
static uint16_t locked_cam_py;
static uint8_t end_cov;        // END_PULL_*: how much of the player the wall covers in this frame
static uint8_t end_next_cut;   // the next frame, if it needs the player's image cut at the wall, else 0
static uint8_t last_bg_phase = 0xFF;
static uint8_t bg_drift_px = 0;

// Scroll speed in 8.8 fixed point (pixels per frame)
// Example: 3.0 = 768, 3.5 = 896, 4.0 = 1024
// 714 = 708 x 714/708 = famidash 60fps speed corrected for the Game Boy's
// ~59.7fps refresh. Must match the physics rescale factor in include/player.h
// so vertical trajectories stay aligned with scroll (see "Better ship").
#define SCROLL_SPEED_FP 714

// Camera y. Cube: dead zone, the camera snaps to keep the player within screen rows
// CAM_Y_TOP_ZONE .. CAM_Y_BOTTOM_ZONE. Ship: the corridor is CAM_SHIP_H (10 blocks) around the
// ship portal, on the block grid, and on the ground when it would reach below it. The screen
// (9 blocks) slides through it with the ship, CAM_SHIP_MARGIN past both ends: with the ship at the
// top the screen starts that far above the corridor (a bit of the ceiling shows), at the bottom it
// ends that far below it.
// SHIP CAM: OLD in the settings gives the ship the cube camera instead.
// Ball: centred on the ball portal. Both ease there (1/4 of the distance per frame,
// 1..CAM_Y_MAX_STEP px) and never leave the player off screen.
#define CAM_Y_TOP_ZONE 20      // cube: dead zone (screen rows the player may move in)
#define CAM_Y_BOTTOM_ZONE 100
// CUBE CAM B / C: the player's top row 44 .. 84 (its centre 20 px above .. below the screen's)
#define CAM_Y_NEW_TOP_ZONE 44
#define CAM_Y_NEW_BOTTOM_ZONE 84
// CUBE CAM B / C: camera px per frame by (px past the zone) / 4, 32 px and more -> the last one.
// Never more than the distance (no overshoot), never more than CAM_Y_MAX_STEP (VRAM streaming).
// B: about linear (a quarter of the distance). C: curved: slower close to the zone, faster far.
static const uint8_t cam_y_ease_step[2][9] = {
    { 1, 1, 2, 2, 3, 4, 5, 6, 8 },
    { 1, 1, 1, 2, 3, 5, 7, 8, 8 },
};
#define CAM_SHIP_H 160u
#define CAM_SHIP_MARGIN 8u     // ship: px of the level shown above / below the corridor
#define CAM_Y_MAX_STEP 8      // the VRAM band streams one map row (16px) per 2 frames
#define CAM_VIEW_H 144u
uint16_t cam_portal_y;

// Tall levels: maps are MAP_ROWS rows tall and bottom-aligned (a level made for 16 rows sits in
// rows MAP_ROWS-16 .. MAP_ROWS-1). World y is a 16-bit pixel position.
#define MAP_Y0 ((uint16_t)(MAP_ROWS - 16u) << 4)
// The player's physics stay 8.8 inside a 16-row collision window starting at player.y_base
// (world px, a multiple of 128). The window moves by 128px when the player gets within 48px of
// its top or bottom, so collision probes never leave it (physics code unchanged, same speed).
#define Y_BASE_MAX MAP_Y0
// The level's first row (rows above it are padding): the camera, the collision window and the
// VRAM band stay below it, and the player dies above it like at the top of a 16-row map before.
static uint16_t level_top_px;
#define PLAYER_WORLD_Y() ((uint16_t)(player.y_base + player.world_y.b.h))
// Drawn y offset: on a ceiling (flipped gravity) the player rests with its box in the ceiling's
// last rows, like Famidash's (player.c ceiling collision: cube / ball 2 px, ship / UFO 3, mini
// 1 less); drawn flush with it. It slides in a pixel a frame (player_draw_dy, player.c), so a
// gravity flip doesn't make the player snap.
// VRAM band (see mt_renderer.c): 16 rows around the (up to) 10 visible ones. It only moves when
// the screen comes within 2 rows of its edge, and then so that 3 rows are left on that side.
#define BAND_MAX ((_cpu == CGB_TYPE) ? (uint8_t)(GROUND_ROW - 15u) : (uint8_t)(MAP_ROWS - 16u))
static uint8_t band_for_cam(uint16_t cam_y, uint8_t band) {
    uint8_t vis_top = (uint8_t)(cam_y >> 4);
    uint8_t vis_bot = (uint8_t)((cam_y + 143u) >> 4);
    uint8_t band_min = (uint8_t)(level_top_px >> 4);
    if (band_min > BAND_MAX) band_min = BAND_MAX;
    if (vis_top < (uint8_t)(band + 2u)) {
        band = (vis_top > 3u) ? (uint8_t)(vis_top - 3u) : 0;
    } else if ((uint8_t)(vis_bot + 2u) > (uint8_t)(band + 15u)) {
        band = (uint8_t)(vis_bot - 12u);
    }
    if (band < band_min) band = band_min;
    if (band > BAND_MAX) band = BAND_MAX;
    return band;
}

// Index (0-3) of the default theme in bg_pals:
// bottom row (light), column 0 (gray). This is used at level start and after death.
extern uint8_t music_ready;

SpCache active_sp;
uint8_t collision_columns[32];

// Profiling build only (make PROFILE=1, see tools/profile.py): every section of the main loop
// writes its id here, and tools/mesen_profile.lua charges the CPU cycles to the sections.
#ifdef DEBUG_PROFILE
volatile uint8_t gpmark;
volatile uint16_t gpcamx;   // camera x, to say where in the level a frame was slow
volatile uint16_t gpcamy;   // camera y, player world y, mode | mini << 4 | gravity << 5 | dead << 7
volatile uint16_t gpplayy;  // (tools: camera / hitbox checks)
volatile uint8_t gpstate;
volatile uint8_t gpdeaths;  // deaths (in god mode: the ones that did not happen)
#ifdef PROF_NO_MARKS
#define PROF_MARK(n)   // PROF_EXTRA=-DPROF_NO_MARKS: the level jump only (tools/visual_regression.py)
#else
#define PROF_MARK(n) (gpmark = (n))
#endif
#else
#define PROF_MARK(n)
#endif

static const Level* l;
static const uint8_t* level_tiles;
const uint8_t* level_map;
static uint16_t level_tile_count;
uint16_t level_map_w;
static uint16_t level_map_h;
static uint8_t level_tiles_bank;
uint8_t level_map_bank;

uint16_t cam_px;
uint16_t cam_py;
static uint16_t cam_py_max;
uint16_t loaded_r;

// A newly streamed map column is built and uploaded in COL_JOB_STEPS slices, one
// per frame (4 metatile rows built before VBlank, the matching 8 tile rows
// uploaded after it), so no single frame has to pay for a whole column. The
// column is written >= 6 frames before it can scroll into view.
#define COL_JOB_STEPS 4
// the first slice waits from line 84 on, if it can; CGB: the others from 108 on, all of them sooner while
// a row is written (the view climbs or falls: rows can't wait, a column has ~11 frames)
#define COL_JOB_LY() ((bg_gdma_isr_on && row0_job_pos < 16) ? 60u : col_job_step ? 108u : 84u)
// Row job: the map row that just entered the VRAM band is written over 2 frames,
// ROW_JOB_PER_FRAME ring positions per frame (as fast as the camera can move vertically).
#define ROW_JOB_PER_FRAME BG_RJ_SLOTS
// CGB: a row's half late in the frame waits for the next one (3 at most) while the view is 2 rows or more
// from both ends of the band: a row, a column and new tiles in one frame made it late (^ 2: never
// the frame a waiting column must go on in, COL_JOB_LY)
#define ROW_JOB_LY 96u
#define ROW_JOB_WAITS() (bg_gdma_isr_on && LY_REG >= ROW_JOB_LY && ((bg_vbl_frames ^ 2u) & 3u) \
    && (uint8_t)(cam_row - mt_band) >= 2u && (uint8_t)(mt_band + 15u - (uint8_t)((uint16_t)(cam_py + 143u) >> 4)) >= 2u)
static uint8_t row0_job_pos = 16; // == 16: idle
static uint8_t row_job_row;       // map row being written
static uint8_t band_cam_row = 0xFF; // camera row the band was last checked against
static uint8_t col_job_step = COL_JOB_STEPS; // == COL_JOB_STEPS: idle
static uint8_t col_job_slot;
static uint8_t col_job_issued;  // slice handed to the VBlank handler, not yet acknowledged
static uint8_t row0_job_issued;
uint16_t col_job_col;    // column being / last written (columns up to loaded_r are wanted)
uint16_t max_scroll_px;

// No column or row job: the ring holds the columns up to loaded_r and the band's rows
static void stream_jobs_reset(void) {
    col_job_col = loaded_r;
    col_job_step = COL_JOB_STEPS;
    row0_job_pos = 16;
    col_job_issued = row0_job_issued = 0; bg_cj_pending = bg_rj_pending = 0; bg_fj_n = 0;
    band_cam_row = 0xFF;
}

static uint16_t scroll_acc;
static uint8_t prev_joy;
static uint8_t previous_oam_index;
// Hides the sprites from .. previous_oam_index - 1 (shadow_OAM is 256 byte aligned). As a
// C loop this was a third of the level sprites' time on a busy DMG frame.
static void oam_clear_rest(uint8_t from) __naked {
    (void)from;
    __asm
        ld      c, a
        ld      a, (_previous_oam_index)
        sub     a, c
        ld      b, a
        ld      a, c
        add     a, a
        add     a, a
        ld      l, a
        ld      h, #>_shadow_OAM
        ld      de, #4
        xor     a, a
    1$:
        ld      (hl), a
        add     hl, de
        dec     b
        jr      NZ, 1$
        ret
    __endasm;
}
static uint16_t sp_stream_idx;
static uint16_t sp_cache_col;
static uint8_t sp_fill_pending;
uint16_t cached_collision_col;
uint8_t view_rev;   // the orientation on screen (player.reversed: the one the game is in)

// CGB seamless mirror portal (mt_cgb_flip levels): the mirrored picture is built into the BG map
// that is not shown while the game runs (a few columns per frame, in the time left before
// VBlank), from when a mirror portal comes near; once the player is through it and the map holds
// the current column window, the VBlank handler switches LCDC to it together with the new
// scroll. Elsewhere (DMG) mirror_reload() redraws everything with the display off.
#define OBJ_MIRROR_PORTAL 126
#define OBJ_MIRROR_EXIT   121
#define MJ_LY_LIMIT 106u       // build a part (4 cells) of a row only before this line (~20 lines)
#define MJ_LY_LIMIT_MIXED 100u // the same with palettes per quarter
// A step must end before VBlank with the music interrupt's worst case (~20 lines) on top: the
// limits 120-134 (2026-11-13) ended busy frames at line ~140 and dropped one frame in ten near a
// portal, and every dropped frame skips a parallax step
#define MJ_LY_PART 108u        // work out a part (4 rows) of a column only before this line (~13 lines)
#define MJ_LY_PART_MIXED 104u  // the same with palettes per quarter (~17)
#define MJ_LY_WRITE 108u       // write a worked out column only before this line (~20 lines)
#define MJ_AHEAD_PX 512u        // the build starts this far before a mirror portal (cam x)
#define MJ_LY_RUSH 116u        // through the portal, the view still the old one: any step before this line
#define MJ_LY_CLOSED 124u      // the same while the view is fully closed (a part: ~11 lines)
#define MJ_MAX_WAIT 48u        // frames the switch may wait (then mirror_reload, screen off); the view closes in ~12
static uint8_t seamless;       // this level uses the seamless switch
uint8_t mirror_instant;        // the last mirror portal touched is "Instant": no seamless switch (sp_draw.c)
static uint8_t mj_active;      // building the other map (2: column mj_next is worked out, not written)
static uint8_t mj_target;      // its orientation (!view_rev)
static uint8_t mj_map_hi;      // its address >> 8 (0x98 / 0x9C)
static uint16_t mj_next;       // next map column to build into it
static uint8_t mj_row_pending; // map row to write into it (the band moved), 0xFF: none
static uint8_t mj_far;         // a mirror portal ahead that is not loaded yet (checked every 8th frame)
static uint8_t mj_part;        // parts of column mj_next worked out (mj_prepare_column), or of the row built
static uint8_t mj_wait;        // frames player.reversed != view_rev
static uint8_t mj_frame;       // bg_vbl_frames when this game loop iteration started
// the view is closing or closed (fade.c): its map gets sky only
#define MIRROR_FX_CLOSES() ((uint8_t)(mirror_fx_state - 1u) < 2u)

// (one call site for the banked call: this bank is full)
static void fade_view_again(void) { fade_reset_view(); }
static uint8_t dmg_mirror_due; // DMG: mirror the picture right after the coming VBlank
static void bg_map_reset(void);
static uint8_t reduce_flash;
static uint8_t pause_suppress_jump;
#if ENABLE_DEBUG_MODE
static uint8_t debug_ly;      // scanline the game logic had finished at (last frame)
static uint8_t debug_max_ly;  // worst one since debug mode was switched on
#endif
static uint8_t target_bg_idx;
static uint8_t died;
static int16_t py;
Player player;   // the only player: player_update and the object logic use it directly (player.h)
#ifdef DEBUG_PROFILE
Player * volatile gpplayer = &player;   // tools: the bot reads the whole player state
#endif
static uint8_t practice_mode = 0;

// Player frames streamed from ROM (tools/make_cube_icon_frames.py): only the image shown is in
// VRAM, the VBlank handler copies it into sprite tiles 0..3 or 4..7, double buffered (the frame
// shown switches once the copy is done). The cube and the ship share the buffers.
// Cube (icon select 0..25, 0 = the original cube): 48 rotation steps of 7.5 degrees, 24 images,
// the other half drawn flipped both ways (the Famidash icons 1..25 too). The
// physics turn the cube in 24 steps (anim_frame); the half step in between comes from anim_timer.
// DMG: the player has its own sprite palette, OBP1 (dmg_player_obp).
// Ship: 31 images from 45 degrees nose down to 45 up in 3 degree steps, following its flight
// direction (ship_tilt_vy), eased.
// Ball: like the cube, 48 steps from 24 images, rolling all the time (anim_frame turns on the
// ground too).
// UFO: Famidash's, 5 images: 15 and 8 degrees nose down, level, 8 and 15 up, following its
// vertical speed (ufo_tilt_vy): it tilts nose down on a jump and up as it falls.
// Mini ship, ball, UFO and cube: 8x8 images in the first tile of the buffer.
// Frame ids: cube step 0..47, ship PL_SHIP + image, ball PL_BALL + step, UFO PL_UFO + image,
// mini PL_MINI + image (MINI_*_FIRST ..), mini cube PL_MINI_CUBE + its 15 degree step (0..23:
// 12 images of the icon's, mini_cube_frames.h, the second half turn flipped both ways).
#define PL_SHIP 64
#define PL_BALL 128
#define PL_UFO 192
#define PL_MINI 200
#define PL_MINI_CUBE (PL_MINI + MINI_FRAME_COUNT)
// The ship's spin into the end wall (GDA's: the pull turns the cube's step on, 15 degrees about
// every 2 frames, start_end_anim): PL_SHIP_SPIN + the step (0..23, 15 degrees each clockwise from
// level), the mini ship PL_MINI_SPIN + the step / 2 (30 degrees each). The second half turn and
// the steps past 135 degrees: images of the first, flipped both ways (spin_half).
#define PL_SHIP_SPIN (PL_SHIP + SHIP_FRAME_COUNT)
#define PL_MINI_SPIN (PL_MINI_CUBE + 2u * MINI_CUBE_FRAMES)
// image of the steps 0 .. 165 degrees: ship frame (45 - 3k degrees), SHIP_FRAME_COUNT + j spin frame j
// (60 .. 120), the last three flipped both ways (-45, -30, -15 turned half round)
static const uint8_t ship_spin_img[12] = { 15, 10, 5, 0, SHIP_FRAME_COUNT, SHIP_FRAME_COUNT + 1,
    SHIP_FRAME_COUNT + 2, SHIP_FRAME_COUNT + 3, SHIP_FRAME_COUNT + 4, 30, 25, 20 };
// ... the mini ship's, 0 .. 150 degrees: mini frame (MINI_SHIP_FIRST: 30, 15, 0, -15, -30), 16 + j
// mini spin frame j (60, 90, 120), the last flipped both ways (-30)
static const uint8_t mini_spin_img[6] = { 2, 0, 16, 17, 18, 4 };
static uint8_t spin_half(uint8_t id) {
    if (id >= PL_MINI_SPIN) {
        uint8_t k = (uint8_t)(id - PL_MINI_SPIN), h = (k >= 6u) ? (uint8_t)(k - 6u) : k;
        return (uint8_t)((h == 5u) ^ (k >= 6u));
    }
    if (id >= PL_SHIP_SPIN && id < PL_BALL) {
        uint8_t k = (uint8_t)(id - PL_SHIP_SPIN), h = (k >= 12u) ? (uint8_t)(k - 12u) : k;
        return (uint8_t)((h >= 9u) ^ (k >= 12u));
    }
    return 0;
}
static uint8_t mini_cube_m;  // the selected icon's mini icon (mini_cube_frames.h)
// ship / UFO: tilted images, drawn mirrored (no half turn); the UFO 1 px higher than the cube, the
// ship 1 px lower (its image, rows 2..14, then rests on the bottom of the collision box)
#define PL_TILTED(id) ((id) >= PL_UFO || ((id) >= PL_SHIP && (id) < PL_BALL))
static metasprite_t cube_ms[3];
static uint8_t cube_front;   // buffer shown: tiles 0..3 / 4..7
static uint8_t cube_shown;   // frame id of the image in it
static uint8_t cube_req;     // frame id being copied to the other buffer, 0xFF: none
static uint8_t cube_mirror;  // bit 0 gravity_flipped, bit 1 view_rev: the ship / UFO is drawn flipped Y / X,
                             // the cube and the ball spin the other way with one of them (cube_turn)
static uint8_t cube_img_mir; // cube_mirror the frame shown was chosen in
static uint8_t cube_req_mir; // ... and the one being copied
static uint8_t cube_req_cut; // the level end's frame the one being copied is cut for (end_wall.c), 0: whole
uint8_t ship_tilt;           // ship image shown (eased towards the flight direction; trail.c)
static uint8_t ufo_tilt;     // ... and the UFO's

// image (0..23) of a step: no division on the SM83
#define CUBE_IMG(st) ((uint8_t)((st) >= CUBE_ICON_FRAMES ? (st) - CUBE_ICON_FRAMES : (st)))
#define CUBE_MIRROR() ((uint8_t)(player.gravity_flipped | (view_rev << 1)))
// the image of a frame id (cube / ball steps 24 apart share one)
// (the cube first: it is asked every frame)
#define PL_KEY(id) ((id) < PL_SHIP ? CUBE_IMG(id) : (id) < PL_BALL ? (id) : (id) < PL_UFO ? (uint8_t)(PL_BALL + CUBE_IMG((uint8_t)((id) - PL_BALL))) \
    : ((id) >= PL_MINI_CUBE + MINI_CUBE_FRAMES && (id) < PL_MINI_SPIN) ? (uint8_t)((id) - MINI_CUBE_FRAMES) : (id))

static uint8_t cube_step(void) {
    uint8_t s = (uint8_t)(player.anim_frame << 1);
    if (player.anim_timer >= 11u) s++;   // halfway to the next step (in the air, or settling)
    return s;
}

static uint8_t ball_step(void) {
    return (uint8_t)((player.anim_frame << 1) + (player.anim_timer >= 11u ? 1u : 0u));
}

// The cube and the ball are never drawn mirrored (an icon that is not symmetric would turn into
// its mirror image): their angle on screen, in half steps clockwise, is the step, or minus the
// step on the ceiling or in mirror mode (one of them: they spin anticlockwise there).
static uint8_t cube_turn(uint8_t s) {
    return (cube_mirror == 1u || cube_mirror == 2u) ? (uint8_t)(s ? 48u - s : 0) : s;
}

static uint8_t player_frame_id(void) {
    if (player.mode == MODE_SHIP) return (uint8_t)(PL_SHIP + ship_tilt);
    if (player.mode == MODE_UFO) return (uint8_t)(PL_UFO + ufo_tilt);
    if (player.mode == MODE_BALL) return (uint8_t)(PL_BALL + cube_turn(ball_step()));
    uint8_t s = cube_turn(cube_step());
    // (a step under 24 is never drawn flipped)
    if (s >= CUBE_ICON_FRAMES && CUBE_NO_FLIP(look_icon)) s -= CUBE_ICON_FRAMES;
    return s;
}

// Icons 1..45 (Famidash and custom, tools/make_cube_icon_frames.py): 24 frames like icon 0, 10 icons a bank
static const uint8_t *player_frame_src(uint8_t id) {
    if (id < PL_SHIP) {
        if (look_icon == 0) return CUBE_ICON0_FRAME(CUBE_IMG(id));
        uint8_t j = (uint8_t)(look_icon - 1u);
        const uint8_t *base = cube_fd_frames_0;
        if (j >= CUBE_FD_PER_BANK) { j -= CUBE_FD_PER_BANK; base = cube_fd_frames_1; }
        if (j >= CUBE_FD_PER_BANK) { j -= CUBE_FD_PER_BANK; base = cube_fd_frames_2; }
        if (j >= CUBE_FD_PER_BANK) { j -= CUBE_FD_PER_BANK; base = cube_fd_frames_3; }
        if (j >= CUBE_FD_PER_BANK) { j -= CUBE_FD_PER_BANK; base = cube_fd_frames_4; }
        return base + ((uint16_t)j * CUBE_FD_FRAMES + CUBE_IMG(id)) * 64u;
    }
    if (id >= PL_MINI_SPIN) {
        uint8_t k = (uint8_t)(id - PL_MINI_SPIN);
        if (k >= 6u) k -= 6u;
        k = mini_spin_img[k];
        return (k >= 16u) ? MINI_SPIN_FRAME(k - 16u) : MINI_FRAME(k);
    }
    if (id >= PL_MINI_CUBE) {
        uint8_t k = (uint8_t)(id - PL_MINI_CUBE);
        if (k >= MINI_CUBE_FRAMES) k -= MINI_CUBE_FRAMES;
        return MINI_CUBE_FRAME(mini_cube_m, k);
    }
    if (id >= PL_UFO) {
        if (id >= PL_MINI) id -= PL_MINI - PL_UFO - UFO_FRAME_COUNT;   // (the mini frames follow the UFO's)
        const uint8_t *f = UFO_FRAME(id - PL_UFO);
        if (_cpu != CGB_TYPE) f += UFO_GB_OFFSET;
        return f;
    }
    if (id >= PL_BALL) return BALL_FRAME(CUBE_IMG((uint8_t)(id - PL_BALL)));
    if (id >= PL_SHIP_SPIN) {
        uint8_t k = (uint8_t)(id - PL_SHIP_SPIN);
        if (k >= 12u) k -= 12u;
        k = ship_spin_img[k];
        return (k >= SHIP_FRAME_COUNT) ? SHIP_SPIN_FRAME(k - SHIP_FRAME_COUNT) : SHIP_FRAME(k);
    }
    return SHIP_FRAME(id - PL_SHIP);
}

static uint8_t player_frame_bank(uint8_t id) {
    if (id >= PL_MINI_CUBE && id < PL_MINI_SPIN) return BANK(mini_cube_frames);
    if (id >= PL_SHIP || look_icon == 0) return BANK(cube_icon_frames);
    if (look_icon <= CUBE_FD_PER_BANK) return BANK(cube_fd_frames_0);
    if (look_icon <= 2 * CUBE_FD_PER_BANK) return BANK(cube_fd_frames_1);
    if (look_icon <= 3 * CUBE_FD_PER_BANK) return BANK(cube_fd_frames_2);
    return (look_icon <= 4 * CUBE_FD_PER_BANK) ? BANK(cube_fd_frames_3) : BANK(cube_fd_frames_4);
}

// Display off, after load_gameplay_sprite_tiles and player init
static void cube_icon_reset(void) {
    cube_req = 0xFF;
    bg_cube_pending = 0;
    mini_cube_m = mini_cube_of_icon(look_icon);
    cube_mirror = cube_img_mir = CUBE_MIRROR();
    player_draw_dy_snap();
    cube_front = 0;
    ship_tilt = SHIP_FRAME_LEVEL;
    ufo_tilt = UFO_FRAME_LEVEL;
    cube_shown = player_frame_id();
    cube_tiles_load_now(player_frame_src(cube_shown), player_frame_bank(cube_shown), 0);
}

// Ship: ease the tilt towards the flight direction, at most 2 images (6 degrees) a frame
static const uint16_t ship_tilt_vy[] = SHIP_TILT_VY;
static void ship_tilt_update(void) {
    int16_t vy = player.gravity_flipped ? -player.vel_y.w : player.vel_y.w;   // + toward the rest surface
    uint16_t a = (vy < 0) ? (uint16_t)-vy : (uint16_t)vy;
    // how many of the 15 speeds a reaches: 4 steps (counting up took up to ~6 lines)
    uint8_t k = 0, s = 8;
    do {
        if (a >= ship_tilt_vy[(uint8_t)(k + s - 1u)]) k += s;
        s >>= 1;
    } while (s);
    uint8_t target = (vy > 0) ? (uint8_t)(SHIP_FRAME_LEVEL - k) : (uint8_t)(SHIP_FRAME_LEVEL + k);
    if (ship_tilt + 2u <= target) ship_tilt += 2;
    else if (ship_tilt < target) ship_tilt++;
    else if (ship_tilt >= target + 2u) ship_tilt -= 2;
    else if (ship_tilt > target) ship_tilt--;
}

// UFO: 2 steps (8, 15 degrees) from its speed, one image a frame: the other way from the ship, nose
// down on a jump, level around its top and on the ground, up as it falls
static const uint16_t ufo_tilt_vy[] = UFO_TILT_VY;
static void ufo_tilt_update(void) {
    int16_t vy = player.gravity_flipped ? -player.vel_y.w : player.vel_y.w;   // + toward the rest surface
    uint16_t a = (vy < 0) ? (uint16_t)-vy : (uint16_t)vy;
    uint8_t k = 0;
    while (k < (uint8_t)sizeof(ufo_tilt_vy) / 2u && a >= ufo_tilt_vy[k]) k++;
    uint8_t target = (vy > 0) ? (uint8_t)(UFO_FRAME_LEVEL + k) : (uint8_t)(UFO_FRAME_LEVEL - k);
    if (ufo_tilt < target) ufo_tilt++;
    else if (ufo_tilt > target) ufo_tilt--;
}

// Is frame want drawn flipped across (as the drawing in play_level does)?
static uint8_t player_frame_flipx(uint8_t want) {
    if (want >= PL_MINI_SPIN) return (uint8_t)(view_rev ^ spin_half(want));
    if (want >= PL_MINI_CUBE) return (want >= PL_MINI_CUBE + MINI_CUBE_FRAMES);
    if (want >= PL_MINI) {
        if (player.mode == MODE_BALL) return (cube_turn(ball_step()) >= 3u * MINI_BALL_FRAMES);
        if (player.mode == MODE_UFO && ufo_tilt > UFO_FRAME_LEVEL) return !view_rev;
        return view_rev;
    }
    if (PL_TILTED(want)) return (uint8_t)(view_rev ^ spin_half(want));
    return ((want >= PL_BALL ? (uint8_t)(want - PL_BALL) : want) >= CUBE_ICON_FRAMES);
}

// Asks for frame want (copied into the other buffer if it is not the one shown) and returns the
// frame id shown this frame, in the buffer at sprite tile cube_front * 4
static uint8_t player_frame_show(uint8_t want) {
    uint8_t cut = (end_anim_state == END_ANIM_PULL) ? end_next_cut : 0;
    // (an image cut at the end wall only with the frame it is cut for)
    if (cube_req != 0xFF && !bg_cube_pending && (!cube_req_cut || cube_req_cut == end_anim_frame)) {
        cube_front ^= 1;
        cube_shown = cube_req;
        cube_img_mir = cube_req_mir;
        cube_req = 0xFF;
    }
    uint8_t same = (!cut && (end_anim_state != END_ANIM_PULL || end_cov != END_PULL_CUT) && PL_KEY(want) == PL_KEY(cube_shown));
    if (same) cube_img_mir = cube_mirror;
    else if (cube_req == 0xFF) {
        bg_cube_src = player_frame_src(want);
        bg_cube_bank = player_frame_bank(want);
        bg_cube_dst = (uint8_t *)(0x8000u + ((uint16_t)(cube_front ^ 1u) << 6));
        if (cut) bg_cube_src = end_pull_image(bg_cube_src, bg_cube_bank, player_frame_flipx(want));
        cube_req_cut = cut;
        cube_req = want;
        cube_req_mir = cube_mirror;
        bg_cube_pending = (want >= PL_MINI_CUBE) ? 2u : 4u;   // tiles (DMG: copied a few per VBlank)
    }
    return same ? want : cube_shown;
}

// cube_ms's 2 sprites at (x, y), as move_metasprite (base tile, base prop 0), without its generic loop
static uint8_t player_ms_put(uint8_t oam, uint8_t x, uint8_t y) {
    uint8_t *o = (uint8_t *)&shadow_OAM[oam];
    y = (uint8_t)(y + cube_ms[0].dy);
    x = (uint8_t)(x + cube_ms[0].dx);
    *o++ = y; *o++ = x; *o++ = cube_ms[0].dtile; *o++ = cube_ms[0].props;
    *o++ = y; *o++ = (uint8_t)(x + 8u); *o++ = cube_ms[1].dtile; *o = cube_ms[1].props;
    return 2;
}

static const metasprite_t *player_frame_metasprite(uint8_t want) {
    uint8_t show = player_frame_show(want);
    uint8_t t = (uint8_t)(cube_front << 2);
    // cube / ball, second half turn: the image of the step - 24, flipped both ways (halves swapped)
    uint8_t tilted = PL_TILTED(show);
    uint8_t turn = tilted ? 0 : (show >= PL_BALL) ? (uint8_t)(show - PL_BALL) : show;
    uint8_t flip = (turn >= CUBE_ICON_FRAMES) ? (S_FLIPX | S_FLIPY) : 0;
    if (tilted && show >= PL_SHIP_SPIN && show < PL_BALL && spin_half(show)) flip = S_FLIPX | S_FLIPY;
    uint8_t l = flip ? (uint8_t)(t + 2) : t, r = flip ? t : (uint8_t)(t + 2);
    // still the image from before a flip of the drawing (its copy is a frame late): undo that
    // flip, so for this frame the player looks exactly as on the last one
    uint8_t undo = tilted ? (uint8_t)(cube_img_mir ^ cube_mirror) : 0;
    if (undo & 1u) flip ^= S_FLIPY;
    if (undo & 2u) { uint8_t x = l; l = r; r = x; flip ^= S_FLIPX; }
    int8_t dy = !tilted ? 0 : (show < PL_BALL) ? 1 : -1;  // the ship a pixel lower, the UFO higher,
    int8_t dx = (show >= PL_BALL && !tilted) ? 0 : -1;   // the ball a pixel further right
    flip |= S_PALETTE;   // DMG: OBP1, the player's palette (CGB: ignored)
    cube_ms[0].dy = dy; cube_ms[0].dx = dx; cube_ms[0].dtile = l; cube_ms[0].props = flip;
    cube_ms[1].dy = 0;  cube_ms[1].dx = 8;  cube_ms[1].dtile = r; cube_ms[1].props = flip;
    cube_ms[2].dy = (int8_t)0x80;   // METASPR_TERM
    return cube_ms;
}

static const uint8_t bg_pals[] = {
    0xE4, // 0: Normal (W:W, LG:LG, DG:DG, B:B)
    0x39, // 1: Inverse (W:LG, LG:DG, DG:B, B:W)
    0x3E, // 2: Inverse (W:DG, LG:B, DG:B, B:W)
    0x3F  // 3: Inverse (W:B, LG:B, DG:B, B:W)
};

// DMG background theme (bg_pals index) a level starts with: the same mapping as the colour triggers
// in process_sprite_logic, applied to the level's starting background colour (colour id) so
// the first stretch before the first trigger already has the right shades.
static uint8_t dmg_start_bg_idx(void) {
    if (_cpu == CGB_TYPE) return 0;
    if (sgb_present) return 1;   // SGB: one theme, the colour triggers change the SGB colours (like CGB)
    return famidash_colour_band(l->bg_color);
}

// The theme actually shown: "gradient" off keeps the inverse themes (1, 2) on the normal one
static uint8_t dmg_shown_bg_idx(uint8_t idx) {
    return (reduce_flash && (idx == 1 || idx == 2)) ? 0 : idx;
}

// Sprite palette on a black DMG background (bg_pals[3]): shades 1 and 2 as normal, black -> white
#define DMG_OBP_ON_BLACK 0x24
// OBP1: the player (cube, ship, ball, mini), in the shades chosen in the icon select menu on every
// theme: colour 1 secondary, 2 primary, 3 outline. The outline is black, or white on the dark grey
// and black themes (2, 3), so the cube always stands out from the sky, also on a real DMG screen.
// SGB (always theme 1): black, the primary shade is its bright colour; sgb_dark_sky: white.
static uint8_t dmg_player_obp(uint8_t idx) {
    uint8_t outline = (idx >= 2 || sgb_dark_sky) ? 0 : 3;
    uint8_t primary = sgb_present ? 2u : look_1;
    return (uint8_t)((outline << 6) | (primary << 4) | (look_2 << 2));
}

// Shared blank tile for SHOW BG off (solid areas instead of BG art).
// Lives in this bank (10), NOT in HOME/bank 0 which is 98% full.
static const uint8_t blank_bg_tile[16] = {0};

// Blank CGB parallax VRAM (Bank 1 tiles 0..47) so parallax areas render
// as solid sky color. Must be called with DISPLAY OFF. Bank-10 local so
// HOME stays untouched.
static void blank_parallax_vram(void) {
    if (_cpu != CGB_TYPE) return;
    VBK_REG = 1;
    for (uint8_t i = 0; i < 48; i++) {
        set_bkg_data(i, 1, blank_bg_tile);
    }
    VBK_REG = 0;
}

static void reload_level_state(uint8_t idx) {
    NR52_REG = 0x80;
    NR51_REG = 0xFF;
    NR50_REG = 0x77;
    disable_interrupts();
    DISPLAY_OFF;
    look_new();
    bg_map_reset();
    view_rev = 0;

    // Reload tileset and sprite data on respawn/restart
    load_level_bg_sheet(idx, 0, level_tiles, level_tile_count, level_tiles_bank);
    apply_level_bg_tiles(idx, 0);
    if (!setting_show_bg_enabled) {
        // Hide BG: blank DMG tile 12 so empty areas are solid
        set_bkg_data(12, 1, blank_bg_tile);
    }

    load_gameplay_sprite_tiles();   // sprite_tiles.png
    reapply_shared_slots(idx, 0);   // DMG: saw tiles in sprite tiles it overwrote
    if (practice_mode) load_checkpoint_tiles();
    debug_load_hud_tiles();
    percent_hud_load_tiles();
    bg_drift_px = 0;
    if (_cpu == CGB_TYPE) {
        if (setting_show_bg_enabled) init_bg_parallax();
        else blank_parallax_vram();
        last_bg_phase = 0;
        load_menu_ground_tiles();
        cam_py = MAP_Y0 + 128u;
    } else {
        cam_py = MAP_Y0 + 112u;
    }
    mt_band = band_for_cam(cam_py, BAND_MAX);

    cam_px = 0;
    scroll_acc = 0;
    loaded_r = BKG_MT_W - 1;
    stream_jobs_reset();
    broken_reset();   // broken bricks come back
    target_bg_idx = dmg_start_bg_idx();
    if (_cpu != CGB_TYPE) famidash_fade_left = 0;   // no DMG theme step left over
    pause_suppress_jump = 0;
    end_anim_state = END_ANIM_INACTIVE;
    end_anim_frame = 0;
    end_shake_timer = 0;
    end_trigger_requested = 0;
    player_init(&player, 0, 240);
    player.y_base = Y_BASE_MAX;
    cube_icon_reset();
    sp_cache_reset(&active_sp, &sp_stream_idx);
    coins_reset();
    coins_saved = saved_level_coins(level_save_slot[idx]);
    percent_hud_reset(max_scroll_px);
    attempt_text_start(1, 0, cam_py);
    sp_cache_col = 0xFFFF;
    sp_fill_pending = 0;
    previous_oam_index = MAX_HARDWARE_SPRITES;
    cached_collision_col = 0xFFFF;
    move_bkg(0, (uint8_t)cam_py);
    BGP_REG = bg_pals[dmg_shown_bg_idx(target_bg_idx)];
    DMG_LOOK_SYNC();
    if (_cpu == CGB_TYPE) {
        famidash_reset_bg_palettes(idx);
    } else {
        sgb_set_sky(l->bg_color);
        sgb_flush();
    }
    fill_scroll_bg(level_map, level_map_w, level_map_bank, 0);
    DISPLAY_ON;
    if (setting_music_enabled) {
        if (music_play_level_fur(idx)) {
            TAC_REG = 0x04;
            music_ready = 1;
        }
    }
    enable_interrupts();
}

extern uint16_t fur_end;   // music_select.c

#define MAX_PRACTICE_CHECKPOINTS 10

typedef struct {
    Player   player;
    uint16_t cam_px;
    uint16_t cam_py;
    uint16_t scroll_acc;
    uint8_t  bg_drift_px;
    uint8_t  target_bg_idx;
    uint8_t  active;
    uint16_t world_x;
    uint16_t world_y;
    palette_color_t bg_palettes[20];
    uint16_t cam_portal_y;
} PracticeCheckpoint;

static PracticeCheckpoint practice_checkpoints[MAX_PRACTICE_CHECKPOINTS];
static uint8_t practice_cp_count = 0;
static uint16_t last_cp_cam_px = 0;

static void practice_clear_checkpoints(void) {
    uint8_t i;
    practice_cp_count = 0;
    last_cp_cam_px = 0;
    for (i = 0; i < MAX_PRACTICE_CHECKPOINTS; i++) {
        practice_checkpoints[i].active = 0;
    }
}

static void practice_add_checkpoint(void) {
    uint8_t i;
    PracticeCheckpoint *cp;
    if (player.dead || end_anim_state != END_ANIM_INACTIVE || player.level_complete) return;
    if (practice_cp_count >= MAX_PRACTICE_CHECKPOINTS) {
        for (i = 0; i < MAX_PRACTICE_CHECKPOINTS - 1; i++) {
            practice_checkpoints[i] = practice_checkpoints[i + 1];
        }
        practice_cp_count = MAX_PRACTICE_CHECKPOINTS - 1;
    }
    cp = &practice_checkpoints[practice_cp_count];
    cp->player = player;
    cp->cam_px = cam_px;
    cp->cam_py = cam_py;
    cp->cam_portal_y = cam_portal_y;
    cp->scroll_acc = scroll_acc;
    cp->bg_drift_px = bg_drift_px;
    cp->target_bg_idx = target_bg_idx;
    cp->world_x = cam_px;
    cp->world_y = PLAYER_WORLD_Y();
    cp->active = 1;
    if (_cpu == CGB_TYPE) {
        memcpy(cp->bg_palettes, famidash_bg_target, 20 * sizeof(palette_color_t));
    } else {
        cp->bg_palettes[0] = sgb_sky_id;   // (the SGB colours restore from it)
    }
    practice_cp_count++;
    last_cp_cam_px = cam_px;
}

static void practice_remove_checkpoint(void) {
    if (practice_cp_count > 1) {
        practice_cp_count--;
        practice_checkpoints[practice_cp_count].active = 0;
        last_cp_cam_px = cam_px;
    } else if (practice_cp_count == 1) {
        practice_checkpoints[0].cam_px = 0;
        if (_cpu == CGB_TYPE) {
            practice_checkpoints[0].cam_py = MAP_Y0 + 128u;
        } else {
            practice_checkpoints[0].cam_py = MAP_Y0 + 112u;
        }
        practice_checkpoints[0].scroll_acc = 0;
        practice_checkpoints[0].bg_drift_px = 0;
        practice_checkpoints[0].target_bg_idx = dmg_start_bg_idx();
        practice_checkpoints[0].bg_palettes[0] = l->bg_color;
        practice_checkpoints[0].world_x = 0;
        practice_checkpoints[0].world_y = practice_checkpoints[0].cam_py;
        player_init(&practice_checkpoints[0].player, 0, 240);
        practice_checkpoints[0].player.y_base = Y_BASE_MAX;
        last_cp_cam_px = cam_px;
    }
}

static uint8_t practice_has_checkpoint(void) {
    return (practice_cp_count > 0 && practice_checkpoints[practice_cp_count - 1].active);
}

static void practice_init_checkpoint(void) {
    if (practice_cp_count == 0) {
        practice_add_checkpoint();
    }
}

static uint8_t practice_draw_checkpoints(uint8_t oam_index, uint16_t cam_x, uint16_t cam_y, uint8_t reversed) {
    uint8_t cpi;
    for (cpi = 0; cpi < practice_cp_count; cpi++) {
        PracticeCheckpoint *cp = &practice_checkpoints[cpi];
        if (!cp->active) continue;
        int16_t dist_x = (int16_t)cp->world_x - (int16_t)cam_x;
        int16_t ox;
        if (reversed) {
            ox = (int16_t)MIRROR_PLAYER_SCREEN_X - dist_x + 8;
        } else {
            ox = (cam_x < PLAYER_SCREEN_X) ? ((int16_t)cp->world_x + 8) : (dist_x + (int16_t)PLAYER_SCREEN_X + 8);
        }
        int16_t oy = (int16_t)cp->world_y - (int16_t)cam_y + 16;
        if (ox >= 0 && ox <= 168 && oy >= 0 && oy <= 160 && oam_index <= 38) {
            shadow_OAM[oam_index].x = (uint8_t)ox;
            shadow_OAM[oam_index].y = (uint8_t)oy;
            shadow_OAM[oam_index].tile = CHECKPOINT_TILE_BASE;
            shadow_OAM[oam_index].prop = (_cpu == CGB_TYPE) ? S_PAL(1) : 0;
            oam_index++;

            shadow_OAM[oam_index].x = (uint8_t)(ox + 8);
            shadow_OAM[oam_index].y = (uint8_t)oy;
            shadow_OAM[oam_index].tile = CHECKPOINT_TILE_BASE + 2;
            shadow_OAM[oam_index].prop = (_cpu == CGB_TYPE) ? S_PAL(1) : 0;
            oam_index++;
        }
    }
    return oam_index;
}

// The joypad in a level: FLIP A/B swaps the two buttons, UP is the jump button too
static uint8_t level_joypad(void) {
    uint8_t joy = joypad();
    if (setting_flip_ab) {
        uint8_t ab = joy & (J_A | J_B);
        if (ab == J_A || ab == J_B) joy ^= (J_A | J_B);
    }
    if (joy & J_UP) joy |= J_A;
    return joy;
}

// play_level helpers: the rare paths (pause, level complete, mirror portal, death, level end).
// They are out of play_level because SDCC's register allocator is very slow on one huge
// function. Per-frame code stays inline: moving it out cost frames on DMG.

// Pause menu (Start). Returns 1 when the player chose to leave the level.
static void practice_respawn(uint8_t idx);

static uint8_t pause_menu(uint8_t idx) {
    music_gate_off();
    wait_vbl_done();

    // Pause music and mute active sound
    uint8_t saved_music_ready = music_ready;
    music_ready = 0;
    TAC_REG = 0x00; // Stop hardware timer to prevent music drift/desync
    NR12_REG = 0; NR14_REG = 0x80;
    NR22_REG = 0; NR24_REG = 0x80;
    NR30_REG = 0;
    NR42_REG = 0; NR44_REG = 0x80;

    // Tint screen 1 gradient step down
    uint8_t saved_bgp = BGP_REG;
    uint8_t saved_obp0 = OBP0_REG;
    uint8_t saved_obp1 = OBP1_REG;

    uint8_t saved_scx = SCX_REG;
    uint8_t saved_scy = SCY_REG;
    uint8_t fine_scx = saved_scx & 7;
    uint8_t fine_scy = saved_scy & 7;

    // Grid-lock background
    wait_vbl_done();
    move_bkg((uint8_t)(saved_scx - fine_scx), (uint8_t)(saved_scy - fine_scy));

    if (_cpu == CGB_TYPE) {
        fade_apply_pause_box_palettes();
        bg_fj_n = 0;
        static const palette_color_t pause_pal[4] = {
            RGB8(0, 0, 0), RGB8(0, 0, 0), RGB8(180, 215, 255), RGB8(255, 255, 255)
        };
        set_sprite_palette(7, 1, pause_pal);

        // Play / Menu / Restart: white ring, light green body (top sprites) and dark green body
        // (bottom sprites), yellow / cyan icon with a white border
        static const palette_color_t play_btn_pal[4] = {
            RGB8(0, 0, 0), RGB8(255, 255, 255), RGB8(176, 232, 96), RGB8(255, 235, 20)
        };
        static const palette_color_t play_btn_pal_dark[4] = {
            RGB8(0, 0, 0), RGB8(255, 255, 255), RGB8(116, 196, 52), RGB8(255, 235, 20)
        };
        static const palette_color_t misc_btn_pal[4] = {
            RGB8(0, 0, 0), RGB8(255, 255, 255), RGB8(176, 232, 96), RGB8(30, 245, 255)
        };
        static const palette_color_t misc_btn_pal_dark[4] = {
            RGB8(0, 0, 0), RGB8(255, 255, 255), RGB8(116, 196, 52), RGB8(30, 245, 255)
        };
        set_sprite_palette(6, 1, play_btn_pal);
        set_sprite_palette(2, 1, play_btn_pal_dark);
        set_sprite_palette(5, 1, misc_btn_pal);
        set_sprite_palette(1, 1, misc_btn_pal_dark);

        // Practice Button: White rim & diamond outline, 2-tone green body
        static const palette_color_t practice_btn_pal[4] = {
            RGB8(0, 0, 0), RGB8(255, 255, 255), RGB8(176, 232, 96), RGB8(116, 196, 52)
        };
        set_sprite_palette(4, 1, practice_btn_pal);
        // the inside of its diamond: pale green on top, bright green below
        static const palette_color_t practice_diamond_pal[4] = {
            RGB8(0, 0, 0), RGB8(176, 244, 176), RGB8(92, 240, 56), RGB8(255, 255, 255)
        };
        set_sprite_palette(3, 1, practice_diamond_pal);
    } else {
        dmg_pause_colours(1);
    }

    // Hide all gameplay and level sprites, then load the pause tiles: they borrow the death
    // effect and checkpoint tiles, which must be off screen while they are overwritten
    for (uint8_t i = 0; i < 40; i++) {
        shadow_OAM[i].y = 0;
    }
    wait_vbl_done();
    init_pause_tiles();

    uint8_t selected_btn = PAUSE_BTN_PLAY;
    draw_pause_menu_sprites(selected_btn);
#if ENABLE_DEBUG_MODE
    if (debug_mode) debug_draw_hud(0, 0, 0);
#endif
    wait_vbl_done();

    uint8_t exit_level = 0;
    uint8_t restart_level = 0;
    while (joypad() & (J_START | J_SELECT | J_A | J_B)) wait_vbl_done();

    uint8_t p_prev_joy = 0;
    while (1) {
        wait_vbl_done();
        uint8_t p_joy = joypad();
        uint8_t p_pressed = p_joy & ~p_prev_joy;
        p_prev_joy = p_joy;

        if (p_pressed & J_LEFT) {
            if (selected_btn == 0) selected_btn = 3;
            else selected_btn--;
            draw_pause_menu_sprites(selected_btn);
        } else if (p_pressed & J_RIGHT) {
            if (selected_btn >= 3) selected_btn = 0;
            else selected_btn++;
            draw_pause_menu_sprites(selected_btn);
        } else if (p_pressed & (J_UP | J_DOWN)) {
            if (selected_btn == PAUSE_BTN_PRACTICE) selected_btn = PAUSE_BTN_PLAY;
            else selected_btn = PAUSE_BTN_PRACTICE;
            draw_pause_menu_sprites(selected_btn);
#if ENABLE_DEBUG_MODE
        } else if (p_pressed & J_B) {
            // B toggles debug mode (noclip + scanline readout); START resumes
            debug_mode ^= 1;
            debug_max_ly = 0;
            if (debug_mode) debug_draw_hud(0, 0, 0);
            else debug_hide_hud();
        } else if (p_pressed & J_START) {
            break;
#else
        } else if ((p_pressed & J_START) || (p_pressed & J_B)) {
            break;
#endif
        } else if (p_pressed & J_A) {
            if (selected_btn == PAUSE_BTN_PLAY) {
                break;
            } else if (selected_btn == PAUSE_BTN_MENU) {
                exit_level = 1;
                break;
            } else if (selected_btn == PAUSE_BTN_RESTART) {
                restart_level = 1;
                break;
            } else if (selected_btn == PAUSE_BTN_PRACTICE) {
                if (!practice_mode) {
                    practice_mode = 1;
                    practice_init_checkpoint();
                    if (setting_music_enabled) {
                        music_play_fur(FUR_STAYINSIDEME);
                        fur_end = 0;   // practice music loops
                        saved_music_ready = 1;
                    }
                    break;
                } else {
                    practice_mode = 0;
                    practice_clear_checkpoints();
                    restart_level = 1;
                    break;
                }
            }
        }
    }

    // Hide all pause menu UI sprites immediately (all 40: CGB's practice diamond is in 33 and 34;
    // 34 stayed on screen in a gameplay palette until a level sprite took its slot)
    for (uint8_t i = 0; i < 40; i++) {
        shadow_OAM[i].y = 0;
    }
    percent_hud_hide();   // redrawn next frame (the pause menu used its slots)

    if (_cpu == CGB_TYPE) {
        wait_vbl_done();
        fade_view_again();   // the pause dropped the fading cells' pending writes
        fade_restore_pause_box_palettes();
        set_sprite_palette(0, 8, gbc_sprite_palettes);
        look_palette();
        flush_ground_row();
    } else {
        BGP_REG = saved_bgp;
        OBP0_REG = saved_obp0;
        OBP1_REG = saved_obp1;
        DMG_LOOK_SYNC();
        dmg_pause_colours(0);
    }

    // Restore fractional background scroll
    move_bkg(saved_scx, saved_scy);

    if (exit_level) {
        practice_mode = 0;
        practice_clear_checkpoints();
        return 1;
    }

    // Practice mode: Restart goes back to the last checkpoint and the practice music keeps
    // going (resumed below like a normal unpause)
    if (restart_level && practice_mode) {
        practice_respawn(idx);
        restart_level = 0;
    }

    if (restart_level) {
        practice_clear_checkpoints();
        reload_level_state(idx);
        if (practice_mode) practice_init_checkpoint();
        prev_joy = level_joypad();
        player.last_joy = prev_joy;
        return 0;
    }

    NR30_REG = 0x80;
    music_reload_wave();

    wait_vbl_done();

    // The pause tiles borrowed these (exit and restart reload all sprite tiles)
    restore_death_tiles();
    restore_end_wall_tiles();
    if (practice_mode) load_checkpoint_tiles();
    attempt_text_load_tiles();

    // Synchronize music timer on VBLANK to prevent desync
    TIMA_REG = TMA_REG;
    IF_REG &= ~TIM_IFLAG;
    cgb_music_tick = 0;
    TAC_REG = 0x04;
    music_ready = saved_music_ready;

    prev_joy = level_joypad();
    player.last_joy = prev_joy;
    pause_suppress_jump = 1;
    return 0;
}

uint8_t  lc_pending;
uint8_t  lc_practice;
uint8_t  lc_coins;
uint16_t lc_attempts;

// The level was completed (after the end animation): save it and hand the result to
// STATE_LEVEL_COMPLETE, which shows the "LEVEL COMPLETE!" screen once play_level() returns
static void level_complete_record(uint8_t idx) {
    uint8_t slot = level_save_slot[idx];
    if (practice_mode) {
        record_level_progress(slot, 100, 1);
    } else {
        record_level_progress(slot, 100, 0);
        record_level_coins(slot, coins_collected);
    }
    lc_practice = practice_mode;
    lc_coins = coins_collected;
    lc_attempts = attempt_count;
    lc_pending = 1;
}

// The level end object was reached, or the camera stopped at the end wall: start the
// pull-to-the-edge animation
static void start_end_anim(void) {
    percent_hud_complete();
    end_anim_state = END_ANIM_PULL;
    end_anim_frame = 0;
    locked_scroll_px = view_rev
        ? (uint16_t)(-(int16_t)cam_px - MIRROR_PLAYER_SCREEN_X)
        : ((cam_px > PLAYER_SCREEN_X) ? (cam_px - PLAYER_SCREEN_X) : 0);
    locked_cam_py = cam_py;
    end_x0 = view_rev ? MIRROR_PLAYER_SCREEN_X : ((cam_px < PLAYER_SCREEN_X) ? (uint8_t)cam_px : PLAYER_SCREEN_X);
    int16_t y = (int16_t)PLAYER_WORLD_Y() + player_draw_dy - (int16_t)cam_py;
    end_y0 = (y < 0) ? 0 : (y > 143) ? 143u : (uint8_t)y;
    end_cov = END_PULL_CLEAR;
    y = (int16_t)(max_scroll_px - cam_px);
    end_wall_off = (y > 32) ? 32u : (uint8_t)y;
    end_pull_next(1);
    end_trigger_requested = 0;
    // the ship spins into the wall from its tilt (45 - 3 * ship_tilt degrees, to the nearest 15)
    if (player.mode == MODE_SHIP) {
        uint8_t t = (uint8_t)(ship_tilt * 3u + 7u);
        int8_t st = 3;
        while (t >= 15u) { t -= 15u; st--; }
        player.anim_frame = (uint8_t)((st < 0) ? st + 24 : st);
        player.anim_timer = 0;
    }
}

// First map column of the 16 the VRAM ring holds for camera column px (as mirror_reload loads them)
#define RING_COL0(px) ((px) >= 4u ? (uint16_t)((px) - 4u) : 0u)

// Display off: back to the 0x9800 map, no seamless switch in progress
static void bg_map_reset(void) {
    LCDC_REG &= (uint8_t)~LCDCF_BG9C00;
    bg_lcdc_map = 0xFF;
    mj_active = 0;
    mj_wait = 0;
    mj_far = 0;
    dmg_mirror_due = 0;
    mirror_fx_cancel();
}

// A mirror portal that would change the view is (nearly) on screen
static uint8_t mirror_portal_ahead(void) {
    uint8_t want = view_rev ? OBJ_MIRROR_EXIT : OBJ_MIRROR_PORTAL;
    for (uint8_t i = 0; i < MAX_ACTIVE_SP_OBJECTS; i++) {
        if (active_sp.active[i] && active_sp.obj[i] == want && !active_sp.activated[i]) {
            uint16_t x = active_sp.px[i];
            if (x + 64u > cam_px && x < cam_px + MJ_AHEAD_PX) return 1;
        }
    }
    // objects are loaded 176 px ahead only: the level's list for the rest (a busy part of a level
    // builds a column in several frames, and 176 px were not enough for 16 of them)
    if (!(bg_vbl_frames & 7u))
        mj_far = sp_object_ahead(l->sp_bank, l->sp_list, sp_stream_idx, cam_px + MJ_AHEAD_PX, want);
    return mj_far;
}

// Per frame, after the frame's work (CGB seamless levels): start, cancel or advance the build
// of the other map. Stops when VBlank comes near.
static void mirror_job(uint16_t px) {
    uint8_t needed = (player.reversed != view_rev);
    if (!mj_active) {
        if (!needed && !mirror_portal_ahead()) return;
        mj_active = 1;
        bg_fj_n = 0;     // (its list is in the buffer the job builds in)
        mj_target = !view_rev;
        mj_map_hi = (LCDC_REG & LCDCF_BG9C00) ? 0x98u : 0x9Cu;
        mj_next = 0;
        mj_part = 0;
        mj_row_pending = 0xFF;
    } else if (!needed && !mirror_portal_ahead()) {
        mj_active = 0;   // the portal was missed
        fade_view_again();
        return;
    }
    uint16_t col0 = RING_COL0(px);
    uint16_t end = col0 + 16u;
    if (end > level_map_w) end = level_map_w;
    if (mj_next < col0) { mj_next = col0; mj_active = 1; mj_part = 0; }
    uint8_t limit = bm_mixed ? MJ_LY_LIMIT_MIXED : MJ_LY_LIMIT;
    uint8_t part_limit = bm_mixed ? MJ_LY_PART_MIXED : MJ_LY_PART;
    uint8_t write_limit = MJ_LY_WRITE;
    // The player is through the portal and still sees the old view: finishing comes first (a step
    // that runs into VBlank costs a frame, the wrong view lasted ten in a busy part of a level)
    if (needed) limit = part_limit = write_limit = MJ_LY_RUSH;
    // the view fully closed (only the sky and the HUD on screen): parts a little later still
    if (mirror_fx_state == MIRROR_FX_CLOSED) part_limit = MJ_LY_CLOSED;
    while (bg_vbl_frames == mj_frame) {
        if (mj_active == 2) {
            if (mj_row_pending == 0xFF) {
                if (LY_REG >= write_limit) break;
                mj_write_column(mj_next, mj_target, mj_map_hi);
                mj_next++;
            }
            mj_active = 1;
        } else if (mj_row_pending != 0xFF) {
            if (LY_REG >= limit) break;
            mj_build_row(mj_row_pending, mj_part, mj_next ? mj_next - 1u : 0, level_map, level_map_w, level_map_bank, mj_target, mj_map_hi);
            if (++mj_part == 4u) {
                mj_part = 0;
                mj_row_pending = 0xFF;
            }
        } else if (mj_next < end) {
            if (LY_REG >= part_limit) break;
            if (!mj_prepare_column(mj_next, level_map, level_map_bank, mj_target, mj_part)) break;
            if (++mj_part == MJ_PARTS) {
                mj_part = 0;
                mj_active = 2;
            }
        } else {
            break;
        }
    }
}

// The other map holds the window of camera column px and no row is missing
static uint8_t mirror_job_ready(uint16_t px) {
    uint16_t end = RING_COL0(px) + 16u;
    if (end > level_map_w) end = level_map_w;
    return mj_active && mj_row_pending == 0xFF && mj_next >= end;
}

// Show the other map from the next VBlank on, and stream in the new orientation
static void mirror_switch(uint16_t px) {
    view_rev = mj_target;
    // The parallax goes on from where it is on screen at the switch: the strip offset shown is
    // SCX - phase (the curtain stopped the phase uploads, so the sky moved with the old map), and
    // the new view's phase (scroll -/+ bg_drift_px, below) puts the strip there again
    {
        uint8_t shown = (uint8_t)(bg_scx - bg_gdma_shown);
        bg_drift_px = view_rev ? (uint8_t)-shown : shown;
    }
    mj_active = 0;
    mj_wait = 0;
    loaded_r = RING_COL0(px) + 15u;
    stream_jobs_reset();
    fade_view_again();   // the other map's fading cells were built full
    bg_lcdc_map = (mj_map_hi == 0x9Cu) ? LCDCF_BG9C00 : LCDCF_BG9800;
    mirror_fx_open();
}

// Mirror portal: reload the (mirrored) tileset and redraw the visible columns. portal: a mirror
// portal (the camera where it was), not a checkpoint (the camera moved back: the stream restarts)
static void mirror_reload(uint8_t idx, uint8_t enable_display, uint8_t portal) {
    stream_jobs_reset();
    // Interrupts off while it waits: display_off() polls LY for line 145..153, and on DMG in a busy
    // level (Clubstep) the VBlank handler plus the music timer ran past line 153 every frame, so it
    // never saw it: the game hung on practice respawns with the screen on (reload_level_state does
    // the same)
    disable_interrupts();
    DISPLAY_OFF;
    enable_interrupts();
    bg_map_reset();
    view_rev = player.reversed;
    PROF_MARK(14);   // mirror: tileset

    if (mt_cgb_flip && portal) {
        // CGB flip mode: the tiles in VRAM stay as they are (the X flip attribute mirrors them),
        // and so do the stream and its tables. Reloading the sheet wiped the streamed tiles and
        // the stream replayed from column 0: a second or more with the screen off in a level
        // that streams as it plays
        saw_set_reversed(player.reversed);
    } else {
        const uint8_t* target_tiles = player.reversed ? l->tiles_rev : level_tiles;
        load_level_bg_sheet(idx, player.reversed, target_tiles, level_tile_count, level_tiles_bank);
        PROF_MARK(15);   // mirror: level tiles
        apply_level_bg_tiles(idx, player.reversed);
        if (!setting_show_bg_enabled) {
            set_bkg_data(12, 1, blank_bg_tile);
        }
    }
    PROF_MARK(16);   // mirror: columns

    int32_t col_start = (int32_t)(cam_px >> 4) - 4;
    if (col_start < 0) col_start = 0;
    for (uint8_t i = 0; i < 16; i++) {
        uint16_t curr_col = (uint16_t)(col_start + i);
        if (curr_col < level_map_w) {
            uint8_t vram_slot = (uint8_t)(curr_col & 15);
            if (player.reversed) vram_slot = (uint8_t)(-(int8_t)vram_slot & 15);
            prepare_mt_column(curr_col, level_map, level_map_bank, player.reversed);
            PROF_MARK(19);   // mirror: column flush
            flush_mt_column(vram_slot);
            PROF_MARK(16);
        }
    }

    PROF_MARK(17);   // mirror: sprite tiles
    // The tileset reload overwrote sprite tiles 128..159 (shared VRAM); no other sprite changes
    reload_bg_shared_sprite_tiles();
    PROF_MARK(18);   // mirror: rest

    uint16_t init_scroll_px = player.reversed
        ? (uint16_t)(-(int16_t)cam_px - MIRROR_PLAYER_SCREEN_X)
        : ((cam_px > PLAYER_SCREEN_X) ? (cam_px - PLAYER_SCREEN_X) : 0);
    move_bkg((uint8_t)init_scroll_px, (uint8_t)cam_py);

    if (enable_display) {
        SHOW_BKG;
        SHOW_SPRITES;
        SPRITES_8x16;
        DISPLAY_ON;
    }

    loaded_r = (uint16_t)(col_start + 15);
    col_job_col = loaded_r;
    fade_view_again();   // the redraw drew the fading cells full
}

// DMG mirror portal, right after VBlank (so turning the display off does not wait): the
// mirrored sheet, and the map mirrored in place (see bg_map_reflect) instead of rebuilt. The
// ring holds the same columns either way; a column or row job still in progress was writing the
// other orientation, so it starts again.
static void mirror_reflect(uint8_t idx) {
    // Still in VBlank: switch the LCD off now. display_off() waits for the start of a VBlank,
    // which here would be the next one (a whole frame). Outside VBlank (a late frame) it is the
    // safe way: turning a DMG LCD off while it draws can damage it.
    disable_interrupts();
    if (LY_REG >= 144u && LY_REG <= 152u) LCDC_REG &= (uint8_t)~LCDCF_ON;
    enable_interrupts();
    DISPLAY_OFF;   // returns at once when it is off
    PROF_MARK(14);   // mirror: tileset
    // Every background tile mirrored where it is (reloading the sheet and the level's streamed
    // tiles took 5 to 25 frames, more the further the level went)
    (void)idx;
    bg_stream_mirror(player.reversed);
    saw_set_reversed(player.reversed);
    PROF_MARK(16);   // mirror: columns (map mirrored in place)
    bg_map_reflect();
    PROF_MARK(17);   // mirror: sprite tiles
    // coins (sprite tiles 144..159, shared with the background)
    reload_bg_shared_sprite_tiles();
    PROF_MARK(18);   // mirror: rest
    view_rev = player.reversed;
    // A column or row job in progress was writing the other orientation: finish it now, whole
    // (restarting it would delay it and the columns waiting behind it)
    bg_cj_pending = bg_rj_pending = 0;
    col_job_issued = row0_job_issued = 0;
    if (col_job_step < COL_JOB_STEPS) {
        col_job_slot = (uint8_t)(col_job_col & 15);
        if (view_rev) col_job_slot = (uint8_t)(-(int8_t)col_job_slot & 15);
        prepare_mt_column(col_job_col, level_map, level_map_bank, view_rev);
        flush_mt_column(col_job_slot);
        col_job_step = COL_JOB_STEPS;
    }
    if (row0_job_pos < 16) {
        flush_row_slots(0, BG_RJ_SLOTS, row_job_row, loaded_r, level_map, level_map_w, level_map_bank, view_rev);
        flush_row_slots(BG_RJ_SLOTS, BG_RJ_SLOTS, row_job_row, loaded_r, level_map, level_map_w, level_map_bank, view_rev);
        row0_job_pos = 16;
    }
    uint16_t scroll_px = view_rev
        ? (uint16_t)(-(int16_t)cam_px - MIRROR_PLAYER_SCREEN_X)
        : ((cam_px > PLAYER_SCREEN_X) ? (cam_px - PLAYER_SCREEN_X) : 0);
    move_bkg((uint8_t)scroll_px, (uint8_t)cam_py);
    fade_view_again();   // the map moved: fading cells are drawn full
    SHOW_BKG;
    SHOW_SPRITES;
    SPRITES_8x16;
    DISPLAY_ON;
}

static void practice_respawn(uint8_t idx) {
    uint8_t apply_idx;
    PracticeCheckpoint *cp = &practice_checkpoints[practice_cp_count - 1];

    cam_px = cp->cam_px;
    cam_py = cp->cam_py;
    cam_portal_y = cp->cam_portal_y;
    scroll_acc = cp->scroll_acc;
    bg_drift_px = cp->bg_drift_px;
    target_bg_idx = cp->target_bg_idx;
    if (_cpu != CGB_TYPE) famidash_fade_left = 0;   // (CGB: famidash_bg_set_now below)
    last_cp_cam_px = cp->cam_px;

    player = cp->player;
    player.dead = 0;

    mt_band = band_for_cam(cam_py, BAND_MAX);
    band_cam_row = 0xFF;

    mirror_reload(idx, 0, 0);
    look_new();

    uint16_t scroll_px = player.reversed
        ? (uint16_t)(-(int16_t)cam_px - MIRROR_PLAYER_SCREEN_X)
        : ((cam_px > PLAYER_SCREEN_X) ? (cam_px - PLAYER_SCREEN_X) : 0);

    if (_cpu == CGB_TYPE) {
        uint8_t cur_bg_phase = player.reversed
            ? (uint8_t)(scroll_px + bg_drift_px) & 63u
            : (uint8_t)(scroll_px - bg_drift_px) & 63u;
        if (setting_show_bg_enabled) set_bg_parallax_phase(cur_bg_phase);
        else blank_parallax_vram();
        last_bg_phase = cur_bg_phase;
        load_menu_ground_tiles();
        flush_ground_row();
        famidash_bg_set_now(cp->bg_palettes);
        set_bkg_palette(0, 8, shadow_bkg_palettes);
        fade_set_sprite_palette(0, 8, gbc_sprite_palettes);
        look_palette();
    } else {
        apply_idx = target_bg_idx;
        if (reduce_flash && (apply_idx == 1 || apply_idx == 2)) apply_idx = 0;
        BGP_REG = bg_pals[apply_idx];
        OBP0_REG = (apply_idx == 3) ? DMG_OBP_ON_BLACK : BGP_REG;
        OBP1_REG = dmg_player_obp(apply_idx);
        DMG_LOOK_SYNC();
        sgb_set_sky((uint8_t)cp->bg_palettes[0]);   // (DMG leaves the CGB palette copy unused: the sky id)
        sgb_flush();
    }

    load_gameplay_sprite_tiles();
    reapply_shared_slots(idx, 0);   // DMG: saw tiles in sprite tiles it overwrote
    cube_icon_reset();
    load_checkpoint_tiles();
    debug_load_hud_tiles();
    percent_hud_load_tiles();

    sp_cache_reset(&active_sp, &sp_stream_idx);
    sp_cache_fill(l, cam_px, &sp_stream_idx);
    sp_cache_col = 0xFFFF;
    sp_fill_pending = 0;
    cached_collision_col = 0xFFFF;
    previous_oam_index = MAX_HARDWARE_SPRITES;

    percent_hud_reset(max_scroll_px);
    percent_hud_update(cam_px);
    attempt_text_start(_cpu == CGB_TYPE || player.mode != MODE_SHIP, scroll_px, cam_py);

    SHOW_BKG;
    SHOW_SPRITES;
    SPRITES_8x16;
    DISPLAY_ON;

    // Like a normal restart: a held jump acts right away (prev_joy only keeps B/SELECT
    // from placing or removing a checkpoint on the first frame)
    prev_joy = level_joypad();
    player.last_joy = 0;
    pause_suppress_jump = 0;
}

static void handle_death(uint8_t idx, uint8_t sprite_x_final, int16_t final_py, uint16_t scroll_px) {
    music_gate_off();   // the music runs freely until the loop starts again (practice: it keeps playing)
    mirror_fx_cancel();
    uint8_t removes = death_show(idx, sprite_x_final, (uint8_t)final_py, (uint8_t)scroll_px, practice_mode);
    while (removes > 0) {
        practice_remove_checkpoint();
        removes--;
    }
    if (practice_mode && practice_has_checkpoint()) {
        practice_respawn(idx);
    } else {
        reload_level_state(idx);
    }
}

static void update_camera_y(void) {
    uint16_t wy = PLAYER_WORLD_Y();
    uint16_t t;

    if (player.mode == MODE_CUBE) {
        // Cube: the dead zone camera with slight easing (softens the edge transitions)
        // CUBE CAM B / C: the zones 40 px apart around the centre, and the follow speed grows
        // with the player's distance past the zone (gentle just past it, fast far past it)
        uint8_t nc = setting_cube_cam;
        int16_t py = (int16_t)wy - (int16_t)cam_py;
        int16_t c;
        if (py < (nc ? CAM_Y_NEW_TOP_ZONE : CAM_Y_TOP_ZONE)) c = (int16_t)wy - (nc ? CAM_Y_NEW_TOP_ZONE : CAM_Y_TOP_ZONE);
        else if (py > (nc ? CAM_Y_NEW_BOTTOM_ZONE : CAM_Y_BOTTOM_ZONE)) c = (int16_t)wy - (nc ? CAM_Y_NEW_BOTTOM_ZONE : CAM_Y_BOTTOM_ZONE);
        else return;
        if (c < (int16_t)level_top_px) c = (int16_t)level_top_px;
        if ((uint16_t)c > cam_py_max) c = (int16_t)cam_py_max;

        uint16_t target = (uint16_t)c;
        if (target != cam_py) {
            uint8_t up = (target < cam_py);
            uint16_t d = up ? (cam_py - target) : (target - cam_py);
            uint8_t step;
            if (nc) {
                step = cam_y_ease_step[nc - 1u][(d >= 32u) ? 8u : (uint8_t)(d >> 2)];
            } else {
                step = (d >= 16u) ? CAM_Y_MAX_STEP : (uint8_t)(d >> 1);
                if (!step) step = 1;
            }
            if (up) cam_py -= step;
            else cam_py += step;
        }
        if (cam_py > wy) cam_py = wy;
        if (cam_py + (CAM_VIEW_H - 16u) < wy) cam_py = wy - (CAM_VIEW_H - 16u);
        // the level's bounds last: a mini cube on the floor is 5 px lower than a cube, and the
        // rule above pushed the camera 5 px past the floor every time it landed (it bounced,
        // and the rows below the level showed)
        if (cam_py < level_top_px) cam_py = level_top_px;
        if (cam_py > cam_py_max) cam_py = cam_py_max;
        return;
    }

    // the UFO flies in the same corridors as the ship: the ship's camera
    uint8_t ship_cam = (player.mode == MODE_SHIP || player.mode == MODE_UFO);
    if (ship_cam && setting_old_ship_cam) {
        // Ship / UFO with SHIP CAM: OLD: the original dead zone camera that snaps directly
        int16_t py = (int16_t)wy - (int16_t)cam_py;
        int16_t c;
        if (py < CAM_Y_TOP_ZONE) c = (int16_t)wy - CAM_Y_TOP_ZONE;
        else if (py > CAM_Y_BOTTOM_ZONE) c = (int16_t)wy - CAM_Y_BOTTOM_ZONE;
        else return;
        if (c < (int16_t)level_top_px) c = (int16_t)level_top_px;
        if ((uint16_t)c > cam_py_max) c = (int16_t)cam_py_max;
        cam_py = (uint16_t)c;
        return;
    }

    if (ship_cam) {
        // the corridor: its centre on the portal's (48px tall), rounded down to the block grid
        uint16_t top = (cam_portal_y > 40u) ? ((cam_portal_y - 40u) & 0xFFF0u) : 0;
        uint16_t ground = level_map_h << 4;
        if (top + CAM_SHIP_H > ground) top = ground - CAM_SHIP_H;
        uint16_t d = (wy > top) ? (wy - top) : 0;   // 0 .. 144: the ship at the top .. bottom
        if (d > CAM_VIEW_H) d = CAM_VIEW_H;
        // top - margin .. top + 16 + margin: 32 px of sliding over 144 (d * 2 / 9, which is
        // d * 57 / 256 for every d up to 144: SDCC's division loop took ~1k cycles a frame)
        t = top + (uint8_t)(((d << 6) - (d << 3) + d) >> 8);
        t = (t > CAM_SHIP_MARGIN) ? (t - CAM_SHIP_MARGIN) : 0;
    } else {
        t = (cam_portal_y > CAM_VIEW_H / 2u - 24u) ? (cam_portal_y - (CAM_VIEW_H / 2u - 24u)) : 0;
    }
    // the player on screen whatever happens (outside the corridor, or the portal far away)
    if (t > wy) t = wy;
    if (t + (CAM_VIEW_H - 16u) < wy) t = wy - (CAM_VIEW_H - 16u);
    if (t < level_top_px) t = level_top_px;
    if (t > cam_py_max) t = cam_py_max;

    if (t > cam_py) {
        uint16_t step = (t - cam_py) >> 2;
        if (!step) step = 1;
        else if (step > CAM_Y_MAX_STEP) step = CAM_Y_MAX_STEP;
        cam_py += step;
    } else if (t < cam_py) {
        uint16_t step = (cam_py - t) >> 2;
        if (!step) step = 1;
        else if (step > CAM_Y_MAX_STEP) step = CAM_Y_MAX_STEP;
        cam_py -= step;
    }
}

void play_level(uint8_t idx) BANKED {
    l = game_levels[idx];
    level_tiles = l->tiles;
    level_map = l->map;
    level_tile_count = l->tile_count;
    level_map_w = l->map_width;
    level_map_h = l->map_height;
    level_tiles_bank = BANK(chr_gb);
    level_map_bank = l->map_bank;

    cam_px = 0;
    // CGB shows the ground strip (16px) below the map, DMG ends at the map's last row
    if (_cpu == CGB_TYPE) {
        cam_py = MAP_Y0 + 128u;
        cam_py_max = (level_map_h << 4) - 128u;
    } else {
        cam_py = MAP_Y0 + 112u;
        cam_py_max = (level_map_h << 4) - 144u;
    }
    // two steps: SDCC compiled (uint16_t)l->map_top << 4 with the high byte cleared (fine while
    // map_top < 16; a 27-row level in a 64-row map has map_top 37)
    level_top_px = l->map_top;
    level_top_px <<= 4;
    mt_band = band_for_cam(cam_py, BAND_MAX);
    loaded_r = BKG_MT_W - 1;
    stream_jobs_reset();
    broken_reset();
    max_scroll_px = ((level_map_w - VIEW_MT_W) << 4);

    reduce_flash = (setting_dmg_gradient || sgb_present) ? 0 : 1;   // (SGB: no gradient, it would leave theme 1)
    target_bg_idx = dmg_start_bg_idx();
    if (_cpu != CGB_TYPE) famidash_fade_left = 0;   // no DMG theme step left over
    level_max_fall_7 = game_levels[idx]->max_fall_7;
    player_init(&player, 0, 240);
    player.y_base = Y_BASE_MAX;

    look_new();
    sgb_border_show(idx);   // (through the screen: before its tiles)
    DISPLAY_OFF;
    bg_map_reset();
    view_rev = 0;
    bg_level_set_flip_mode(idx);
    // only a level with mirror portals: the others skip the per-frame lookup ahead
    seamless = mt_cgb_flip && (sp_object_ahead(l->sp_bank, l->sp_list, 0, 0xFFFEu, OBJ_MIRROR_PORTAL) ||
                               sp_object_ahead(l->sp_bank, l->sp_list, 0, 0xFFFEu, OBJ_MIRROR_EXIT));
#ifdef DEBUG_NO_SEAMLESS
    seamless = 0;   // test builds: CGB mirror portals through mirror_reload
#endif
    load_level_bg_sheet(idx, 0, level_tiles, level_tile_count, level_tiles_bank);
    apply_level_bg_tiles(idx, 0);
    if (!setting_show_bg_enabled) {
        set_bkg_data(12, 1, blank_bg_tile);
    }
    load_gameplay_sprite_tiles();   // sprite_tiles.png
    reapply_shared_slots(idx, 0);   // DMG: saw tiles in sprite tiles it overwrote
    cube_icon_reset();
    debug_load_hud_tiles();
    percent_hud_load_tiles();
    bg_drift_px = 0;
    if (_cpu == CGB_TYPE) {
        if (setting_show_bg_enabled) init_bg_parallax();
        else blank_parallax_vram();
        last_bg_phase = 0;
        load_menu_ground_tiles();
        famidash_reset_bg_palettes(idx);
        fade_set_sprite_palette(0, 8, gbc_sprite_palettes);
        look_palette();
    }
    move_bkg(0, (uint8_t)cam_py);
    fill_scroll_bg(level_map, level_map_w, level_map_bank, 0);

    {
        uint8_t si = dmg_shown_bg_idx(target_bg_idx);
        uint8_t sobp0 = (si == 3) ? DMG_OBP_ON_BLACK : bg_pals[si];
        fade_set_dmg_palettes(bg_pals[si], sobp0, dmg_player_obp(si));
        sgb_set_sky(l->bg_color);
        sgb_flush();
    }
    fade_set_black();
    // nothing left in OAM from the previous screen (the level complete's "100%" faded in with
    // the next attempt): the loop draws this level's sprites
    for (uint8_t i = 0; i < 40; i++) shadow_OAM[i].y = 0;

    SPRITES_8x16;
    SHOW_BKG;
    SHOW_SPRITES;
    DISPLAY_ON;
    enable_interrupts();

    // Wait for the entry sound effect to finish (hiding load time behind SFX)
    while (is_sample_playing()) wait_vbl_done();
    stop_sample();

    NR52_REG = 0x80;
    NR51_REG = 0xFF;
    NR50_REG = 0x77;

    fade_from_black(2);

    if (setting_music_enabled) {
        if (music_play_level_fur(idx)) {
            TAC_REG = 0x04;
            music_ready = 1;
        }
    }

    scroll_acc = 0;
    prev_joy = 0;
    previous_oam_index = MAX_HARDWARE_SPRITES;
    sp_stream_idx = 0;
    sp_cache_col = 0xFFFF;
    sp_fill_pending = 0;
    cached_collision_col = 0xFFFF;
    reduce_flash = (setting_dmg_gradient || sgb_present) ? 0 : 1;   // (SGB: no gradient, it would leave theme 1)
    pause_suppress_jump = 0;
    end_anim_state = END_ANIM_INACTIVE;
    end_anim_frame = 0;
    end_shake_timer = 0;
    end_trigger_requested = 0;
    sp_cache_reset(&active_sp, &sp_stream_idx);
    practice_mode = 0;
    lc_pending = 0;
    practice_clear_checkpoints();
    coins_reset();
    coins_saved = saved_level_coins(level_save_slot[idx]);
    percent_hud_reset(max_scroll_px);
    attempt_count = 0;
    attempt_text_start(1, 0, cam_py);
    bg_parallax_isr_start();
    // 30 FPS (DMG setting): two logic steps, then one picture over two VBlanks. The time of both
    // frames is shared, so a heavy picture no longer drops a frame.
    uint8_t fps30 = (setting_dmg_30fps && _cpu != CGB_TYPE && !sgb_present) ? 1u : 0u;
    uint8_t fps_half = 0, fps_base = 0;
    uint8_t dmg_pal_idx = 0xFF;   // the theme the GB's palettes were last sent for
    while (1) {
        PROF_MARK(1);   // input, scrolling, object cache
        // one frame of music time per iteration: a dropped frame holds the music back too
        if (music_gate) music_grant();
        else music_gate_on();
        mj_frame = bg_vbl_frames;
#if defined(DEBUG_PROFILE) && !defined(PROF_NO_MARKS)
        gpcamx = cam_px;
        gpcamy = cam_py;
        gpplayy = PLAYER_WORLD_Y();
        gpstate = (uint8_t)(player.mode | (player.mini << 4) | (player.gravity_flipped << 5) | (player.dead << 7));
#endif
        uint8_t joy = level_joypad();

        if (pause_suppress_jump) {
            if (!(joy & J_A)) {
                pause_suppress_jump = 0;
            } else {
                joy &= ~J_A;
            }
        }

        // Pause game on Start press
        if (!player.dead && end_anim_state == END_ANIM_INACTIVE && !mirror_fx_state && (joy & J_START) && !(prev_joy & J_START)) {
            if (pause_menu(idx)) break;
            continue;
        }

        if (player.level_complete) {
            level_complete_record(idx);
            break;
        }

        if (practice_mode) {
            if ((joy & J_B) && !(prev_joy & J_B)) {
                practice_add_checkpoint();
            }
            if (((joy & J_SELECT) && !(prev_joy & J_SELECT)) ||
                ((joy & J_DOWN) && !(prev_joy & J_DOWN))) {
                practice_remove_checkpoint();
            }

            if (setting_auto_checkpoints && !player.dead && end_anim_state == END_ANIM_INACTIVE && !player.level_complete) {
                if (cam_px > last_cp_cam_px + 140) {
                    if (player.mode == MODE_SHIP) {
                        practice_add_checkpoint();
                    } else if (player.on_ground) {
                        practice_add_checkpoint();
                    }
                }
            }
        }
        // (DMG gradient: the GRADIENT setting only, no SELECT toggle in levels)
        prev_joy = joy;

        uint16_t px_prev = cam_px >> 4;
        uint8_t needs_render = 0;
        uint16_t need_col = 0;
        uint16_t px_curr = px_prev;

        if (end_anim_state == END_ANIM_INACTIVE && cam_px < max_scroll_px) {
            scroll_acc += SCROLL_SPEED_FP;
            cam_px += scroll_acc >> 8;
            // the camera stops with the end wall's first column at the screen's edge (no more)
            if (cam_px > max_scroll_px) cam_px = max_scroll_px;
            // the parallax drifts against the scrolling: not while the camera is still (level
            // start: the player first runs to PLAYER_SCREEN_X)
            if (view_rev || cam_px > PLAYER_SCREEN_X) bg_drift_px++;
            scroll_acc &= 0xFF;
            px_curr = cam_px >> 4;
            if (px_curr != px_prev) {
                uint16_t need = px_curr + VIEW_MT_W;
                if (need > loaded_r && need < level_map_w) {
                    needs_render = 1;
                    need_col = need;
                }
            }
        }

        player.world_x = cam_px;
        uint16_t sp_col = (cam_px + 8u) >> 4;
        // Object cache: retire behind the camera, then load ahead on the next frame
        // (never both in one frame; at level start / respawn both at once)
        if (sp_fill_pending) {
            sp_cache_fill(l, cam_px, &sp_stream_idx);
            sp_fill_pending = 0;
        } else if (sp_col != sp_cache_col) {
            sp_cache_retire(cam_px);
            if (sp_cache_col == 0xFFFF) sp_cache_fill(l, cam_px, &sp_stream_idx);
            else sp_fill_pending = 1;
            sp_cache_col = sp_col;
        }

        PROF_MARK(2);   // object logic
        // Buffer an airborne press for the orbs (Famidash check_for_cube_data_2_set, before
        // sprite_collide): set here, before the orbs run, an orb that takes this press clears it.
        // Set after them, a press on the frame an orb took (or one taken on the ground) stayed
        // buffered and fired the next orb while held.
        if ((joy & J_A) && !(player.last_joy & J_A) && player.vel_y.w != 0 &&
            player.mode != MODE_UFO && player.mode != MODE_SHIP) {
            player.orb_buffered = 1;
        }
        process_sprite_logic(&active_sp, cam_px, &player, joy, &target_bg_idx);
        if (_cpu != CGB_TYPE && famidash_fade_left) famidash_dmg_band_step(&target_bg_idx);
        PROF_MARK(3);   // collision columns, player physics

        // Where the camera stops, the level ends: every level, with a Level end object or not
        if (cam_px >= max_scroll_px && end_anim_state == END_ANIM_INACTIVE && !player.dead && !end_trigger_requested) {
            end_trigger_requested = 1;
        }
        if (end_trigger_requested && end_anim_state == END_ANIM_INACTIVE) start_end_anim();

        uint8_t mj_switched = 0;
        if (player.reversed != view_rev) {
            if (_cpu != CGB_TYPE) {
                dmg_mirror_due = 1;
            } else if (!seamless || mirror_instant) {
                mirror_reload(idx, 1, 1);
            } else if (mirror_fx_state == MIRROR_FX_CLOSED && mirror_job_ready(px_curr)) {
                mirror_switch(px_curr);
                needs_render = 0;
                mj_switched = 1;
            } else if (++mj_wait > MJ_MAX_WAIT) {
                mirror_reload(idx, 1, 1);
            }
        } else if (MIRROR_FX_CLOSES()) {
            mirror_reload(idx, 1, 1);   // back through a portal while the view closed
        }

        // Move the collision window when the player nears its top or bottom
        {
            uint8_t ly = player.world_y.b.h;
            if (ly < 48u && player.y_base > level_top_px) {
                uint8_t d = (player.y_base - level_top_px > 128u) ? 128u : (uint8_t)(player.y_base - level_top_px);
                player.y_base -= d;
                player.world_y.b.h = (uint8_t)(ly + d);
                cached_collision_col = 0xFFFF;
            } else if (ly >= 208u && player.y_base < Y_BASE_MAX) {
                uint8_t d = (Y_BASE_MAX - player.y_base > 128u) ? 128u : (uint8_t)(Y_BASE_MAX - player.y_base);
                player.y_base += d;
                player.world_y.b.h = (uint8_t)(ly - d);
                cached_collision_col = 0xFFFF;
            }
        }
        if (px_curr != cached_collision_col) {
            player_columns_load(px_curr);
            cached_collision_col = px_curr;
        }

        if (end_anim_state == END_ANIM_INACTIVE) {
            died = player_update(&player, joy, collision_columns, 16);
#if defined(DEBUG_PROFILE) && !defined(PROF_NO_MARKS)
            if (died) gpdeaths++;
#endif
#if ENABLE_DEBUG_MODE
            if (debug_mode) { died = 0; player.dead = 0; } // noclip: hazards and walls can't kill
#ifdef DEBUG_GODMODE
            died = 0; player.dead = 0;
#endif
#endif
        } else {
            died = 0;
        }

        PROF_MARK(4);   // camera, end animation
        if (end_anim_state == END_ANIM_INACTIVE) {
            if (!died) update_camera_y();
        } else {
            cam_py = locked_cam_py;
        }

        uint16_t scroll_px;
        uint8_t sprite_x_final;
        int16_t final_py;

        if (end_anim_state == END_ANIM_INACTIVE) {
            if (view_rev) {
                // Mirror Mode: SCX decreases as progress advances
                scroll_px = (uint16_t)(-(int16_t)cam_px - MIRROR_PLAYER_SCREEN_X);
                sprite_x_final = MIRROR_PLAYER_SCREEN_X; // Mirrored player position (112)
            } else {
                scroll_px = (cam_px > PLAYER_SCREEN_X) ? (cam_px - PLAYER_SCREEN_X) : 0;
                sprite_x_final = (cam_px < PLAYER_SCREEN_X) ? (uint8_t)cam_px : PLAYER_SCREEN_X;
            }
            final_py = (int16_t)PLAYER_WORLD_Y() + player_draw_dy - (int16_t)cam_py;
            if (final_py < 0) final_py = 0;
            else if (final_py > 144) final_py = 144;
        } else if (end_anim_state == END_ANIM_PULL) {
            scroll_px = locked_scroll_px;
            // At the wall the player's image is cut for one place: the pull goes on once the image cut
            // for the next frame is in VRAM (asked for a frame ahead, player_frame_show)
            uint8_t f = (uint8_t)(end_anim_frame + 1u);
            uint8_t cov = end_ncov;
            if (cov != END_PULL_CUT || (cube_req != 0xFF && !bg_cube_pending && cube_req_cut == f)) {
                end_anim_frame = f;
                end_cov = cov;
                end_x = end_nx;
                end_y = end_ny;
                end_pull_next((uint8_t)(f + 1u));
                end_next_cut = (end_ncov == END_PULL_CUT) ? (uint8_t)(f + 1u) : 0;
                // the spin goes on as in the level (player.c): counted up in mirror mode too, cube_turn
                // turns it round (counted down, its half steps went the other way: 3 on, 1 back). Not for
                // a mini image at the wall: it is drawn flipped by the step, the cut one is a frame older
                if (!player.mini || cov != END_PULL_CUT) player.anim_timer += 10;
                if (player.anim_timer >= 21) {
                    player.anim_timer -= 21;
                    player.anim_frame++;
                    if (player.anim_frame >= 24) player.anim_frame = 0;
                }
            }
            sprite_x_final = end_x;
            final_py = end_y;

            if (end_anim_frame >= END_PULL_FRAMES) {
                end_anim_state = END_ANIM_SHAKE;
                end_shake_timer = LEVEL_END_SHAKE_FRAMES;
                // the shake moves the view down up to 2 px: ground below the ground rows too
                ground_below_fill((uint8_t)cam_py);
                play_sample_with_music(BANK_LEVEL_COMPLETE_SFX, level_complete_sfx_data, LEVEL_COMPLETE_SFX_LEN);
            }
        } else {
            // END_ANIM_SHAKE
            scroll_px = locked_scroll_px;
            sprite_x_final = 0;
            final_py = 0;
            end_cov = END_PULL_GONE;
        }

        PROF_MARK(5);   // player sprite
        uint8_t fps_present = 1;
        if (fps30) {
            if (!fps_half && end_anim_state == END_ANIM_INACTIVE && !died && !player.level_complete) {
                // the first step: logic only, no picture and no wait
                fps_half = 1;
                fps_base = mj_frame;
                fps_present = 0;
                goto fps_no_draw;
            }
            fps_half = 0;
            // The picture is drawn after the first VBlank and shown at the second, like a normal
            // frame: that VBlank also swaps the player's tile buffers, which the drawing reads
            while (bg_vbl_frames == fps_base) { }
            mj_frame = bg_vbl_frames;
        }
        // Player sprite
        percent_hud_update(cam_px);
        uint8_t oam_index = PERCENT_HUD_OAM;   // slots 0..3: % display
        // CGB: slots before the player in OAM (drawn over it) for the front half of the portal
        // it is in, which draw_sprites fills, so the player passes through the ring. Not while
        // the level end shakes the level sprites (those are drawn with the shake offset).
        if (_cpu == CGB_TYPE && end_anim_state != END_ANIM_SHAKE && sp_front_want) {
            sp_front_slot = oam_index;
            oam_index += PORTAL_FRONT_SLOTS;
        }

        // Gravity portal / blue orb / mirror portal: the cube spins the other way from now on
        // (cube_turn). Count the step so the picture on screen stays exactly as it is: the step
        // becomes minus the step when the spin direction changes (half steps, 48 per turn).
        {
            uint8_t mir = CUBE_MIRROR();
            if (mir != cube_mirror) {
                uint8_t s0 = cube_step();
                uint8_t rev0 = (cube_mirror == 1u || cube_mirror == 2u), rev1 = (mir == 1u || mir == 2u);
                uint8_t s1 = (rev0 != rev1 && s0) ? (uint8_t)(48u - s0) : s0;
                player.anim_frame = (uint8_t)(s1 >> 1);   // the half step bit is kept (parity)
                // the ship's tilt is counted toward the rest surface: drawn flipped upside down
                // from now on, the same tilt on screen is the mirrored one
                if ((mir ^ cube_mirror) & 1u) ship_tilt = (uint8_t)(SHIP_FRAME_COUNT - 1u - ship_tilt);
                cube_mirror = mir;
            }
        }

        uint8_t pl_shown = (end_anim_state == END_ANIM_INACTIVE || end_cov != END_PULL_GONE);
        if (pl_shown && player.mini) {
            // Mini size: one 8x16 sprite, image in its top half, drawn at box top - 1
            // like Famidash (x .. x+7, y+3 .. y+10). Cube, ship, ball, UFO: their turned images
            // (mini_cube_frames.png, mini_frames.png) streamed like the big player's into the
            // buffer (its tiles are free while mini); until the first one is copied, the level
            // image in VRAM (the cube: its icon upright).
            // ship image (0 steep down .. 30 steep up) -> mini image (30, 15, 0, -15, -30 degrees)
            static const uint8_t mini_ship_img[SHIP_FRAME_COUNT] = {
                0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 2, 2, 2, 2, 2, 3, 3, 3, 3, 3, 4, 4, 4, 4, 4, 4, 4, 4 };
            uint8_t tile, prop = S_PALETTE;   // DMG: OBP1, the player's palette
            uint8_t mirrored = 1;             // drawn flipped with the gravity / mirror mode
            if (player.mode == MODE_CUBE) {
                // like the big cube: never mirrored (cube_turn), 24 steps of 15 degrees a turn
                mirrored = 0;
                uint8_t show = player_frame_show((uint8_t)(PL_MINI_CUBE + (cube_turn(cube_step()) >> 1)));
                if (show >= PL_MINI_CUBE) {
                    tile = (uint8_t)(cube_front << 2);
                    if (show >= PL_MINI_CUBE + MINI_CUBE_FRAMES) prop ^= S_FLIPX | S_FLIPY;
                } else {
                    tile = MINI_PLAYER_TILE_BASE;
                }
            } else {
                uint8_t first, n, want;
                if (player.mode == MODE_SHIP) {
                    if (end_anim_state == END_ANIM_PULL) {   // the spin into the end wall
                        first = (uint8_t)(PL_MINI_SPIN - PL_MINI); n = 2u * 6u;
                        want = (uint8_t)(PL_MINI_SPIN + (player.anim_frame >> 1));
                    } else {
                        ship_tilt_update();
                        first = MINI_SHIP_FIRST; n = MINI_SHIP_FRAMES;
                        want = (uint8_t)(PL_MINI + MINI_SHIP_FIRST + mini_ship_img[ship_tilt]);
                    }
                    tile = MINI_PLAYER_TILE_BASE + 6;
                } else if (player.mode == MODE_UFO) {
                    // like the big UFO: 15, 8 degrees nose down, level; nose up: those mirrored
                    ufo_tilt_update();
                    first = MINI_UFO_FIRST; n = MINI_UFO_FRAMES;
                    uint8_t d = (ufo_tilt > UFO_FRAME_LEVEL) ? (uint8_t)(ufo_tilt - UFO_FRAME_LEVEL)
                                                             : (uint8_t)(UFO_FRAME_LEVEL - ufo_tilt);
                    want = (uint8_t)(PL_MINI + MINI_UFO_FIRST + d);
                    tile = MINI_UFO_TILE;
                } else {
                    // like the big ball: never mirrored, it rolls the other way on the ceiling;
                    // 16 images a turn (a step of 22.5 degrees is 3 half steps)
                    mirrored = 0;
                    first = MINI_BALL_FIRST; n = MINI_BALL_FRAMES;
                    uint8_t k = 0, st = cube_turn(ball_step());
                    while (st >= 3u) { st -= 3u; k++; }   // (/ 3: ~5 lines)
                    if (k >= MINI_BALL_FRAMES) { k -= MINI_BALL_FRAMES; prop ^= S_FLIPX | S_FLIPY; }
                    want = (uint8_t)(PL_MINI + MINI_BALL_FIRST + k);
                    tile = MINI_PLAYER_TILE_BASE + 8;
                }
                uint8_t show = player_frame_show(want);
                uint8_t k = (uint8_t)(show - PL_MINI - first);
                // (the ship's spin starts: its tilted image may still be the one shown)
                if (end_anim_state == END_ANIM_PULL && player.mode == MODE_SHIP && show < PL_MINI_SPIN) k = (uint8_t)(show - PL_MINI - MINI_SHIP_FIRST);
                if (show >= PL_MINI && k < n) {
                    tile = (uint8_t)(cube_front << 2);
                    if (player.mode == MODE_UFO && ufo_tilt > UFO_FRAME_LEVEL) prop ^= S_FLIPX;
                    if (show >= PL_MINI_SPIN && spin_half(show)) prop ^= S_FLIPX | S_FLIPY;
                    // still the image from before a flip of the drawing (copied a frame late):
                    // undo that flip, like the big ship's
                    if (mirrored) {
                        uint8_t undo = (uint8_t)(cube_img_mir ^ cube_mirror);
                        if (undo & 1u) prop ^= S_FLIPY;
                        if (undo & 2u) prop ^= S_FLIPX;
                    }
                } else {
                    prop &= (uint8_t)~(S_FLIPX | S_FLIPY);   // the level image in VRAM
                }
            }
            if (mirrored) {
                if (player.gravity_flipped) prop ^= S_FLIPY;
                if (view_rev) prop ^= S_FLIPX;
            }
            uint8_t oy = (uint8_t)(final_py + 16 + 3);
            if (prop & S_FLIPY) oy -= 8;   // the image in the bottom half
            uint8_t ox = (uint8_t)(sprite_x_final + 8);
            if (view_rev) ox += 8;
            shadow_OAM[oam_index].y = oy;
            shadow_OAM[oam_index].x = ox;
            shadow_OAM[oam_index].tile = tile;
            shadow_OAM[oam_index].prop = prop;
            oam_index++;
        } else if (pl_shown) {
            if (player.mode == MODE_SHIP || player.mode == MODE_UFO) {
                // the ship, or Famidash's UFO (1 px above the cube's place, like Famidash's UFO_0):
                // tilted images, upside down when the gravity is flipped, mirrored in mirror mode
                uint8_t id;
                if (player.mode == MODE_SHIP) {
                    if (end_anim_state == END_ANIM_PULL) id = (uint8_t)(PL_SHIP_SPIN + player.anim_frame);   // into the end wall
                    else { ship_tilt_update(); id = (uint8_t)(PL_SHIP + ship_tilt); }
                }
                else { ufo_tilt_update(); id = (uint8_t)(PL_UFO + ufo_tilt); }
                const metasprite_t *ship_ms = player_frame_metasprite(id);
                if (player.gravity_flipped) {
                    if (view_rev) oam_index += move_metasprite_hvflip(ship_ms, 0, oam_index, sprite_x_final + 24, final_py + 30);
                    else oam_index += move_metasprite_hflip(ship_ms, 0, oam_index, sprite_x_final + 8, final_py + 30);
                } else {
                    if (view_rev) oam_index += move_metasprite_vflip(ship_ms, 0, oam_index, sprite_x_final + 24, final_py + 16);
                    else oam_index += move_metasprite(ship_ms, 0, oam_index, sprite_x_final + 8, final_py + 16);
                }
            } else if (player.mode == MODE_BALL) {
                // like the cube: never mirrored, it rolls the other way on the ceiling
                player_frame_metasprite(player_frame_id());
                oam_index += player_ms_put(oam_index, (uint8_t)(sprite_x_final + 8), (uint8_t)(final_py + 16));
            } else {
                // never mirrored (cube_turn); in mirror mode 2 px further right, where the mirrored
                // drawing had it (the image's 1 px left offset mirrored)
                player_frame_metasprite(player_frame_id());
                oam_index += player_ms_put(oam_index, (uint8_t)(sprite_x_final + (view_rev ? 10 : 8)), (uint8_t)(final_py + 16));
            }
        }

        int8_t cur_shake_x = 0;
        int8_t cur_shake_y = 0;
        if (end_anim_state == END_ANIM_SHAKE) {
            if (end_shake_timer > 0) {
                end_shake_timer--;
                if (setting_effects_enabled) {
                    uint8_t r = DIV_REG;
                    cur_shake_x = (int8_t)((r % 5) - 2);
                    cur_shake_y = (int8_t)(((r >> 3) % 5) - 2);
                    if (cur_shake_x == 0 && cur_shake_y == 0) {
                        cur_shake_x = (r & 1) ? 1 : -1;
                    }
                }
            } else {
                player.level_complete = 1;
            }
        }

        PROF_MARK(6);   // level sprites
        // Level sprites: drawn as if the player were at PLAYER_SCREEN_X. At the level start the
        // screen stays put until the player gets there (scroll_px 0): the sprites too.
        uint16_t sp_cam_px = (!view_rev && cam_px < PLAYER_SCREEN_X) ? PLAYER_SCREEN_X : cam_px;
        // (a mirror portal's view fully closed hides them all, fade.c cu_clip: the time goes to
        // building the mirrored map, mirror_job)
        if (mirror_fx_state != MIRROR_FX_CLOSED)
        oam_index = draw_sprites(
            &active_sp, (uint16_t)((int16_t)sp_cam_px + cur_shake_x), (uint16_t)((int16_t)cam_py + cur_shake_y),
            view_rev, oam_index
        );
        if (practice_mode) {
            oam_index = practice_draw_checkpoints(oam_index, sp_cam_px, cam_py, view_rev);
        }
        // DMG: the text's glyphs are in the ship's tiles (a ship portal while it is shown)
        if (_cpu != CGB_TYPE && player.mode == MODE_SHIP) attempt_text_hide();
        oam_index = attempt_text_draw(oam_index, scroll_px, cam_py);
        if (cam_px + END_PARTICLES_AHEAD >= max_scroll_px) {
            uint16_t ground = (level_map_h << 4) - cam_py;
            oam_index = end_particles_draw(oam_index, (uint8_t)(max_scroll_px - cam_px),
                                           (uint8_t)((ground > 144u ? 144u : (uint8_t)ground) - cur_shake_y), (uint8_t)cur_shake_x);
        } else {
            end_particle_t = 0;
        }
        // hide what the last frame showed past this frame's sprites, and remember only this
        // frame's (keeping the highest ever cleared up to 40 sprites every frame)
        if (oam_index < previous_oam_index) oam_clear_rest(oam_index);
        previous_oam_index = oam_index;
#if ENABLE_DEBUG_MODE
        if (debug_mode) debug_draw_hud(1, debug_ly, debug_max_ly);
#endif

    fps_no_draw: ;
        PROF_MARK(7);   // column job
        // The frame that switches maps issues no map job: it could reach the VBlank handler
        // before the switch does and land in the map going out.
        if (!mj_switched && !MIRROR_FX_CLOSES()) {
        // VRAM uploads (DMG too): the VBlank handler writes them the moment VBlank starts. Done
        // by this thread after waking up, they could land outside VBlank when the music timer
        // interrupt ran first. A slice the handler has uploaded counts as done.
        if (col_job_issued && !bg_cj_pending) { col_job_issued = 0; col_job_step++; }
        if (needs_render) loaded_r = need_col;
        // One column at a time, in order: a column needed while the previous one is still being
        // written waits for it. Restarting the job left that column half written, and when the
        // last slice was still unacknowledged its acknowledgement skipped the new job's step 0
        // (the map fetch): the new ring column showed the previous column. At 2.8 px a frame a
        // column comes every 5-6 frames, so 1-2 slices put off by late VBlanks were enough.
        if (col_job_step >= COL_JOB_STEPS && col_job_col < loaded_r) {
            col_job_col++;
            col_job_slot = (uint8_t)(col_job_col & 15);
            if (view_rev) col_job_slot = (uint8_t)(-(int8_t)col_job_slot & 15);
            col_job_step = 0;
        }
        // The first slice is the heavy one: late in the frame it waits for the next, as long as no
        // other column waits behind it, 3 frames at most (a column is needed ~11 frames after it is asked for)
        if (col_job_step < COL_JOB_STEPS && !col_job_issued &&
            ((col_job_step && !bg_gdma_isr_on) || LY_REG < COL_JOB_LY() || loaded_r != col_job_col || !(bg_vbl_frames & 3u)) &&
            prepare_mt_column_slice(col_job_col, level_map, level_map_bank, view_rev, col_job_step)) {
            request_mt_column_slice(col_job_slot, col_job_step);
            col_job_issued = 1;
        }
        // With time left (not in a column's first slice, which applies its records): the next two
        // columns' stream records now, so a column full of new tiles has had time for them. Safe
        // while this column is built: their tiles go to slots of columns that left the ring, the
        // oldest ring column is ~4 behind the screen (these two take 2 of them), and shared ids
        // change look only 17 columns after their previous look (bg_stream.py, compose.py SHARE_GAP)
        // (mostly at the end of the frame, in time really left)
        if (col_job_step != 0 && LY_REG < (bg_gdma_isr_on ? 60u : 76u)) BG_STREAM_TO(col_job_col + 2u);
        }

        PROF_MARK(8);   // band, parallax, palettes, row job requests
        uint8_t parallax_needed = 0;
        uint8_t bg_phase = 0;

        // Vertical streaming: move the VRAM band one row towards the camera when the row job is
        // idle. The new row is BAND_MARGIN rows away from the screen, and a row takes 2 frames
        // (16px) while the camera moves at most ~8px per frame.
        // A row half the VBlank handler has uploaded counts as done: checked before the band so a
        // finished row lets the next one start this frame (2 frames a row, 8px a frame: the camera's
        // top speed; checked after it, a row took 3 frames and a long climb outran the band)
        if (row0_job_issued && !bg_rj_pending) { row0_job_issued = 0; row0_job_pos += ROW_JOB_PER_FRAME; }
        uint8_t cam_row = (uint8_t)(cam_py >> 4);
        // (not while a mirror portal's view closes: the old map's new rows are sky by then, and two
        // moves before the mirrored map got the first row restarted its whole build)
        if (row0_job_pos >= 16 && cam_row != band_cam_row && !MIRROR_FX_CLOSES()) {
            uint8_t target_band = band_for_cam(cam_py, mt_band);
            if (target_band == mt_band) band_cam_row = cam_row;   // settled: skip until the camera row changes
            if (target_band != mt_band) {
                if (target_band > mt_band) {
                    row_job_row = (uint8_t)(mt_band + 16u);
                    mt_band++;
                } else {
                    mt_band--;
                    row_job_row = mt_band;
                }
                row0_job_pos = 0;
                row0_job_issued = 0;
                bg_rj_pending = 0;
                // a cell job still pending writes ring rows of the old band: redo the view. Without one
                // the cells on screen keep their looks (the new row gets its slot's look, fade_row):
                // a reset rebuilt every fading column, one a frame, all through a climb
                if (bg_fj_n) fade_view_again();
                if (mj_active) {
                    // the other map needs the row too (two moves before it got the first: rebuild)
                    if (mj_row_pending != 0xFF) mj_next = 0;
                    mj_active = 1;   // (a column already worked out has the old band)
                    mj_part = 0;
                    mj_row_pending = row_job_row;
                }
                // a column slice already built is uploaded before the row job, which fixes it
                if (col_job_step < COL_JOB_STEPS && (col_job_step || col_job_issued)) refetch_mt_column(level_map, level_map_bank);
            }
        }

        if (_cpu == CGB_TYPE) {
            if (setting_show_bg_enabled && setting_parallax_enabled) {
                bg_phase = view_rev
                    ? (uint8_t)(scroll_px + bg_drift_px) & 63u
                    : (uint8_t)(scroll_px - bg_drift_px) & 63u;
                if (bg_phase != last_bg_phase) {
                    last_bg_phase = bg_phase;
                    // Full 60Hz update. The GDMA MUST run inside VBlank (before
                    // it, tile data changes mid-scanout and tears the parallax
                    // into "broken puzzle" pieces), which the VBlank ISR ensures.
                    parallax_needed = 1;
                }
            }
        }

        uint8_t apply_idx = target_bg_idx;
        if (reduce_flash && (apply_idx == 1 || apply_idx == 2)) {
            apply_idx = 0;
        }

        uint8_t final_scx = (uint8_t)((int16_t)scroll_px + cur_shake_x);
        uint8_t final_scy = (uint8_t)((int16_t)cam_py + cur_shake_y);

        // The parallax GDMA (768 bytes, ~1.9k dots) is executed by the VBlank
        // interrupt itself the instant VBlank starts (see bg_parallax_phases.c),
        // so it never depends on how late this thread wakes up.
        if (row0_job_pos < 16 && !row0_job_issued && !mj_switched && !ROW_JOB_WAITS()) {
            if (mirror_fx_state == MIRROR_FX_CLOSED) {
                // the view fully closed: the row is all sky (mirror_fx_row), nothing to build
                bg_rj_x = (uint8_t)(row0_job_pos << 1);
                bg_rj_y = (uint8_t)((row_job_row & 15u) << 1);
            } else {
                request_row_slots(row0_job_pos, row_job_row, loaded_r, level_map, level_map_w, level_map_bank, view_rev);
            }
            if (MIRROR_FX_CLOSES()) mirror_fx_row(row_job_row);
            row0_job_issued = 1;
        }
        // fading objects whose look changed with the scroll
        // (fade_any: no fading cell in the ring, most of a level: nothing to do, a banked call less)
        if ((broken_n || (fade_n && fade_any)) && !mj_active && !mj_switched) {
            fade_update((uint8_t)scroll_px);
        }
        if (bg_gdma_isr_on) {
            famidash_bg_fade_step();
            if (famidash_bkg_palettes_dirty && mirror_fx_state != MIRROR_FX_OPEN) bg_pal_request = 1;
        }
        if (parallax_needed) request_bg_parallax(bg_phase);
        saw_anim_request();
        // only with time left in the frame (the fetch would make a full frame late), unless the
        // queue is filling: a full queue makes the game wait
        if (bs_q_n && (LY_REG < 108u || bs_q_n >= 8u)) bg_stream_feed();
        // Same for the scroll registers and the DMG palettes
        if (fps_present) {
            if (_cpu != CGB_TYPE) {
                // DMG: OBP0 follows the background palette, except on a black background (idx 3, every
                // shade -> black) where the player and objects keep their shades and only their black
                // outline turns white, so they stay visible. OBP1: the player (dmg_player_obp).
                // Only when the theme changes, and every 8th frame (what wrote them directly); SGB: the sky's
                // triggers change the outline too
                if (apply_idx != dmg_pal_idx || sgb_present || !(mj_frame & 7u)) {
                    dmg_pal_idx = apply_idx;
                    uint8_t bgp = bg_pals[apply_idx];
                    request_bg_dmg_pals(bgp, (apply_idx == 3) ? DMG_OBP_ON_BLACK : bgp, dmg_player_obp(apply_idx));
                }
                if (sgb_present) sgb_frame();
            }
            request_bg_scroll(final_scx, final_scy);
        }
        if (mirror_fx_state ? !mj_switched : (seamless && player.reversed != view_rev && end_anim_state == END_ANIM_INACTIVE && !died))
            mirror_fx_frame(final_scx);
        if (seamless && !mj_switched && end_anim_state == END_ANIM_INACTIVE && !died) mirror_job(px_curr);
#if ENABLE_DEBUG_MODE
        if (debug_mode) {
            debug_ly = LY_REG;
            if (debug_ly > debug_max_ly) debug_max_ly = debug_ly;
        }
#endif
        // the trail last: only the slots nothing else needs, and only with time left in the frame
        // (a late one, in its second VBlank period, has none)
        uint8_t vb = bg_vbl_frames;
        if (setting_trail && vb == mj_frame && LY_REG < TRAIL_LY && fps_present) previous_oam_index = trail_draw(previous_oam_index, sprite_x_final, (uint8_t)final_py, (uint8_t)cam_py);
        if (DMG_LOOK_GBC()) dmg_look_oam();
        PROF_MARK(9);   // waiting for VBlank
        if (!fps_present) continue;
        // GB mirror portal: the display off as VBlank starts, before its handler (which then runs with
        // it off). After it, it was mostly past line 152: a whole frame more until the next VBlank.
        // The column / row parts it would have written: mirror_reflect writes them whole
        if (dmg_mirror_due && !died) {
            while (LY_REG < 143u && bg_vbl_frames == vb) {}
            disable_interrupts();
            if (LY_REG == 143u && bg_vbl_frames == vb) {
                bg_cj_pending = bg_rj_pending = 0;
                while (LY_REG == 143u) {}
                LCDC_REG &= (uint8_t)~LCDCF_ON;
            }
            enable_interrupts();
        }
        // (the display off: a mirror portal, above. No VBlank would come)
        if (LCDC_REG & LCDCF_ON) {
            // the next columns' records in the time left (see above), then CGB's turning tiles
            if (col_job_step && !mj_switched && !MIRROR_FX_CLOSES() && bg_vbl_frames == vb && LY_REG < 112u) BG_STREAM_TO(col_job_col + 2u);
            if (bg_gdma_isr_on) saw_idle(vb);
            // (the VBlank came while the trail was drawn, a music tick in it: it showed this frame, go on)
            if (bg_vbl_frames == vb) bg_wait_vbl();
        }
        PROF_MARK(10);  // after VBlank: DMG scroll / VRAM writes, saw animation
        if (dmg_mirror_due && !died) {
            dmg_mirror_due = 0;
            mirror_reflect(idx);
            PROF_MARK(10);
        }

        if (died) {
            handle_death(idx, sprite_x_final, final_py, scroll_px);
            dmg_pal_idx = 0xFF;   // (RANDOM: other shades)
        }
    }

    music_gate_off();
    bg_parallax_isr_stop();
    stats_flush(level_save_slot[idx]);
    if (lc_pending) {
        // Level complete: the level stays on screen (sprites included) and the song keeps
        // playing into STATE_LEVEL_COMPLETE until it finishes
        redraw = 1;
        return;
    } else {
        music_ready = 0;
        TAC_REG = 0x00;
        play_sample(BANK_SFX_DATA, quit_sound_data, QUIT_SOUND_LEN);
        fade_to_black(2);
        while (is_sample_playing()) wait_vbl_done();
        stop_sample();
        LCDC_REG &= (uint8_t)~LCDCF_BG9C00;   // a mirror portal may have left the level on the 0x9C00 map
    }

    HIDE_SPRITES;
    move_bkg(0, 0);
    waitpadup();
    disable_interrupts();
    setup_menu_font();
    enable_interrupts();
    redraw = 1;
}
