; The game's engine: levels scroll by with the background moving behind every object. See pce/GAME.md.
;
; Tiles: bit planes 0 and 1 hold the background behind an object and are rewritten every frame (`pass`),
; planes 2 and 3 the object. A SLOT is such a tile in VRAM: one object tile at one place of the 8 x 6 tile
; background pattern (its cell). Slots are given out as columns and rows come near the screen (`resolve`) and
; are free again when nothing in the window shows them; the window is WIN rows by the columns cl to cr.
;
; One frame: `main` calls the game (game.c), brings in columns and rows and works the next picture out, then
; sets `ready`. `pass` runs from the line on which the ground begins (nothing below it changes), or else
; when the picture ends; it has to stay ahead of the beam once the next picture has begun. If `main` was not
; ready the old picture stays: a dropped frame. Only one of the two uses the VDC at any time.
;
; Pages: 2 and 3 level data, 4 and 5 the C code or level data, 6 tables (DATA) or level data.

.setcpu "huc6280"
.include "pce.inc"
.include "game.inc"             ; banks and VRAM places, from build_game.py
.import mus_init, mus_play, mus_stop, mus_irq, smp_start
.importzp smp_on, smp_ptr, smp_bank, mus_ahead
FRAME = 116 * 256 + 106         ; a picture's time (119210 cycles) in the song's timer (1024 cycles), * 256
.export plain
.import _paused
.exportzp _smp_on = smp_on, _smp_ptr = smp_ptr, _smp_bank = smp_bank
.export _smp_start = smp_start, _wait_still
.import slot_lo, slot_hi, block_lo, block_hi, strip_lo, strip_hi, group_at, row6, reverse, levels
; (C)
.import _ground_up, _settings
.import _game_begin, _game_start, _game_frame, _menu
.importzp sp

BLOCK   = 15                    ; bytes of a slot in `pass`: st0 #0, st1, st2 (the address), st0 #2, tia
WIN     = 32                    ; rows of the window
COLS    = 34                    ; columns after the picture's first
FEW     = 40
FLAT    = 28
STILL   = $FF00                 ; ... a row of it: the background's most common shade
NEVER   = 24                    ; rows of the picture under a tile that is still at its top
PART    = 196                   ; the wait loop's delay: 1 % of a frame a round
FREE    = 10                    ; sprites 0-7: halves of portals before the player, 8 and 9: the player

.zeropage
flag:    .res 1                 ; the picture's interrupt has been
ready:   .res 1
pad:     .res 1                 ; new presses: RUN SEL II I / LEFT DOWN RIGHT UP
held:    .res 1
cam:     .res 2                 ; the picture's left edge in the level
camy:    .res 2
shake:   .res 2                 ; added to them for the picture, x, y
scx:     .res 2
scy:     .res 2
drift:   .res 1                 ; pixels the background has moved
turned:  .res 1                 ; ... as the map is now
mirror:  .res 1                 ; 0, or $3F: the level goes to the left
bx:      .res 1                 ; the background in its tiles: right, down
by:      .res 1
cl:      .res 2                 ; the window's columns
cr:      .res 2
wt:      .res 1                 ; ... and first row
hue:     .res 2                 ; next colour step, in pages 2 and 3
hue_b:   .res 1
hue_x:   .res 2
hue_new: .res 1
first:   .res 1                 ; group of slots `pass` begins with
early:   .res 1                 ; `pass` ran before the picture was over
shown:   .res 1                 ; ... and `poll` has moved the picture
idle:    .res 1                 ; free hundredths of this frame
busy:    .res 1                 ; ... and used ones of the last
most:    .res 1
drops:   .res 1
starved: .res 1                 ; tiles that found no slot
seed:    .res 2
spins:    .res 2
tiles:    .res 2                ; the level's
spin_ph:  .res 1
rstep:    .res 1
colp:     .res 2                ; where the columns' numbers are
heavy:    .res 1                ; a row came in or went this frame
spin_add: .res 2                ; 0 for picture 1
spin_t:   .res 1                ; frames of this picture
spin_at:  .res 1                ; the next slot to look at
_win_next: .res 1               ; 1: `cx` is one more than the last time and `cy` the same
.exportzp _win_next
; the tile being placed
tx:      .res 2
ty:      .res 1
tc:      .res 1                 ; first cell of its column
y6:      .res 1
tw:      .res 2                 ; its word
thi:     .res 1
tcell:   .res 1
bc:      .res 1                 ; its column in the map
out:     .res 2
cp:      .res 2                 ; the level column's cells (low bytes, high bytes), the cell
cph:     .res 2
ce:      .res 2
n:       .res 1
ci:      .res 1
t0:      .res 2
t1:      .res 2
b0:      .res 2                 ; a slot's block in `pass`
part:    .res 1                 ; first of the 8 rows `cp` is for
col2:    .res 2                 ; column * 2
base:    .res 1                 ; row_order
rowr:    .res 1
ce_row:  .res 1                 ; the row of the cell `ce` points to
ordered: .res 1                 ; the row they are for
owed:    .res 1                 ; a row is to come in: owed_row
owed_row: .res 1
row0:    .res 1                 ; first row of the picture's first group
spare:   .res 1                 ; free slots
last:    .res 1                 ; (loading a level) the last column
far:     .res 1                 ; a slot with the tile, but too far from its row
flat:    .res 1                 ; no such column in the level
lvl:     .res 1
sh:      .res 1
satn:    .res 1                 ; sprites of this frame
satp:    .res 2                 ; where the next goes
fronts:  .res 1
.exportzp cam, camy, idle, drops, ready, most, held, starved, busy, wt, cl, cr, first
.exportzp _cam = cam, _camy = camy, _shake = shake, _drift = drift, _mirror = mirror, _pad = pad, _held = held
.exportzp _lvl = lvl, _seed = seed, _satn = satn, _satp = satp, _drops = drops, _busy = busy, _most = most, _starved = starved
.export pass, scx, scy, drift

; the level's header (build_game.py HEADER)
.bss
header:
lv_w:     .res 2                ; cells
lv_h:     .res 1
lv_rows:  .res 1                ; tiles above the ground
lv_wide:  .res 1
lv_flags: .res 1
lv_song:  .res 1
.export _lv_song = lv_song
lv_parts: .res 1                ; bank of the columns' parts
lv_pal:   .res 2                ; bytes of the background palettes
lv_gpal:  .res 1                ; the ground's palette << 4
lv_index: .res 3                ; bank, address & $1FFF
lv_cells: .res 3
lv_kinds: .res 3
lv_tiles: .res 3
lv_hues:  .res 3
lv_pals:  .res 3
lv_objs:  .res 3
HEADER = * - header
.export _lv_w = lv_w, _lv_h = lv_h, _lv_flags = lv_flags, _lv_objs = lv_objs, _lv_rows = lv_rows

column   = $2150                ; WIN * 2 bytes, with ROWBUF: between the C code's stack and the processor's
rowfree: .res 32                ; free slots of each 8
now:     .res 64                ; the level's colours at this place
part_lo: .res 8
part_hi: .res 8
colours: .res 512
ram:     .res 40                ; pass_rom's copy
.export _colours = colours

.segment "PIECES"
pieces:  .res 48 * 16           ; this frame's background, 16 bytes a cell
sref:    .res 256               ; how many places of the window show a slot
snext:   .res 256               ; the next slot of its cell, 0: none
slo:     .res 256               ; its tile
shi:     .res 256
_satb:   .res 64 * 8
heads:   .res 64                ; the first slot of each cell; 48-63: tiles that never change, by the tile's number
pass:    .res 8 * (32 * BLOCK + 1)
.export _satb, pieces, sref

.macro vreg r, v
        st0 #r
        st1 #<(v)
        st2 #>(v)
.endmacro
.macro map page, b              ; A = a bank
        tam #1<<page
        ina
        tam #1<<(page + 1)
.endmacro

.segment "CODE"

