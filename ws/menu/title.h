#ifndef WS_TITLE_H
#define WS_TITLE_H
// The title and the credits (src/state_menu.c): their sky is the console's other layer, the ground scrolls by itself, the big
// buttons are sprites (ws/src/gbc.c, ws/tools/looks.py)
#include "menu.h"
#define TB_CURSOR_Y 43
#define TB_PLAY_CURSOR_X 76
#define TB_ICON_CURSOR_X 32
#define TB_WRENCH_CURSOR_X 120
#define TB_OBJ_PAL_COUNT 6
static const palette_color_t tb_obj_pals_ram[24] = {        // (only the ground buttons' are needed)
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, RGB8(255, 255, 255), RGB8(138, 245, 30), RGB8(0, 0, 0), RGB8(255, 240, 0) };
#define request_bg_parallax(p) (ws_sky = (p))
#define sky_upload(p) (ws_sky = (p))
#define sky_ty0_init()
#define menu_stop_irqs(x)
#define bg_wait_vbl() wait_vbl_done()
#define bg_parallax_isr_start()
#define bg_parallax_isr_stop()
static uint8_t bg_cube_pending;
extern uint8_t mj_out[128];
void help_load_icon(uint8_t dst, uint8_t page);
#endif
