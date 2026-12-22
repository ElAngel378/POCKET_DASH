; Music test: every song, with plain or smoothed waves.
;   UP / DOWN choose, I or RUN play, II stop, SELECT plain / smooth, LEFT / RIGHT a page

.setcpu "huc6280"
.include "pce.inc"
.import mus_init, mus_play, mus_stop, mus_irq
.importzp mus_vol, mus_ended
.import names_lo, names_hi, font
.include "songs.inc"            ; SONGS

TILES  = $100                   ; first tile of the font; solid blocks follow it
BLOCKS = TILES + 40
TOP    = 2

.zeropage
frame:  .res 1
pad:    .res 1                  ; new presses: RUN SEL II I / LEFT DOWN RIGHT UP
held:   .res 1
rep:    .res 1
cursor: .res 1
playing:.res 1                  ; $FF = none
smooth: .res 1
p:      .res 2
row:    .res 1
pal:    .res 1
n:      .res 1
tmp2:   .res 1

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
        lda #%00000101          ; only the picture and the timer interrupt
        sta IRQ_OFF
        lda #%00000001
        sta IRQ_OFF
        lda a:VDC_AR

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
@vd:    stz VCE_CTRL
        stz VCE_ADDR
        stz VCE_ADDR+1
        tia palettes, VCE_DATA, palettes_end - palettes

        vreg $00, $0000         ; an empty map
        st0 #$02
        ldx #4
        cly
@m:     st1 #<TILES
        st2 #>TILES
        iny
        bne @m
        dex
        bne @m

        vreg $00, TILES * 16
        st0 #$02
        lda #<font
        sta p
        lda #>font
        sta p+1
        ldx #39
@f:     cly
@f1:    lda (p),y
        sta a:VDC_LO
        iny
        lda (p),y
        sta a:VDC_HI
        iny
        cpy #16
        bne @f1
        ldy #8
@f2:    st1 #0
        st2 #0
        dey
        bne @f2
        lda p
        clc
        adc #16
        sta p
        bcc :+
        inc p+1
:       dex
        bne @f

        vreg $00, BLOCKS * 16   ; meter pieces: none, the lower half, all
        st0 #$02
        clx
@b:     st1 #0                  ; in the bright colour
        lda blocks,x
        sta a:VDC_HI
        inx
        cpx #48
        bne @b

        lda #1                  ; the border is colour 256
        stz VCE_ADDR
        sta VCE_ADDR+1
        lda palettes
        sta VCE_DATA
        lda palettes+1
        sta VCE_DATA+1
        jsr mus_init
        lda #$FF
        sta playing
        lda #1
        sta smooth
        jsr draw_all
        vreg $05, $0088         ; background on, interrupt at the end of the picture
        cli

main:   lda frame
@w:     cmp frame
        beq @w
        jsr meter
        jsr read_pad
        lda pad
        beq main
        bbs0 pad, @up
        bbs2 pad, @down
        bbs1 pad, @pgdn
        bbs3 pad, @pgup
        bbs4 pad, @play
        bbs7 pad, @play
        bbs5 pad, @stop
        lda smooth              ; SELECT: the same song with the other waves
        eor #1
        sta smooth
        lda playing
        bmi @redraw
        jsr start
        bra @redraw
@up:    lda cursor
        bne :+
        lda #SONGS
:       dea
        bra @move
@down:  lda cursor
        ina
        cmp #SONGS
        bcc @move
        cla
        bra @move
@pgup:  lda cursor
        sec
        sbc #8
        bcs @move
        cla
        bra @move
@pgdn:  lda cursor
        clc
        adc #8
        cmp #SONGS
        bcc @move
        lda #SONGS - 1
@move:  sta cursor
        bra @redraw
@play:  lda cursor
        sta playing
        jsr start
        bra @redraw
@stop:  sei
        jsr mus_stop
        cli
        lda #$FF
        sta playing
@redraw:
        jsr draw_all
        bra main

start:  ldx smooth
        clc
        adc set_first,x
        sei
        jsr mus_play
        cli
        rts
set_first: .byte 0, SONGS

draw_all:
        ldx #<title
        ldy #>title
        lda #0
        sta row
        lda #$30
        jsr text
        stz n
