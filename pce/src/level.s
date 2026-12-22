; Scrolling test: a level goes by with its music, no player yet.
;   UP / DOWN move the picture, I pause, II meters on / off, RUN from the start
;
; The data comes from tools/level_compile.py, which explains the tiles: bit planes 0 and 1 hold the
; background behind an object and are rewritten every frame (`pass`), planes 2 and 3 the object.
; `pass` is one block of instructions a slot, made in RAM: it has to stay ahead of the beam.
;
; One frame: `main` works the next one out and writes what is still off the screen (new columns), then
; sets `ready`. `pass` then runs from the line on which the ground begins (nothing below it changes), or else
; when the picture ends, from the top of the level to the bottom: it has to stay ahead of the beam once the
; next picture has begun. If `main` was not
; ready the old picture stays: a dropped frame. Only one of the two uses the VDC at any time.

.setcpu "huc6280"
.include "pce.inc"
.include "level.inc"            ; sizes, banks and VRAM places, from build_level.py
.import mus_init, mus_play, mus_stop, mus_irq
.import strip_lo, strip_hi, blank, slot_lo, slot_hi, block_lo, block_hi, piece_lo, piece_hi, sprites, sprites_end

SPEED   = 714                   ; 1/256 pixels a frame
BLOCK   = 15                    ; bytes of a slot in `pass`: st0 #0, st1, st2 (the address), st0 #2, tia
PART    = 196                   ; the wait loop's delay: 1 % of a frame a round

.zeropage
flag:    .res 1                 ; the picture's interrupt has been
ready:   .res 1
pad:     .res 1                 ; new presses: RUN SEL II I / LEFT DOWN RIGHT UP
held:    .res 1
cam:     .res 2                 ; the picture's left edge in the level
sub:     .res 1
run:     .res 2                 ; pixels the player has come
camy:    .res 2
drift:   .res 1                 ; pixels the background has moved
bx:      .res 1                 ; the background in its tiles: right, down
by:      .res 1
col:     .res 2                 ; next column to write
str:     .res 2                 ; ... its bytes, in pages 4 and 5
str_b:   .res 1
hue:     .res 2                 ; next colour step, in pages 4 and 5
hue_b:   .res 1
hue_x:   .res 2
hue_new: .res 1
top:     .res 1                 ; first and last map row on the screen
bottom:  .res 1
paused:  .res 1
meters:  .res 1
over:    .res 1                 ; frames since the end
idle:    .res 1                 ; free hundredths of this frame
sum:     .res 2
most:    .res 1
count:   .res 1
drops:   .res 1
early:   .res 1                 ; `pass` ran before the picture was over
shown:   .res 1                 ; ... and `poll` has moved the picture
n:       .res 1
t0:      .res 2
b0:      .res 2                 ; a slot's block in `pass`
old_top: .res 1
t1:      .res 2
.export pieces, pass
.exportzp cam, camy, idle, drops, ready, most, held

.bss
column:  .res MAP_ROWS * 2
colours: .res PAL_BYTES
pieces:  .res 48 * 16           ; this frame's background, 16 bytes a cell
cell:    .res 256               ; of each slot, $FF = nothing to refresh
first:   .res 256               ; map rows a slot is used in
last:    .res 256
ram:     .res 32                ; pass_rom's copy
pass:    .res 256 * BLOCK + 8 * 3 + 1    ; (a call of `poll` after every 32 slots)
satb:    .res 8 * 8

.macro vreg r, v
        st0 #r
        st1 #<(v)
        st2 #>(v)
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
        lda #STRIP_BANK
        tam #1<<2
        ina
        tam #1<<3
        lda #TILE_BANK
        tam #1<<6
        tii pass_rom, ram, pass_end - pass_rom
        jsr mus_init
        lda #1
        sta meters

start:  sei                     ; the level from its first column, with the picture off
        ldx #$FF
        txs
        lda a:VDC_AR
        jsr mus_stop
        jsr vdc_setup
        jsr make_pass
        ldx #$FF