reset:  sei
        csh
        cld
        lda #$FF
        tam #1<<0
        lda #$F8
        tam #1<<1
        ldx #$FF
        txs
        stz $2000
        tii $2000, $2001, $1FFF
        lda #%00000001          ; the picture and the timer interrupt
        sta IRQ_OFF
        lda a:VDC_AR
        stz VCE_CTRL
        tii pass_rom, ram, pass_end - pass_rom
        tii tile_copy_rom, tile_copy, 8
        lda #<C_STACK
        sta sp
        lda #>C_STACK
        sta sp+1
        jsr mus_init
        jsr vdc_setup
        jsr make_pass
        lda #DATA_BANK
        tam #1<<6
        jmp game_loop

; ---------------------------------------------------------------- what C asks for

.export _screen_off, _screen_on, _wait_frame, _play_level, _song, _song_stop, _vram_copy, _load_window, _put_picture
.export _set_colours, _music_pause, _vram_fill, _bg_at, _bg_put, _split, _split_x
.exportzp _scx = scx, _scy = scy

; the picture off, at the end of the one being shown
_screen_off:
        sei
        stz ready
        lda a:VDC_AR
        vreg $05, $0000
        rts

; ... in a level: what shows meanwhile (colour 256) is the sky
sky_off:
        jsr _screen_off
        stz VCE_ADDR
        lda #1
        sta VCE_ADDR+1
        tii colours + 2, VCE_DATA, 2
        rts

_screen_on:
        lda #1
        sta ready
        stz early
        stz shown
        stz flag
        lda a:VDC_AR
        vreg $05, $00CC
        cli
        rts

; A = song
_song:  ldx _settings+4         ; no music
        bne no_song
        tax
        tma #1<<6               ; (the songs' tables)
        pha
        lda #DATA_BANK
        tam #1<<6
        txa
        php
        sei
        jsr mus_play
        plp
        pla
        tam #1<<6
no_song:
        rts
_song_stop:
        php
        sei
        jsr mus_stop
        plp
        rts
; A = 1: silence until 0
_music_pause:
        tax
        beq @on
        stz TMR_ON
        stz PSG_MAIN
        rts
@on:    lda #$FF
        sta PSG_MAIN
        lda _settings+4
        bne no_song
        lda #1
        sta TMR_ON
        rts

; loads PDLEVEL-like data: v_from (page 2 address, bank), v_to, v_len in `args`; the picture is off
.bss
_v_bank: .res 1
_v_from: .res 2
_v_to:   .res 2
_v_len:  .res 2
.export _v_bank, _v_from, _v_to, _v_len
.segment "CODE"
_vram_copy:
        tma #1<<2
        pha
        tma #1<<3
        pha
        lda _v_from+1
        lsr
        lsr
        lsr
        lsr
        lsr
        clc
        adc _v_bank
        map 2
        lda _v_from
        sta t0
        lda _v_from+1
        and #$1F
        ora #$40
        sta t0+1
        st0 #$00
        lda _v_to
        sta a:VDC_LO
        lda _v_to+1
        sta a:VDC_HI
        st0 #$02
        cly
@w:     lda (t0),y
        sta a:VDC_LO
        iny
        lda (t0),y
        sta a:VDC_HI
        iny
        bne :+
        inc t0+1
        lda t0+1
        cmp #$60
        bne :+
        lda #$40                ; the next bank
        sta t0+1
        tma #1<<3
        map 2
:       lda _v_len
        sec
        sbc #2
        sta _v_len
        bcs :+
        dec _v_len+1
:       ora _v_len+1
        bne @w
        pla
        tam #1<<3
        pla
        tam #1<<2
        rts
; _v_len words from _v_to on become _v_from
_vram_fill:
        st0 #$00
        lda _v_to
        sta a:VDC_LO
        lda _v_to+1
        sta a:VDC_HI
        st0 #$02
        ldx _v_len
        ldy _v_len+1
        txa
        beq @l
        iny
@l:     lda _v_from
        sta a:VDC_LO
        lda _v_from+1
        sta a:VDC_HI
        dex
        bne @l
        dey
        bne @l
        rts

; all of `colours` (A = 0: the background's, 1: the sprites')
_set_colours:
        stz VCE_ADDR
        sta VCE_ADDR+1
        tia colours, VCE_DATA, 512
        rts

_bg_at: php                     ; (the interrupt leaves register 2 chosen)
        sei
        st0 #$00
        lda _v_to
        sta a:VDC_LO
        lda _v_to+1
        sta a:VDC_HI
        st0 #$02
        plp
        rts
_bg_put:
        sta a:VDC_LO
        stx a:VDC_HI
        rts

; the sprites' in a level
.export _sprite_colours_up
.import _sprite_colours
_sprite_colours_up:
        stz VCE_ADDR
        lda #1
        sta VCE_ADDR+1
        tia _sprite_colours, VCE_DATA, 512
        rts

; A frame of a screen without a level: C has set the picture up, this waits for its end and shows the sprites
_wait_frame:
        jsr sprites_up
_wait_still:                    ; (the sprites stay)
        lda #1
        sta ready
@w:     lda flag
        beq @w
        stz flag
        jmp read_pad

; The 2 x 16 cells the player can touch: kinds of level columns `cx` and cx + 1 from row `cy` on (may be < 0)
.export _win, _cx, _cy
.bss
_win:   .res 32
_cx:    .res 2
_cy:    .res 1
.segment "CODE"
.segment "TABLES"
_load_window:
        tma #1<<2
        pha
        tma #1<<3
        pha
        tma #1<<4
        pha
        tma #1<<5
        pha
        lda lv_kinds
        map 4
        lda _cx
        asl
        sta tx
        lda _cx+1
        rol
        sta tx+1
        lda _win_next
        beq @all
        tii _win + 16, _win, 16
        bra @2
@all:   clx
        jsr @col
@2:
        lda tx
        clc
        adc #2
        sta tx
        bcc :+
        inc tx+1
:       ldx #16
        jsr @col
        pla
        tam #1<<5
        pla
        tam #1<<4
        pla
        tam #1<<3
        pla
        tam #1<<2
        rts
@col:   phx
        jsr col_ptr
        plx
        ldy _cy
        lda #16
        sta n
@c:     cpy lv_h                ; (rows above the level: over it too)
        bcs @air
        lda flat
        bne @air
        tya
        and #$F8
        cmp part
        beq :+
        jsr part_ptr
:       lda (cp),y
        clc
        adc lv_kinds+1
        sta t0
        lda lv_wide
        beq :+
        lda (cph),y
:       adc lv_kinds+2
        ora #$80
        sta t0+1
        lda (t0)
        bra @put
@air:   cla
@put:   sta _win,x
        inx
        iny
        dec n
        bne @c
        rts
.segment "CODE"