@s:     lda n
        clc
        adc #TOP
        sta row
        ldy n
        ldx names_lo,y
        lda names_hi,y
        tay
        lda #$00                ; plain, chosen, playing
        pha
        lda n
        cmp playing
        bne :+
        pla
        lda #$20
        pha
:       lda n
        cmp cursor
        bne :+
        pla
        lda #$10
        pha
:       pla
        jsr text
        inc n
        lda n
        cmp #SONGS
        bne @s
        lda #SONGS + TOP + 1
        sta row
        ldx #<t_plain
        ldy #>t_plain
        lda smooth
        beq :+
        ldx #<t_smooth
        ldy #>t_smooth
:       lda #$20
        jmp text

; the string at X (low) Y (high) on line `row`, A = palette << 4
text:   stx p
        sty p+1
        ora #>TILES
        sta pal
        st0 #$00
        stz tmp2
        lda row
        lsr
        ror tmp2
        lsr
        ror tmp2
        lsr
        ror tmp2
        pha
        lda tmp2
        ora #2
        sta a:VDC_LO
        pla
        sta a:VDC_HI
        st0 #$02
        cly
@c:     lda (p),y
        cmp #$FF
        beq @e
        sta a:VDC_LO
        lda pal
        sta a:VDC_HI
        iny
        bra @c
@e:     rts

; Neither interrupt writes to the VDC, so nothing here blocks them: a late music tick clicks.
; four bars, one a channel, two steps a tile
meter:  vreg $05, $0888         ; the map is written downwards
        clx
@ch:    txa
        lsr
        clc
        adc #26 + 3 * 32
        st0 #$00
        sta a:VDC_LO
        st2 #0
        st0 #$02
        lda mus_vol,x
        bmi :+
        cla
:       and #$1F
        sta n                   ; full at 31, empty at 0
        ldy #30
@r:     tya
        cmp n
        bcs @none
        ina
        cmp n
        bcs @half
        lda #<(BLOCKS + 2)
        bra @put
@half:  lda #<(BLOCKS + 1)
        bra @put
@none:  lda #<BLOCKS
@put:   sta a:VDC_LO
        st2 #>(BLOCKS + $2000)
        dey
        dey
        bpl @r
        inx
        inx
        cpx #8
        bne @ch
        vreg $05, $0088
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
        sta tmp2
        stz JOY
        pha
        pla
        lda JOY
        asl
        asl
        asl
        asl
        ora tmp2
        eor #$FF
        tax
        eor held
        beq @same
        stx tmp2                ; pressed since the last frame
        and tmp2
        sta pad
        stx held
        lda #20
        sta rep
        rts
@same:  stz pad
        dec rep
        bne @x
        txa                     ; the directions repeat
        and #$0F
        sta pad
        lda #5
        sta rep
@x:     rts

vdc_irq:
        pha
        lda a:VDC_AR
        inc frame
        pla
        rti
none:   rti

.segment "RODATA"
vdc_regs:
        .byte $05, $00, $00,  $06, $00, $00,  $07, $00, $00,  $08, $00, $00
        .byte $09, $00, $00,  $0A, $02, $02,  $0B, $1F, $04,  $0C, $02, $17
        .byte $0D, $DF, $00,  $0E, $03, $00,  $0F, $00, $00,  $FF

.define RGB(r,g,b) ((g) << 6 | (r) << 3 | (b))
.macro pal4 c1, c2, c3
        .word RGB(0,0,2), c1, c2, c3
        .res 24, 0
.endmacro
palettes:
        pal4 RGB(1,1,3), RGB(4,5,6), RGB(6,6,7)
        pal4 RGB(3,2,0), RGB(7,6,1), RGB(7,7,2)
        pal4 RGB(0,2,1), RGB(2,7,2), RGB(4,7,3)
        pal4 RGB(1,1,4), RGB(3,6,7), RGB(5,7,7)
palettes_end:

blocks: .res 16, 0
        .res 5, 0
        .byte $7E, $7E, $7E
        .res 8, 0
        .byte 0, $7E, $7E, $7E, 0, $7E, $7E, $7E
        .res 8, 0

.segment "VECTORS"
        .word none, vdc_irq, mus_irq, none, reset