@c:     lda #$FF
        sta cell,x
        dex
        bne @c
        sta cell
        sta old_top             ; (none: every slot is looked at)
        stz cam
        stz cam+1
        stz sub
        stz run
        stz run+1
        stz drift
        stz col
        stz col+1
        stz over
        stz paused
        stz most
        stz drops
        stz sum
        stz sum+1
        stz ready
        lda #<CAM_BOTTOM
        sta camy
        lda #>CAM_BOTTOM
        sta camy+1
        lda #16
        sta count
        lda #$80
        sta str+1
        sta hue+1
        stz str
        stz hue
        lda #COLUMN_BANK
        sta str_b
        lda #HUE_BANK
        sta hue_b
        jsr hue_when
        jsr new_colours
@fill:  jsr new_column
        lda col
        cmp #35
        bne @fill
        jsr places
        jsr draw_meters
        lda #1
        sta ready
        lda a:VDC_AR
        vreg $05, $00CC         ; background, sprites, interrupts at the ground and at the end of the picture
        stz early
        stz shown
        stz flag
        cli
@first: lda flag                ; the first picture is up: the music starts with it
        beq @first
        sei
        lda #SONG
        jsr mus_play
        cli
        bra work

; ---------------------------------------------------------------- one frame

main:   stz idle
@w:     ldx #PART
@d:     dex
        bne @d
        lda flag
        bne work
        inc idle
        bra @w
work:   stz flag
        jsr read_pad
        lda pad
        bit #$80
        beq :+
        jmp start
:       bit #$10
        beq :+
        lda paused
        eor #1
        sta paused
        jsr hush
        lda pad
:       bit #$20
        beq :+
        lda meters
        eor #1
        sta meters
        jsr draw_meters
:       jsr look_up_down
        lda paused
        bne @still
        jsr move
@still: jsr places
        jsr new_colours
        lda col                 ; a column comes into the map 34 before the picture's own
        sec
        sbc #34
        sta t0
        lda col+1
        sbc #0
        sta t0+1
        lda cam+1               ; cam / 8
        sta t1+1
        lda cam
        lsr t1+1
        ror
        lsr t1+1
        ror
        lsr t1+1
        ror
        sec
        sbc t0
        lda t1+1
        sbc t0+1
        bcc @no
        jsr new_column
@no:    jsr meter
        lda #1
        sta ready
        bra main

hush:   beq @on                 ; pause: the timer stops, and all channels go quiet
        stz TMR_ON
        stz PSG_MAIN
        rts
@on:    lda #$FF
        sta PSG_MAIN
        lda #1
        sta TMR_ON
        rts

look_up_down:
        lda held
        bit #$01
        beq @down
        lda camy
        ora camy+1
        beq @x
        lda camy
        sec
        sbc #2
        sta camy
        bcs @x
        dec camy+1
@x:     rts
@down:  bit #$04
        beq @x
        lda camy
        cmp #<CAM_BOTTOM
        lda camy+1
        sbc #>CAM_BOTTOM
        bcs @x
        lda camy
        clc
        adc #2
        sta camy
        bcc @x
        inc camy+1
        rts

move:   lda cam                 ; at the end: two seconds, then again
        cmp #<CAM_END
        lda cam+1
        sbc #>CAM_END
        bcc @go
        inc over
        lda over
        cmp #120
        bne @x
        jmp start
@x:     rts
@go:    lda sub
        clc
        adc #<SPEED
        sta sub
        lda run
        adc #>SPEED
        sta run
        bcc :+
        inc run+1
:       lda run                 ; the picture starts moving when the player is PLAYER_X in
        sec
        sbc #PLAYER_X
        tax
        lda run+1
        sbc #0
        bcc @x
        stx cam
        sta cam+1
        inc drift
        cpx #<CAM_END
        sbc #>CAM_END
        bcc @x
        lda #<CAM_END
        sta cam
        lda #>CAM_END
        sta cam+1
        rts