; Picture A (tables pic_lo, pic_hi) at _sx, _sy (signed, on the screen): its sprites go to `_satb`
.export _sx, _sy, _flip
.import pic_lo, pic_hi
.zeropage
_sx:    .res 2
_sy:    .res 2
_flip:  .res 1                  ; $08: mirrored, about _sx + 8
pp:     .res 2
.exportzp _sx, _sy, _flip
.segment "TABLES"               ; (page 6 holds the pictures' tables whenever these run)
no_picture: rts
_put_picture:
        tax
        lda pic_lo,x
        sta pp
        lda pic_hi,x
        sta pp+1
        lda (pp)
        beq no_picture
        sta n
        ldy #1
@p:     lda satn
        cmp #64
        bcs no_picture
        lda (pp),y              ; x
        iny
        ldx _flip
        beq :+
        eor #$FF                ; (16 px wide: its left edge is then -x)
        ina
:       clx
        cmp #$80
        bcc :+
        dex
:       clc
        adc _sx
        sta t0
        txa
        adc _sx+1
        sta t0+1
        lda t0                  ; on the screen: -16 < x < 256
        clc
        adc #16
        tax
        lda t0+1
        adc #0
        beq @xin
        cmp #1
        bne @skip
        cpx #16
        bcs @skip
@xin:   lda (pp),y              ; y
        clx
        cmp #$80
        bcc :+
        dex
:       clc
        adc _sy
        sta t1
        txa
        adc _sy+1
        sta t1+1
        lda t1
        clc
        adc #16
        lda t1+1
        adc #0
        bne @skip
        lda t1
        clc
        adc #64
        phy
        sta (satp)
        lda t1+1
        adc #0
        ldy #1
        sta (satp),y
        lda t0
        clc
        adc #32
        iny
        sta (satp),y
        lda t0+1
        adc #0
        iny
        sta (satp),y
        ply
        iny
        lda (pp),y
        phy
        ldy #4
        sta (satp),y
        ply
        iny
        lda (pp),y
        phy
        ldy #5
        sta (satp),y
        ply
        iny
        lda (pp),y
        phy
        ldy #6
        sta (satp),y
        ply
        iny
        lda (pp),y
        eor _flip
        phy
        ldy #7
        sta (satp),y
        ply
        iny
        lda satp
        clc
        adc #8
        sta satp
        bcc :+
        inc satp+1
:       inc satn
        dec n
        beq @x
        jmp @p
@x:     rts
@skip:  iny
        iny
        iny
        iny
        iny
        dec n
        beq @x
        jmp @p
        rts

; The level's objects on the screen (pages 2 and 3: the list; page 6: obj_kind, obj_pic)
.export _draw_objects, _activated, _anim4, _anim6, _pulse, _coins_had, _plx, _obj_top
.exportzp _obj_ptr, _obj_idx
.import obj_kind, obj_pic
.zeropage
op:      .res 2
_obj_ptr: .res 2                ; the first that can still be seen, its number
_obj_idx: .res 1
oi:      .res 1
rel:     .res 2                 ; its x - cam
kind:    .res 1
keep:    .res 1                 ; its picture
.bss
_activated: .res 128            ; by number & 127
_anim4:  .res 1                 ; the pictures shown now: pads and orbs, coins, pulsing decorations
_anim6:  .res 1
_pulse:  .res 1
_coins_had: .res 1              ; coins of earlier runs: grey
_plx:    .res 1                 ; the player's place on the screen (not mirrored)
_obj_top: .res 2                ; the lists' y of the level's first row
.segment "TABLES"
_draw_objects:
        lda _obj_ptr
        sta op
        lda _obj_ptr+1
        sta op+1
        lda _obj_idx
        sta oi
        bra @o
@past:  lda oi                  ; it has left the screen: so have all before it
        and #127
        tax
        stz _activated,x
        lda op
        clc
        adc #5
        sta _obj_ptr
        lda op+1
        adc #0
        sta _obj_ptr+1
        inc _obj_idx
@next:  lda op
        clc
        adc #5
        sta op
        bcc :+
        inc op+1
:       inc oi
@o:     ldy #1
        lda (op),y
        cmp #$FF
        beq @x
        lda (op)
        sec
        sbc cam
        sta rel
        lda (op),y
        sbc cam+1
        sta rel+1
        beq @see
        bpl @x                  ; (sorted by x: nothing more to see)
        lda rel
        cmp #<-56
        bcc @past
        lda rel+1
        cmp #$FF
        bne @past
@see:   ldy #4
        lda (op),y
        tax
        lda obj_kind,x
        bmi @next
        sta kind
        lda obj_pic,x
        sta keep
        lda camy                ; its y on the screen
        clc
        adc _obj_top
        sta t1
        lda camy+1
        adc _obj_top+1
        sta t1+1
        ldy #2
        lda (op),y
        sec
        sbc t1
        sta _sy
        iny
        lda (op),y
        sbc t1+1
        sta _sy+1
        beq :+
        cmp #$FF
        bne @next
        lda _sy
        cmp #<-50
        bcc @next
:       lda rel
        sta _sx
        lda rel+1
        sta _sx+1
        lda mirror
        beq :+
        lda #240
        sec
        sbc rel
        sta _sx
        cla
        sbc rel+1
        sta _sx+1
        lda #8
:       sta _flip
        lda kind
        asl
        tax
        jmp (@kinds,x)
@x:     rts
@kinds: .word @still, @spin4, @coin, @pulse, @ring, @orb
@still: lda keep
@put:   jsr _put_picture
@n2:    jmp @next
@spin4: lda keep
        clc
        adc _anim4
        bra @put
@orb:   lda keep
        clc
        adc _anim4
        jsr _put_picture
        lda lv_flags            ; no ring in the background: a white one
        and #2
        beq @n2
        lda #RING_PIC
        bra @put
@pulse: lda keep
        clc
        adc _pulse
        bra @put
@coin:  lda oi
        and #127
        tay
        lda _activated,y
        bne @n2
        ldy #4                  ; 7, 26, 27: coin 1, 2, 3
        lda (op),y
        cmp #7
        bne :+
        lda #25
:       sec
        sbc #25
        tay
        lda @bits,y
        and _coins_had
        beq :+
        lda #6
:       clc
        adc _anim6
        adc keep
        bra @put
@bits:  .byte 1, 2, 4
@ring:  lda rel                 ; is the player in it?
        clc
        adc #31
        tax
        lda rel+1
        adc #0
        bne @far
        txa
        sec
        sbc _plx
        bcc @far
        cmp #49
        bcs @far
        lda fronts
        cmp #4
        bcs @far
        tax
        lda satp                ; its front half before the player
        pha
        lda satp+1
        pha
        lda satn
        pha
        stx satn
        txa
        asl
        asl
        asl
        clc
        adc #<_satb
        sta satp
        lda #>_satb
        adc #0
        sta satp+1
        lda keep
        jsr _put_picture
        lda satn
        sta fronts
        pla
        sta satn
        pla
        sta satp+1
        pla
        sta satp
        bra @back
@far:   lda keep
        jsr _put_picture
@back:  lda keep
        ina
        jmp @put

.segment "CODE"
; 32 bytes at VRAM address v_to <- point_ram, or (A = 0) -> it. While the game works the interrupt leaves the VDC alone
.export _vram_point
.import _point_ram
.segment "TABLES"
_vram_point:
        pha
        st0 #$01
        cmp #0
        beq :+
        st0 #$00
:       lda _v_to
        sta a:VDC_LO
        lda _v_to+1
        sta a:VDC_HI
        st0 #$02
        pla
        beq @r
        tia _point_ram, VDC_LO, 32
        rts
@r:     tai VDC_LO, _point_ram, 32
        rts
.segment "CODE"

; the two bytes at _beat_at (page 2) of bank _beat_in -> _beat_d, _beat_c
.export _beat_read, _beat_at, _beat_in, _beat_d, _beat_c
.bss
_beat_at: .res 2
_beat_in: .res 1
_beat_d: .res 1                 ; frames until ...
_beat_c: .res 1                 ; ... this
.segment "TABLES"
_beat_read:
        tma #1<<2
        pha
        tma #1<<3
        pha
        lda _beat_in
        map 2
        lda _beat_at
        sta t0
        lda _beat_at+1
        sta t0+1
        lda (t0)
        sta _beat_d
        ldy #1
        lda (t0),y
        sta _beat_c
        pla
        tam #1<<3
        pla
        tam #1<<2
        rts

; the player's pictures (icon.c); `pieces` is free then
.export _icon_read, _icon_turn, _icon_write
.segment "TABLES"
_icon_read:
        st0 #$01
        jsr icon_at
        tai VDC_LO, pieces, 64
        rts
_icon_write:
        st0 #$00
        jsr icon_at
        tia pieces + 64, VDC_LO, 64
        rts
icon_at:    lda _v_to
        sta a:VDC_LO
        lda _v_to+1
        sta a:VDC_HI
        st0 #$02
        rts
_icon_turn:
        ldy #30                 ; row 15 becomes the left column
@r:     lda pieces,y
        sta t0
        lda pieces + 1,y
        sta t0+1
        lda pieces + 32,y
        sta t1
        lda pieces + 33,y
        sta t1+1
        clx
@c:     asl t0
        rol t0+1
        rol pieces + 64,x
        rol pieces + 65,x
        asl t1
        rol t1+1
        rol pieces + 96,x
        rol pieces + 97,x
        inx
        inx
        cpx #32
        bne @c
        dey
        dey
        bpl @r
        rts
.segment "CODE"

; the backup memory at page 2 (it is slow), and locked again
.export _bram_on, _bram_off
.bss
bram_page: .res 1
.segment "TABLES"
_bram_on:
        tma #1<<2
        sta bram_page
        lda #$F7
        tam #1<<2
        csl
        lda #$80
        sta $1807
        rts
_bram_off:
        lda $1803
        csh
        lda bram_page
        tam #1<<2
        rts
.segment "CODE"

; this frame's sprites into VRAM, the rest away
sprites_up:
        lda satn
        cmp #64
        bcs @full
@z:     cla
        sta (satp)
        ldy #1
        sta (satp),y
        lda satp
        clc
        adc #8
        sta satp
        bcc :+
        inc satp+1
:       inc satn
        lda satn
        cmp #64
        bne @z
@full:  php
        sei
        vreg $00, V_SATB
        st0 #$02
        plp
        tia _satb, VDC_LO, 128  ; (in parts: the music's interrupt)
        tia _satb + 128, VDC_LO, 128
        tia _satb + 256, VDC_LO, 128
        tia _satb + 384, VDC_LO, 128
sprites_none:
        ldx #FREE * 8 - 1
@n:     stz _satb,x
        dex
        bpl @n
        lda #<(_satb + FREE * 8)
        sta satp
        lda #>(_satb + FREE * 8)
        sta satp+1
        lda #FREE
        sta satn
        stz fronts
        rts

; ---------------------------------------------------------------- the game

game_loop:
        jsr sprites_none
@menu:  lda #MENU_BANK
        map 4
        jsr _menu
        jsr play
        bra @menu

_play_level:
        sta lvl
play:   lda #DATA_BANK
        tam #1<<6
        lda lvl                 ; the header: 32 bytes each
        stz t0+1
        ldx #5
@s:     asl
        rol t0+1
        dex
        bne @s
        clc
        adc #<levels
        sta t0
        lda t0+1
        adc #>levels
        sta t0+1
        ldy #HEADER - 1
@h:     lda (t0),y
        sta header,y
        dey
        bpl @h
        jsr _screen_off
        jsr mus_stop
        jsr parts_init
        lda #GAME_BANK
        map 4
        jsr _game_begin

        jmp again

; the whole window, from row `wt` on (the picture is off)
all_columns:
        stz owed
        jsr places
        jsr cam_col             ; columns
        lda t1
        sta cl
        clc
        adc #COLS
        sta last
        lda t1+1
        sta cl+1
        lda cl
        sec
        sbc #1
        sta cr
        lda cl+1
        sbc #0
        sta cr+1
@c:     inc cr
        bne :+
        inc cr+1
:       lda cr
        sta tx
        lda cr+1
        sta tx+1
        jsr add_col
        lda cr
        cmp last
        bne @c
        rts

; a mirror portal: the map again, the other way round
turn_over:
        lda mirror
        sta turned
        jsr sky_off
        lda #GAME_BANK
        map 4
        lda #DATA_BANK
        tam #1<<6
        jsr _ground_up
        jsr clear_slots
        jsr all_columns
        jsr places
        jsr sprites_up
        lda hue_new
        beq :+
        jsr colours_up
:       jsr _screen_on
        bra main

; from the start of the level, or a checkpoint
again:  jsr sky_off
        lda #GAME_BANK
        map 4
        lda #DATA_BANK
        tam #1<<6
        lda lv_objs
        map 2
        jsr _game_start         ; sets the camera
        jsr clear_slots
        jsr hue_start
        jsr new_colours
        jsr colours_up
        jsr cam_row             ; the window: rows
        dea
        bpl :+
        cla
:       sta wt
        jsr all_columns
        jsr places
        jsr sprites_up
        lda mirror
        sta turned
        stz most
        stz drops
        stz starved
        jsr _screen_on
@first: lda flag                ; the first picture is up: the music starts with it
        beq @first
        lda lv_song
        cmp #$FF
        beq work
        ldx new_song
        beq work
        jsr _song
        bra work
.bss
new_song: .res 1
.export _new_song = new_song
.segment "CODE"

main:   stz idle
@w:     ldx #PART
@d:     dex
        bne @d
        lda flag
        bne work
        inc idle
        bra @w
work:   stz flag
        lda _paused
        bne :+
        sei                     ; the level goes on a picture: so may the song (music.s)
        lda mus_ahead
        sec
        sbc #<FRAME
        sta mus_ahead
        lda mus_ahead+1
        sbc #>FRAME
        sta mus_ahead+1
        bcs @k
        dec mus_ahead+2
@k:     cli
:
        lda #100
        sec
        sbc idle
        bcs :+
        cla
:       sta busy
        cmp most
        bcc :+
        sta most
:       jsr read_pad
        lda #GAME_BANK
        map 4
        lda #DATA_BANK
        tam #1<<6
        lda lv_objs
        map 2
        jsr _game_frame
        cmp #1
        bne :+
        jmp again
:       bcs @leave
        jsr new_colours
        lda mirror
        cmp turned
        beq :+
        jmp turn_over
:       jsr places
        jsr stream
        jsr spin
        lda _brick
        beq :+
        jsr brick_out
:       jsr sprites_up
        lda #1
        sta ready
        jmp main
@leave: rts

; ---------------------------------------------------------------- the background behind the objects

; where each of the 48 pieces of background is in the strips this frame; the picture's place
places: lda #STRIP_BANK
        map 2
        lda drift
        sec
        sbc cam
        ldx mirror
        beq :+
        eor #$FF                ; to the left: the map's columns go the other way
        ina
:       and #$3F
        sta bx
        lda camy+1              ; downwards it moves 3/8 as fast as the level: back by 5/8
        sta t0+1
        lda camy
        sta t0
        asl
        rol t0+1
        asl
        rol t0+1
        clc
        adc t0
        sta t0
        lda t0+1
        adc camy+1
        lsr
        ror t0
        lsr
        ror t0
        lsr
        ror t0
        sta t0+1
@mod:   lda t0                  ; (at most 500)
        sec
        sbc #48
        tax
        lda t0+1
        sbc #0
        bcc @m
        sta t0+1
        stx t0
        bra @mod
@m:     lda t0
        eor #$FF
        sec
        adc #48
        cmp #48
        bne :+
        cla
:       sta by
STRIP = ram + (strip_copy - pass_rom)
        lda #<pieces            ; eight strips of 48 rows, each from its row `by` on
        sta STRIP + 3
        lda #>pieces
        sta STRIP + 4
        ldy bx
@i:     lda by
        asl
        clc
        adc strip_lo,y
        sta STRIP + 1
        lda strip_hi,y
        adc #0
        sta STRIP + 2
        jsr STRIP
        lda STRIP + 3
        clc
        adc #96
        sta STRIP + 3
        bcc :+
        inc STRIP + 4
:       tya
        clc
        adc #8
        and #$3F
        tay
        cmp bx
        bne @i

        clx                     ; the picture's place: shaken, mirrored
        lda shake
        bpl :+
        dex
:       clc
        adc cam
        sta scx
        txa
        adc cam+1
        sta scx+1
        lda mirror
        beq :+
        lda #0                  ; the map's columns run the other way: its last pixel is 511 - x
        sec
        sbc scx
        sta scx
        lda #1                  ; (- 256: the picture's width)
        sbc scx+1
        sta scx+1
:       clx
        lda shake+1
        bpl :+
        dex
:       clc
        adc camy
        sta scy
        txa
        adc camy+1
        sta scy+1
        lda camy                ; the first row on the screen: its slots go first
        lsr
        lsr
        lsr
        lsr
        lsr
        sta first               ; (32 rows of 8 slots: 256 px of level go round once)
        jsr cam_row
        and #$FC
        sta row0
        lda #$FF
        sta ordered
        rts

; ---------------------------------------------------------------- columns and rows

; A = camy / 8, the first row on the screen
cam_row:
        lda camy+1
        asl
        asl
        asl
        asl
        asl
        sta t0
        lda camy
        lsr
        lsr
        lsr
        ora t0
        rts

; t1 = cam / 8
cam_col:
        lda cam+1
        sta t1+1
        lda cam
        lsr t1+1
        ror
        lsr t1+1
        ror
        lsr t1+1
        ror
        sta t1
        rts

; One thing a frame: a column comes in, one goes, a row goes or comes; two when a row is about to show
stream: stz heavy
        lda owed                ; the row that comes for one that has gone, before any column
        beq :+
        lda owed_row
        stz owed
        inc heavy
        jsr add_row
        bra @soon
:       jsr cam_col
        lda t1
        clc
        adc #COLS
        sta b0
        lda t1+1
        adc #0
        sta b0+1
        lda cr
        cmp b0
        lda cr+1
        sbc b0+1
        bcs @old
        inc cr
        bne :+
        inc cr+1
:       lda cr
        sta tx
        lda cr+1
        sta tx+1
        inc heavy
        jsr add_col
        bra @soon
@old:   lda t1                  ; the first column has left the screen, also the picture still shown:
        clc                     ; cl <= t1 - 2
        sbc cl
        tax
        lda t1+1
        sbc cl+1
        bcc @rows
        bne @gone
        cpx #1
        bcc @rows
@gone:  lda cl
        sta tx
        lda cl+1
        sta tx+1
        jsr drop_col
        inc cl
        bne @soon
        inc cl+1
@soon:  jsr cam_row             ; does a row have to come in now all the same?
        cmp wt
        bcc @up2
        sec
        sbc wt
        cmp #4
        bcs @down2
        rts
@up2:   jsr @up
        bra @now
@down2: jsr @down
@now:   lda owed
        beq @x
        stz owed
        lda owed_row
        jmp add_row
@rows:  jsr cam_row
        cmp wt
        beq @up3
        bcc @up3
        sec
        sbc wt
        cmp #3
        bcs @down
        rts
@up3:   jsr @up
        jsr cam_row             ; the new row is in sight already
        cmp wt
        beq @now
        rts
@up:    lda wt
        beq @x
        inc heavy
        clc
        adc #WIN - 1
        jsr drop_row
        dec wt
        lda wt
        bra @owe
@down:  lda wt
        inc heavy
        jsr drop_row
        inc wt
        lda wt
        clc
        adc #WIN - 1
@owe:   sta owed_row
        inc owed
@x:     rts

; tx: level column tx / 2, for `part_ptr`; flat
col_ptr:
        stz flat
        lda #$FF
        sta part
        sta ce_row
        lda tx+1
        lsr
        sta t0+1
        lda tx
        ror
        cmp lv_w
        sta t0
        lda t0+1
        sbc lv_w+1
        bcc :+
        inc flat
        rts
:       lda tx
        and #$FE
        clc                     ; which of the different columns it is
        adc colp
        sta t0
        lda tx+1
        adc colp+1
        sta t0+1
        lda lv_index
        map 2
        lda (t0)
        sta col2
        ldy #1
        lda (t0),y
        sta col2+1
        rts

; the 8 rows from row A of that column -> cp, cph (page 2), so that (cp),y is row y. X and Y stay
part_ptr:
        sta part
        phx
        phy
        lsr
        lsr
        lsr
        tax
        lda lv_index
        map 2
        lda part_lo,x           ; a word a column: the address in page 2, + how many banks further on
        clc
        adc col2
        sta t0
        lda part_hi,x
        adc col2+1
        sta t0+1
        lda (t0)
        tax
        and #$F8
        sec
        sbc part
        sta cp
        ldy #1
        lda (t0),y
        sbc #0
        sta cp+1
        txa
        and #7
        clc
        adc lv_parts
        tam #1<<2
        lda cp
        clc
        adc #8
        sta cph
        lda cp+1
        adc #0
        sta cph+1
        ply
        plx
        rts

; where the index has each 8 rows' words
parts_init:
        lda lv_index
        map 2
        lda lv_index+1
        sta t0
        lda lv_index+2
        ora #$40
        sta t0+1
        lda (t0)
        sta spins
        ldy #1
        lda (t0),y
        sta spins+1
        iny
        lda (t0),y
        sta tiles
        iny
        lda (t0),y
        sta tiles+1
        iny
        lda (t0),y              ; the different columns * 2
        sta t1
        iny
        lda (t0),y
        sta t1+1
        stz spin_t
        lda #2
        sta spin_ph
        jsr spin_next
        lda t0
        clc
        adc #8
        sta colp
        lda t0+1
        adc #0
        sta colp+1
        lda lv_w                ; after the 8 bytes and a word a column
        asl
        tax
        lda lv_w+1
        rol
        tay
        txa
        clc
        adc #8
        bcc :+
        iny
        clc
:       adc t0
        sta t0
        tya
        adc t0+1
        sta t0+1
        clx
@p:     lda t0
        sta part_lo,x
        clc
        adc t1
        sta t0
        lda t0+1
        sta part_hi,x
        adc t1+1
        sta t0+1
        inx
        cpx #8
        bne @p
        rts

; The tiles 1 .. `spins` turn: their pictures 2 and 3 lie `spin_add` further. Every SPIN_FRAMES frames the slots with
; one get the next, a few a frame.
SPIN_FRAMES = 6
.segment "CODE"
spin_next:
        stz spin_at
        ldx spin_ph
        inx
        cpx #3
        bcc :+
        clx
        stz spin_add
        stz spin_add+1
:       stx spin_ph
        dex
        bmi @x                  ; 0
        bne @2
        lda tiles
        sta spin_add
        lda tiles+1
        sta spin_add+1
        rts
@2:     lda spin_add
        clc
        adc spins
        sta spin_add
        lda spin_add+1
        adc spins+1
        sta spin_add+1
@x:     rts

spin:   lda spins
        ora spins+1
        beq @x
        inc spin_t
        lda heavy               ; (no time, but not for ever)
        beq :+
        lda spin_t
        cmp #16
        bcc @x
:       ldx spin_at
        beq @wait
@go:    lda #12                 ; tiles, slots a frame at most
        ldy #64
        bit busy                ; (over 63 %)
        bvs @few
        lda #32
        ldy #128
@few:   sta n
@s:     lda sref,x
        beq @n
        lda spins               ; number <= spins?
        cmp slo,x
        lda spins+1
        sbc shi,x
        bcc @n
        lda slo,x
        sta tw
        lda shi,x
        sta thi
        phy
        jsr tile_up
        ply
        dec n
        beq @cut
@n:     inx
        beq @cut2
        dey
        bne @s
        stx spin_at
@x:     rts
@cut:   inx
@cut2:  stx spin_at
        rts
@wait:  lda spin_t
        cmp #SPIN_FRAMES
        bcc @x
        stz spin_t
        jsr spin_next
        clx
        bra @go

; the map column of level column tx, the cells its tiles are in
bat_col:
        lda tx
        and #$3F
        eor mirror
        sta bc
        and #7
        tax
        lda times6,x
        sta tc
        rts
.segment "RODATA"
times6: .byte 0, 6, 12, 18, 24, 30, 36, 42
.segment "CODE"

; the word of the tile at tx, ty -> tw. `cp` is set
fetch:  lda ty
        cmp lv_rows
        bcs @ground
        ldx flat
        bne @none
        lsr
        cmp ce_row              ; the same cell as the last tile's?
        beq @same
        sta ce_row
        tay
        and #$F8
        cmp part
        beq :+
        jsr part_ptr
:       stz ce+1
        lda (cp),y              ; the cell * 8
        asl
        rol ce+1
        asl
        rol ce+1
        asl
        rol ce+1
        clc
        adc lv_cells+1
        sta ce
        lda ce+1
        adc lv_cells+2
        ora #$80
        ldx lv_wide
        beq :+
        sta ce+1
        lda (cph),y
        asl
        asl
        asl
        clc
        adc ce+1
:       sta ce+1
@same:  lda ty                  ; its quarter
        lsr
        lda tx
        ror                     ; carry: right half; bit 7: lower half
        php
        and #$80
        beq :+
        lda #4
:       plp
        bcc :+
        ora #2
:       tay
        lda (ce),y
        sta tw
        iny
        lda (ce),y
        sta tw+1
        rts
@ground:                        ; its row (0-5) * 8; carry is set
        sbc lv_rows
        asl
        asl
        asl
        cmp #48                 ; (below them: the last one)
        bcc :+
        lda #40
:       sta tw
        lda lv_gpal
        ora #$04
        sta tw+1
        rts
@none:  stz tw
        stz tw+1
        rts

; tw at the cell of bc, ty -> its map word in `out`
resolve:
        lda tw+1
        bne :+
        lda tw
        bne @some
        jmp @sky
@some:  lda tw+1
:       bit #$04
        beq :+
        jmp @fixed
:       and #$03
        sta thi
        lda tw+1
        bit #$08
        beq :+
@still: lda tw                  ; (one list for all of them was 100 long in Clubstep)
        and #15
        ora #48
        bra @c
:       lda tc
        clc
        adc y6
@c:     sta tcell
        tay
        stz far
        ldx heads,y
        beq @alloc
@s:     lda slo,x
        cmp tw
        bne @n
        lda shi,x
        cmp thi
        beq @found
@n:     lda snext,x
        tax
        bne @s
@alloc: ldx tcell               ; few left: with a still background, the same tile for every cell
        cpx #48
        bcs @new
        lda spare
        cmp #FLAT
        bcs @new
        ldx far
        bne @hit
        bra @still
@new:   jsr new_slot
        bcc @o
        inc starved
        bra @sky
@found: lda sref,x              ; (used 255 times: another one)
        ina
        beq @n
        lda tcell               ; is it refreshed in time for this row? (see new_slot)
        cmp #48
        bcs @hit
        jsr row_order
        lda ty                  ; a row that is only ever at the top of the picture with the ground in
        clc                     ; sight has time: the refresh starts at the ground
        adc #NEVER
        cmp lv_rows
        bcs @hit
        txa
        lsr
        lsr
        lsr
        sec
        sbc base
        and #31
        ldy rowr
        cmp in_time,y
        bcc @hit
        lda spare               ; few left: better a frame late now and then
        cmp #FEW
        bcc @hit
        stx far
        bra @n
@hit:   lda sref,x
        ina
        beq @sky
        sta sref,x
@o:     stx out
        lda tw+1
        and #$F0
        ora #>(V_SLOTS >> 4)
        sta out+1
        rts
@sky:   lda tc
        clc
        adc y6
        sta out
        lda #>(V_SKY >> 4)
        sta out+1
        rts
@fixed: lda bc
        and #7
        clc
        adc tw
        adc #<(V_GROUND >> 4)
        sta out
        lda tw+1
        and #$F0
        ora #>(V_GROUND >> 4)
        sta out+1
        rts

; `pass` goes through the slots from row `base` of the picture's first group on, 8 slots a row, while the
; beam already draws the rows at the top: those need slots among the first (in_time: how many rows of slots
; are refreshed before the beam comes to row r). base, rowr = ty's place after base
row_order:
        lda ty
        cmp ordered
        bne :+
        rts
:       sta ordered
        lda row0
        sta base
        lda ty
        sec
        sbc base
        bcs :+
        adc #4                  ; above the picture: it may come in with the group before
        pha
        lda base
        sbc #3                  ; (carry is clear, or the row is far away)
        sta base
        pla
:       and #31
        sta rowr
        rts
.segment "RODATA"
in_time:                        ; 38 lines: the plain background 15, new colours 8, music 3; then 2.6 a row
.repeat 32, r
  .if r <= 3
        .byte 5
  .elseif 5 + (r - 3) * 3 < 32
        .byte 5 + (r - 3) * 3
  .else
        .byte 32
  .endif
.endrepeat
.segment "CODE"

; A free slot for tile tw in cell tcell -> X; carry: none. Best its own row's or one before; else after.
new_slot:
        jsr row_order
        ldy rowr
@up:    tya
        clc
        adc base
        and #31
        tax
        lda rowfree,x
        bne @take
        dey
        bpl @up
        ldy rowr
@down:  iny
        cpy #32
        bcs @none
        tya
        clc
        adc base
        and #31
        tax
        lda rowfree,x
        beq @down
@take:  dec rowfree,x
        dec spare
        txa
        asl
        asl
        asl
        tax
@f:     lda sref,x
        beq @got
        inx
        bra @f
@none:  sec
        rts
@got:   inc sref,x
        ldy tcell
        lda heads,y
        sta snext,x
        txa
        sta heads,y
        lda tw
        sta slo,x
        lda thi
        sta shi,x
        jsr tile_up
        jmp block_up

.bss
tile_copy: .res 8               ; tia, its source set by tile_up
.segment "RODATA"
tile_copy_rom: tia $C000, VDC_LO, 16
        rts
.segment "CODE"

; tile thi, tw into slot X (planes 2 and 3)
tile_up:
        lda thi
        sta t0+1                ; its place: (tile - 1) * 16 from the level's first
        lda spins
        cmp tw
        lda spins+1
        sbc thi
        bcc @same
        lda spin_add            ; one that turns: as it is now
        clc
        adc tw
        tay
        lda spin_add+1
        adc thi
        sta t0+1
        tya
        bra @n
@same:  lda tw
@n:     cmp #0
        bne :+
        dec t0+1
:       dea
        tay
        asl t0+1                ; (its high part: at most 15)
        asl t0+1
        asl t0+1
        asl t0+1
        lsr
        lsr
        lsr
        lsr
        ora t0+1
        sta t0+1
        tya
        asl
        asl
        asl
        asl
        clc
        adc lv_tiles+1
        sta t0
        lda t0+1
        adc lv_tiles+2
        tay
        and #$1F
        ora #$C0
        sta t0+1
        tya
        lsr
        lsr
        lsr
        lsr
        lsr
        clc
        adc lv_tiles
        tam #1<<6
        st0 #$00                ; planes 2 and 3 are the tile's words 8 to 15
        lda slot_lo,x
        ora #8
        sta a:VDC_LO
        lda slot_hi,x
        sta a:VDC_HI
        st0 #$02
        lda mirror
        bne @rev
        lda t0
        sta tile_copy+1
        lda t0+1
        sta tile_copy+2
        jmp tile_copy
@rev:   cly
        phx
@r:     lda (t0),y
        tax
        lda reverse,x
        sta a:VDC_LO
        iny
        lda (t0),y
        tax
        lda reverse,x
        sta a:VDC_HI
        iny
        cpy #16
        bne @r
        plx
        rts

block_up:
        lda block_lo,x          ; its block gets the piece of background of its cell
        sta b0
        lda block_hi,x
        sta b0+1
        lda tcell
        asl
        asl
        asl
        asl
        ldy #9
        sta (b0),y
        lda tcell
        lsr
        lsr
        lsr
        lsr
        clc
        adc #>pieces
        iny
        sta (b0),y
        lda tcell
        cmp #48
        bcs @still
        lda #$03                ; st0 #0: it is refreshed
        sta (b0)
        ldy #1
        cla
        sta (b0),y
        clc
        rts
@still: st0 #$00
        lda slot_lo,x
        sta a:VDC_LO
        lda slot_hi,x
        sta a:VDC_HI
        st0 #$02
.repeat 8
        st1 #<STILL
        st2 #>STILL
.endrepeat
        clc
        rts

; one place less shows slot X
.macro unref
        .local @x
        dec sref,x
        bne @x
        jsr free_slot
@x:
.endmacro
free_slot:
        phy
        lda block_lo,x
        sta b0
        lda block_hi,x
        sta b0+1
        ldy #9                  ; its cell, from the address of its piece
        lda (b0),y
        lsr
        lsr
        lsr
        lsr
        sta t0
        iny
        lda (b0),y
        sec
        sbc #>pieces
        asl
        asl
        asl
        asl
        ora t0
        tay
        lda #$80                ; bra to the next block
        sta (b0)
        phy
        txa
        lsr
        lsr
        lsr
        tay
        lda rowfree,y
        ina
        sta rowfree,y
        inc spare
        ldy #1
        lda #BLOCK - 2
        sta (b0),y
        ply
        stx t0                  ; out of its cell's list
        lda heads,y
        cmp t0
        beq @first
@w:     tay
        lda snext,y
        cmp t0
        bne @w
        lda snext,x
        sta snext,y
        ply
        rts
@first: lda snext,x
        sta heads,y
        ply
        rts

; level column tx comes in
add_col:
        jsr col_ptr
        lda lv_cells
        map 4
        jsr bat_col
        lda wt
        sta ty
        tax
        lda row6,x
        sta y6
        stz ci
@r:     jsr fetch
        jsr resolve
        ldx ci
        lda out
        sta column,x
        inx
        lda out+1
        sta column,x
        inx
        stx ci
        inc ty
        ldx y6
        inx
        cpx #6
        bne :+
        clx
:       stx y6
        lda ci
        cmp #WIN * 2
        bne @r

        st0 #$05                ; written downwards; the map goes round after 64 rows
        st2 #$10
        lda wt
        and #63
        jsr map_at
        lda #<column
        sta BLANK + 1
        lda #>column
        sta BLANK + 2
        lda wt
        and #63
        eor #$FF
        sec
        adc #64                 ; rows until then
        cmp #WIN
        bcs @one
        sta n
        asl
        sta BLANK + 5
        jsr BLANK
        cla
        jsr map_at
        lda n
        asl
        clc
        adc #<column
        sta BLANK + 1
        lda #>column
        adc #0
        sta BLANK + 2
        lda #WIN
        sec
        sbc n
        bra @p
@one:   lda #WIN
@p:     asl
        sta BLANK + 5
        jsr BLANK
        st0 #$05
        st2 #$00
        rts
BLANK = ram + (column_copy - pass_rom)

; the VDC writes at map row A, column bc
map_at: stz t0+1
        lsr
        ror t0+1
        lsr
        ror t0+1
        tax
        lda t0+1
        ora bc
        st0 #$00
        sta a:VDC_LO
        stx a:VDC_HI
        st0 #$02
        rts
; ... reads
read_at:
        stz t0+1
        lsr
        ror t0+1
        lsr
        ror t0+1
        tax
        lda t0+1
        ora bc
        st0 #$01
        sta a:VDC_LO
        stx a:VDC_HI
        st0 #$02
        rts

; level column tx is out of the window: its slots
drop_col:
        jsr bat_col
        st0 #$05
        st2 #$10
        lda wt
        and #63
        sta n
        jsr read_at
        ldy #WIN
@r:     ldx a:VDC_LO
        lda a:VDC_HI
        and #$0F
        cmp #>(V_SLOTS >> 4)
        bne :+
        unref
:       inc n
        lda n
        cmp #64
        bne :+
        stz n
        cla
        jsr read_at
:       dey
        bne @r
        st0 #$05
        st2 #$00
        rts

; row A leaves the window, comes in
drop_row:
        sta ty
        jsr row_span
        lda ty
        and #63
        sta ty
        jsr read_at
@c:     ldx a:VDC_LO
        lda a:VDC_HI
        and #$0F
        cmp #>(V_SLOTS >> 4)
        bne :+
        unref
:       lda bc                  ; the map goes round
        ina
        and #63
        sta bc
        bne :+
        lda ty
        jsr read_at
:       dec n
        bne @c
        rts
ROWBUF = column
add_row:
        jsr row_start
        tax
        lda row6,x
        sta y6
        lda lv_cells
        map 4
        jsr row_span
        ldy #2                  ; the words in the order of the map
        cla
        ldx mirror
        beq :+
        lda n
        dea
        asl
        ldy #<-2
:       sta ci
        sty rstep
        jsr col_ptr
        bra @t
@c:     lda tx
        lsr
        bcs @t                  ; (the same level column)
        jsr col_ptr
@t:     jsr bat_col
        jsr fetch
        jsr resolve
        ldx ci
        lda out
        sta ROWBUF,x
        lda out+1
        sta ROWBUF+1,x
        txa
        clc
        adc rstep
        sta ci
        jsr row_next
        bcc @c
        jsr row_span
        lda ty
        and #63
        sta ty
        jsr map_at
        clx
@w:     lda ROWBUF,x
        sta a:VDC_LO
        inx
        lda ROWBUF,x
        sta a:VDC_HI
        inx
        lda bc
        ina
        and #63
        sta bc
        bne :+
        phx
        lda ty
        jsr map_at
        plx
:       dec n
        bne @w
        rts
; how many tiles a row of the window has: n; bc: the first one's column in the map
row_span:
        lda cr
        sec
        sbc cl
        ina
        sta n
        lda cl
        ldx mirror
        beq :+
        lda cr
:       and #63
        eor mirror
        sta bc
        rts
row_start:
        sta ty
        ldx cl
        stx tx
        ldx cl+1
        stx tx+1
        rts
row_next:
        lda tx
        cmp cr
        bne :+
        lda tx+1
        cmp cr+1
        bne :+
        sec
        rts
:       inc tx
        bne :+
        inc tx+1
:       clc
        rts

; a brick has broken: only background from here on in the 2 x 2 tiles of cell _brick_x, _brick_y
.export _brick, _brick_x, _brick_y
.bss
_brick:   .res 1
_brick_x: .res 2
_brick_y: .res 1
.segment "CODE"
brick_out:
        stz _brick
        lda _brick_x
        asl
        sta tx
        lda _brick_x+1
        rol
        sta tx+1
        jsr @col
        inc tx
@col:   lda cr                  ; in the window?
        cmp tx
        lda cr+1
        sbc tx+1
        bcc @x
        lda _brick_y
        asl
        sta ty
        jsr bat_col
        jsr @tile
        inc ty
@tile:  lda ty
        sec
        sbc wt
        cmp #WIN
        bcs @x
        lda ty
        and #63
        tax
        lda row6,x
        clc
        adc tc
        sta out
        txa
        jsr read_at
        ldx a:VDC_LO
        lda a:VDC_HI
        and #$0F
        cmp #>(V_SLOTS >> 4)
        bne :+
        unref
:       lda ty
        and #63
        jsr map_at
        lda out
        sta a:VDC_LO
        lda #>(V_SKY >> 4)
        sta a:VDC_HI
@x:     rts

clear_slots:
        clx
@b:     stz sref,x
        lda block_lo,x
        sta b0
        lda block_hi,x
        sta b0+1
        lda #$80
        sta (b0)
        ldy #1
        lda #BLOCK - 2
        sta (b0),y
        inx
        bne @b
        inc sref                ; (0 is no slot)
        ldx #31
        lda #8
@f:     sta rowfree,x
        dex
        bpl @f
        dec rowfree
        lda #255
        sta spare
        ldx #63
@h:     stz heads,x
        dex
        bpl @h
        rts

; ---------------------------------------------------------------- colours

hue_start:
        lda lv_hues
        sta hue_b
        lda lv_hues+1
        sta hue
        lda lv_hues+2
        ora #$40
        sta hue+1
hue_when:
        lda hue_b
        map 2
        lda (hue)
        sta hue_x
        ldy #1
        lda (hue),y
        sta hue_x+1
        rts
; the colour steps the picture has reached go to `now`, then to `colours`
new_colours:
        lda cam
        cmp hue_x
        lda cam+1
        sbc hue_x+1
        bcs @step
        rts
@step:  lda hue_b               ; a step: x, how many change, for each: its number * 2 + the colour's bit 8, the rest
        map 2
        ldy #2
        lda (hue),y
        sta n
        lda #3
@k:     clc
        adc hue
        sta hue
        bcc :+
        inc hue+1
:       lda (hue)
        and #$3E
        tax
        lda (hue)
        and #1
        sta now+1,x
        ldy #1
        lda (hue),y
        sta now,x
        lda #2
        dec n
        bne @k
        clc
        adc hue
        sta hue
        lda hue+1
        adc #0
        cmp #$60
        bcc :+
        sbc #$20
        inc hue_b
:       sta hue+1
        jsr hue_when
        lda cam                 ; more of them?
        cmp hue_x
        lda cam+1
        sbc hue_x+1
        bcs @step
        lda lv_pals             ; colour k of the palettes is number lv_pals[k] / 2 of `now`
        map 4
        lda lv_pals+1
        sta t0
        lda lv_pals+2
        ora #$80
        sta t0+1
        lda lv_pal+1            ; colours of all the palettes together (at most 240)
        lsr
        lda lv_pal
        ror
        sta n
        clx
        cly
@c:     phy
        lda (t0),y
        tay
        lda now,y
        sta colours,x
        inx
        lda now+1,y
        sta colours,x
        inx
        ply
        iny
        cpy n
        beq @all
        cpy #128
        bne @c
@d:     phy                     ; from colour 128 on
        lda (t0),y
        tay
        lda now,y
        sta colours + 256,x
        inx
        lda now+1,y
        sta colours + 256,x
        inx
        ply
        iny
        cpy n
        bne @d
@all:   lda #1
        sta hue_new
@x:     rts
colours_up:                     ; (the picture is off)
        lda lv_pal
        sta COLOUR + 5
        lda lv_pal+1
        sta COLOUR + 6
        stz VCE_ADDR
        stz VCE_ADDR+1
        jsr COLOUR
        stz hue_new
        rts
COLOUR = ram + (colour_copy - pass_rom)

; ---------------------------------------------------------------- the picture's interrupt

vdc_irq:
        pha
        lda a:VDC_AR
        bit #$20
        bne @end
        lda plain
        beq @level
        st0 #$07                ; a screen's lower part
        lda _split_x
        sta a:VDC_LO
        lda _split_x+1
        and #1
        sta a:VDC_HI
        st0 #$02
        pla
        rti
@level: lda ready               ; the beam has reached the ground: the next picture's tiles, if it is
        beq @x                  ; worked out already
        lda #%00000011          ; the end of the picture comes in between: `poll` sees to it
        sta IRQ_OFF
        cli                     ; (and the music)
        phx
        phy
        inc early
        jsr sky
        jsr run_pass
        sei
        lda #%00000001
        sta IRQ_OFF
        lda shown
        bne @done
        ply
        plx
@x:     pla
        rti

@end:   lda ready
        bne @go
        inc drops               ; `main` is still busy with the next frame
        pla
        rti
@go:    phx
        phy
        jsr show_picture
        lda plain
        beq :+
        st0 #$02
        bra @done
:
        lda early
        bne @done
        cli
        jsr sky
        jsr run_pass
@done:
pass_over:
        stz early
        stz shown
        stz ready
        inc seed
        lda #1
        sta flag
        ply
        plx
        pla
        rti
.bss
_split:  .res 2
_split_x: .res 2
plain:  .res 1                  ; no level: nothing to refresh
.export _plain = plain
.segment "CODE"

; the slots' blocks, 32 at a time, from the picture's first row on; is the picture over?
run_pass:
        ldy #8
        lda first
        asl
        tax
@g:     phx
        phy
        jsr @go
        jsr poll                ; (may change X and Y)
        ply
        plx
        inx
        inx
        cpx #16
        bne :+
        clx
:       dey
        bne @g
        rts
@go:    jmp (group_at,x)

poll_0: rts
poll:   lda a:VDC_AR
        bit #$20
        beq poll_0
        inc shown
show_picture:
        st0 #$07
        lda scx
        sta a:VDC_LO
        lda scx+1
        and #1
        sta a:VDC_HI
        st0 #$08
        lda scy
        sta a:VDC_LO
        lda scy+1
        sta a:VDC_HI
        st0 #$06                ; the line the ground starts on; not below the picture, where it
        lda lv_rows             ; would come in the middle of `pass`
        stz sh
        asl
        rol sh
        asl
        rol sh
        asl
        rol sh
        clc
        adc #64
        bcc :+
        inc sh
:       sec
        sbc camy
        tax
        lda sh
        sbc camy+1
        cpx #<(64 + 216)
        tay
        sbc #>(64 + 216)
        bcs @no
        lda plain
        beq :+
@no:    clx
        cly
        lda plain
        beq :+
        ldx _split
        ldy _split+1
:       txa
        sta a:VDC_LO
        tya
        sta a:VDC_HI
        lda plain
        bne :+
        stz VCE_ADDR            ; the bars above and below the picture: black
        lda #1
        sta VCE_ADDR+1
        stz VCE_DATA
        stz VCE_DATA+1
:       lda hue_new
        beq poll_x
        stz VCE_ADDR
        stz VCE_ADDR+1
        phx
        jsr COLOUR
        plx
        stz hue_new
poll_x: rts
.segment "CODE"

; the plain background's own 48 tiles
sky:
.repeat 48, i
        st0 #$00
        st1 #<(V_SKY + i * 16)
        st2 #>(V_SKY + i * 16)
        st0 #$02
        tia pieces + i * 16, VDC_LO, 16
.endrepeat
        rts

pass_rom:                       ; block moves that get their addresses in RAM
strip_copy:
        tii $4000, pieces, 96
        rts
column_copy:
        tia column, VDC_LO, WIN * 2
        rts
colour_copy:
        tia colours, VCE_DATA, 256
        rts
pass_end:

make_pass:
        clx
@b:     lda block_lo,x
        sta b0
        lda block_hi,x
        sta b0+1
        ldy #BLOCK - 1
@c:     lda block_rom,y
        sta (b0),y
        dey
        bpl @c
        ldy #3
        lda slot_lo,x
        sta (b0),y
        ldy #5
        lda slot_hi,x
        sta (b0),y
        txa
        and #31
        cmp #31
        bne :+
        ldy #BLOCK              ; after every 32 slots
        lda #$60
        sta (b0),y
:       inx
        bne @b
        rts
block_rom:
        bra block_rom + BLOCK
        st1 #0
        st2 #0
        st0 #$02
        tia pieces, VDC_LO, 16

; ---------------------------------------------------------------- set-up, pad

vdc_setup:
        clx
@v:     lda vdc_regs,x
        cmp #$FF
        beq @vd
        sta a:VDC_AR
        lda vdc_regs+1,x
        sta a:VDC_LO
        lda vdc_regs+2,x
        sta a:VDC_HI
        inx
        inx
        inx
        bra @v
@vd:    rts

read_pad:
        lda #1
        sta JOY
        lda #3
        sta JOY
        pha
        pla
        lda #1
        sta JOY
        pha
        pla
        lda JOY
        and #$0F
        sta t0
        stz JOY
        pha
        pla
        lda JOY
        asl
        asl
        asl
        asl
        ora t0
        eor #$FF
        tax
        eor held
        stx held
        and held
        sta pad
        rts

none:   rti

.segment "RODATA"
vdc_regs:                       ; the picture as in jukebox.s; map 64 x 64; sprites fetched every frame
        .byte $05, $00, $00,  $06, $00, $00,  $07, $00, $00,  $08, $00, $00
        .byte $09, $50, $00,  $0A, $02, $02,  $0B, $1F, $04,  $0C, $02, $17
        .byte $0D, $DF, $00,  $0E, $03, $00,  $0F, $10, $00,  $13, <V_SATB, >V_SATB
        .byte $FF

.segment "VECTORS"
        .word none, vdc_irq, mus_irq, none, reset