; where each of the 48 pieces of background is in the strips this frame, and the rows on the screen
places: lda drift
        sec
        sbc cam
        and #$3F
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
        lda t0                  ; (at most 160)
@mod:   cmp #48
        bcc @m
        sbc #48
        bra @mod
@m:     eor #$FF
        sec
        adc #48
        cmp #48
        bne :+
        cla
:       sta by
        lda #<pieces            ; eight strips of 48 rows, each from its row `by` on
        sta ram + (strip_copy - pass_rom) + 3
        lda #>pieces
        sta ram + (strip_copy - pass_rom) + 4
        ldy bx
@i:     lda by
        asl
        clc
        adc strip_lo,y
        sta ram + (strip_copy - pass_rom) + 1
        lda strip_hi,y
        adc #0
        sta ram + (strip_copy - pass_rom) + 2
        jsr ram + (strip_copy - pass_rom)
        lda ram + (strip_copy - pass_rom) + 3
        clc
        adc #96
        sta ram + (strip_copy - pass_rom) + 3
        bcc :+
        inc ram + (strip_copy - pass_rom) + 4
:       tya
        clc
        adc #8
        and #$3F
        tay
        cmp bx
        bne @i

        lda camy+1
        lsr
        lda camy
        ror
        lsr
        lsr
        sta top
        clc
        adc #SCREEN_ROWS
        sta bottom
        lda top                 ; other rows on the screen: other slots to refresh
        cmp old_top
        beq @x
        sta old_top
        clx
@a:     lda cell,x
        cmp #$FF
        beq :+
        jsr show
:       inx
        bne @a
@x:     rts

; slot X was loaded: its block gets the piece of background of its cell
show_new:
        ldy cell,x
        cpy #$FF
        beq show
        lda block_lo,x
        sta b0
        lda block_hi,x
        sta b0+1
        lda piece_lo,y
        phy
        ldy #9
        sta (b0),y
        ply
        lda piece_hi,y
        ldy #10
        sta (b0),y
; slot X is refreshed (its block begins with st0 #0) if it is in use and on the screen, or skipped
show:   lda block_lo,x
        sta b0
        lda block_hi,x
        sta b0+1
        ldy #1
        lda cell,x
        cmp #$FF
        beq @no
        lda last,x
        cmp top
        bcc @no
        lda first,x
        cmp bottom
        bcs @no
        lda #$03
        sta (b0)
        cla
        sta (b0),y
        rts
@no:    lda #$80                ; bra to the next block
        sta (b0)
        lda #BLOCK - 2
        sta (b0),y
        rts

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
        inx
        bne @b
        ldx #7 * 3              ; after every 32 slots
@p:     lda polls,x
        sta b0
        lda polls+1,x
        sta b0+1
        lda #$20                ; jsr
        sta (b0)
        ldy #1
        lda #<poll
        sta (b0),y
        iny
        lda #>poll
        sta (b0),y
        dex
        dex
        dex
        bpl @p
        lda #$60                ; rts
        sta pass + 256 * BLOCK + 8 * 3
        rts
polls:
.repeat 8, i
        .word pass + (i + 1) * 32 * BLOCK + i * 3
        .byte 0
.endrepeat
block_rom:
        bra block_rom + BLOCK
        st1 #0
        st2 #0
        st0 #$02
        tia pieces, VDC_LO, 16

; the next column: loads, then the map
new_column:
        lda col+1
        cmp #>WIDTH
        bcc :+
        lda col
        cmp #<WIDTH
        bcc :+
        rts
:       lda str_b
        tam #1<<4
        ina
        tam #1<<5
        cly
        lda (str),y             ; slots that are done
        iny
        sta n
        lda n
        beq @new
@gone:  lda (str),y
        iny
        tax
        lda #$FF
        sta cell,x
        phy
        jsr show
        ply
        dec n
        bne @gone
@new:   lda (str),y
        iny
        sta n
        lda n
        beq @map
@load:  lda (str),y
        iny
        tax
        lda (str),y
        iny
        sta cell,x
        lda (str),y
        iny
        sta first,x
        lda (str),y
        iny
        sta last,x
        st0 #$00                ; planes 2 and 3 are the tile's words 8 to 15
        lda slot_lo,x
        ora #8
        sta a:VDC_LO
        lda slot_hi,x
        sta a:VDC_HI
        st0 #$02
        lda (str),y             ; tile * 16 + $C000
        iny
        sta t0
        lda (str),y
        iny
        asl t0
        rol
        asl t0
        rol
        asl t0
        rol
        asl t0
        rol
        ora #$C0
        sta t0+1
        phy
        cly
@w:     lda (t0),y
        sta a:VDC_LO
        iny
        lda (t0),y
        sta a:VDC_HI
        iny
        cpy #16
        bne @w
        jsr show_new
        ply
        dec n
        bne @load
@map:   phy
        lda col                 ; plain background and ground
        and #7
        asl
        tax
        lda blank_at,x
        sta @t+1
        lda blank_at+1,x
        jsr copy_blank
        ply
@run:   lda (str),y
        iny
        cmp #$FF
        beq @put
        tax
        lda (str),y
        iny
        sta n
@cell:  lda (str),y
        iny
        sta column,x
        inx
        lda (str),y
        iny
        sta column,x
        inx
        dec n
        bne @cell
        bra @run
@t = ram + (blank_copy - pass_rom)
@put:   tya
        clc
        adc str
        sta str
        lda str+1
        adc #0
        cmp #$A0
        bcc :+
        sbc #$20
        inc str_b
:       sta str+1
        st0 #$05                ; the map is written downwards
        st2 #$10
        st0 #$00
        lda col
        and #63
        sta a:VDC_LO
        st2 #0
        st0 #$02
        tia column, VDC_LO, MAP_ROWS * 2
        st0 #$05
        st2 #$00
        inc col
        bne :+
        inc col+1
:       rts
copy_blank:
        sta ram + (blank_copy - pass_rom) + 2
        jmp ram + (blank_copy - pass_rom)
blank_at:
.repeat 8, i
        .word blank + i * MAP_ROWS * 2
.endrepeat

; the colour steps the picture has reached: the last of them goes to `colours`
hue_when:
        lda hue_b
        tam #1<<4
        ina
        tam #1<<5
        lda (hue)
        sta hue_x
        ldy #1
        lda (hue),y
        sta hue_x+1
        rts
new_colours:
        lda cam
        cmp hue_x
        lda cam+1
        sbc hue_x+1
        bcc @x
        lda hue_b
        tam #1<<4
        ina
        tam #1<<5
        ldy #2
@c:     lda (hue),y
        sta colours-2,y
        iny
        cpy #PAL_BYTES + 2
        bne @c
        lda #1
        sta hue_new
        lda hue
        clc
        adc #PAL_BYTES + 2
        sta hue
        lda hue+1
        adc #0
        cmp #$A0
        bcc :+
        sbc #$20
        inc hue_b
:       sta hue+1
        jsr hue_when
        bra new_colours
@x:     rts

; ---------------------------------------------------------------- the picture's interrupt

vdc_irq:
        pha
        lda a:VDC_AR
        bit #$20
        bne @end
        lda ready               ; the beam has reached the ground: the next picture's tiles, if it is
        beq @x                  ; worked out already
        lda #%00000011          ; the end of the picture comes in between: `poll` sees to it
        sta IRQ_OFF
        cli                     ; (and the music)
        phx
        phy
        inc early
        jsr sky
        jsr pass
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
        lda early
        bne @done
        cli
        jsr sky
        jsr pass
@done:
pass_over:
        stz early
        stz shown
        stz ready
        lda #1
        sta flag
        ply
        plx
        pla
        rti

; between the slots' blocks: is the picture over?
poll:   lda a:VDC_AR
        bit #$20
        beq poll_x
        inc shown
show_picture:
        st0 #$07
        lda cam
        sta a:VDC_LO
        lda cam+1
        and #1
        sta a:VDC_HI
        st0 #$08
        lda camy
        sta a:VDC_LO
        lda camy+1
        sta a:VDC_HI
        st0 #$06                ; the line the ground starts on; not below the picture, where it
        lda #<(GROUND_Y + 64)   ; would come in the middle of `pass`
        sec
        sbc camy
        tax
        lda #>(GROUND_Y + 64)
        sbc camy+1
        cpx #<(64 + 216)
        tay
        sbc #>(64 + 216)
        bcc :+
        clx
        cly
:       txa
        sta a:VDC_LO
        tya
        sta a:VDC_HI
        lda hue_new
        beq poll_x
        stz VCE_ADDR
        stz VCE_ADDR+1
        tia colours, VCE_DATA, PAL_BYTES
        stz hue_new
poll_x: rts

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
blank_copy:
        tii blank, column, MAP_ROWS * 2
        rts
pass_end:

; ---------------------------------------------------------------- set-up, meters, pad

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
@vd:    vreg $00, $0000         ; everything empty
        st0 #$02
        ldx #$80
        cly
@z:     st1 #0
        st2 #0
        iny
        bne @z
        dex
        bne @z
        lda #EXTRA_BANK         ; the ground's tiles, the meters' figures
        tam #1<<4
        ina
        tam #1<<5
        vreg $00, V_GROUND
        st0 #$02
        tia $8000, VDC_LO, GROUND_BYTES
        vreg $00, V_FIGURES
        st0 #$02
        tia $8000 + GROUND_BYTES, VDC_LO, FIGURE_BYTES
        stz VCE_ADDR            ; sprite colours
        lda #1
        sta VCE_ADDR+1
        tia sprites, VCE_DATA, sprites_end - sprites
        rts

; the free time of the frame that just ended, 16 frames together
meter:  lda #100
        sec
        sbc idle
        bcs :+
        cla
:       cmp most
        bcc :+
        cmp #100
        bcs :+
        ldx col                 ; (not the start)
        cpx #37
        bcc :+
        sta most
:       clc
        adc sum
        sta sum
        bcc :+
        inc sum+1
:       dec count
        bne @x
        lda #16
        sta count
        jmp draw_meters
@x:     rts

; CPU now, most, dropped frames
draw_meters:
        lda sum+1
        lsr
        ror sum
        lsr
        ror sum
        lsr
        ror sum
        lsr
        ror sum
        ldx sum
        stz sum
        stz sum+1
        cpx #100
        bcc :+
        ldx #99
:       tii sat_rom, satb, 64
        txa
        ldx #2 * 8
        jsr figure
        lda most
        ldx #5 * 8
        jsr figure
        lda drops
        cmp #100
        bcc :+
        lda #99
:       ldx #7 * 8
        jsr figure
        lda meters
        bne :+
        ldx #56
@h:     stz satb,x
        txa
        sec
        sbc #8
        tax
        bcs @h
:       vreg $00, V_SATB
        st0 #$02
        tia satb, VDC_LO, 64
        rts
; A = 0 to 99 in sprite X
figure: asl                     ; pattern numbers count half sprites
        clc
        adc #<(V_FIGURES >> 5)
        sta satb+4,x
        cla
        adc #>(V_FIGURES >> 5)
        sta satb+5,x
        rts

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

.macro sprite px, fig
        .word 64 + 8, 32 + px, (V_FIGURES >> 5) + fig * 2, $0080
.endmacro
sat_rom:
        sprite 8, 100           ; "CP" "U " nn "MA" "X " nn "DR" nn: see build_level.py
        sprite 24, 101
        sprite 40, 0
        sprite 64, 102
        sprite 80, 103
        sprite 96, 0
        sprite 120, 104
        sprite 144, 0

.segment "VECTORS"
        .word none, vdc_irq, mus_irq, none, reset
