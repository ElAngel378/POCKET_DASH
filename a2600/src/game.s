; Pocket Dash for the Atari 2600: Dry Out, graphics test. 16 KB cartridge (F6) with 128 bytes of RAM (SC).
; Banks: 0 drawing (kernel.inc: tools/gen_kernel.py), 1 the game and the level, 2 music, 3 free.
        .p02
VSYNC = $00
VBLANK = $01
WSYNC = $02
NUSIZ0 = $04
NUSIZ1 = $05
COLUP0 = $06
COLUP1 = $07
COLUPF = $08
COLUBK = $09
CTRLPF = $0A
PF0 = $0D
PF1 = $0E
PF2 = $0F
RESP0 = $10
RESP1 = $11
RESM1 = $13
AUDC0 = $15
AUDF0 = $17
AUDV0 = $19
AUDV1 = $1A
GRP0 = $1B
GRP1 = $1C
ENAM1 = $1E
HMP0 = $20
HMP1 = $21
HMM0 = $22
HMM1 = $23
HMBL = $24
HMOVE = $2A
INPT4 = $3C
INTIM = $284
TIM64T = $296
BANK0 = $1FF6

; ---- cartridge RAM: read at $F080, written at $F000
SCR = $F080
SCW = $F000
PFROWS = 9              ; rows 0 (bottom) - 6; 7, 8: the bottom row's middle and lowest part (pits)
pfP0L = SCR
pfP1L = SCR + 9
pfP2L = SCR + 18
pfP0R = SCR + 27
pfP1R = SCR + 36
pfP2R = SCR + 45
wP0L = SCW
wP1L = SCW + 9
wP2L = SCW + 18
wP0R = SCW + 27
wP1R = SCW + 36
wP2R = SCW + 45
grplo = SCR + 54        ; per row: the object's shape
cublo = SCR + 61        ; the cube's lines
veclo = SCR + 68        ; which line A strobes the object
vechi = SCR + 75
hmv = SCR + 82          ; its fine position
col1 = SCR + 89         ; its colour (9: see PFROWS)
bk = SCR + 98           ; the sky
blk = SCR + 105         ; block colours per double line (12)
W = SCW - SCR           ; add this to write
TOPCOL = $0E
CUBEX = 40

        .segment "ZEROPAGE"
ptr:    .res 4          ; music (see musictest.s)
ret:    .res 8
ctl:    .res 4
frq     = ctl + 1
vol:    .res 4
wait    = vol + 1
keep:   .res 1
gp:     .res 2          ; drawing
np:     .res 2
cp:     .res 2
vp:     .res 2
tmp:    .res 1
gphase: .res 1
gbright: .res 1
gdark:  .res 1
posf:   .res 1          ; the camera, Game Boy pixels (= colour clocks)
pos:    .res 1
posh:   .res 1
rcol:   .res 1          ; column at the right edge, and which quarter of it
sub:    .res 1
csol:   .res 1          ; that column: blocks, 80: a pit
cpit:   .res 1
yf:     .res 1          ; the cube's top, Game Boy pixels from the top row
cy:     .res 1
vyl:    .res 1
vyh:    .res 1
ground: .res 1
angle:  .res 1
stage:  .res 1
dead:   .res 1
nextob: .res 1
slots:  .res 8          ; objects on screen (their number, FF: none)
frames: .res 1
t0:     .res 1
t1:     .res 1
t2:     .res 1
t3:     .res 1
t4:     .res 1
t5:     .res 1
colx:   .res 1
spx:    .res 1          ; spikes: x in the column (80: the second one),
spy:    .res 1          ; y in the row, both rows, and scratch
spr:    .res 1
spk:    .res 1
spm:    .res 1
spc:    .res 1

; ---- the same in every bank: the ways from one to another
.macro common
        sta BANK0 + 1           ; reset
        jmp boot
        sta BANK0 + 2           ; +6: music
        jsr music
        sta BANK0 + 1
        rts
        sta BANK0 + 2           ; +16: the song from its start
        jsr musicStart
        sta BANK0 + 1
        rts
        sta BANK0               ; +26: a picture
        jsr draw
        sta BANK0 + 1
        rts
        .res $3A - 36, $FF
        .word $FFC0, $FFC0, $FFC0
.endmacro
doMusic = $FFC6
doStart = $FFD0
doDraw = $FFDA
        .segment "COMMON0"
        common
        .segment "COMMON1"
        common
        .segment "COMMON2"
        common
        .segment "COMMON3"
        common

; ==================================================================== bank 0
        .segment "KERNEL"
shapes: .include "shapes.inc"           ; page 1: GRP1 of the objects, page 2: NUSIZ1, page 3: the cube
        .include "ground.inc"
draw:
@wait:  lda INTIM
        bne @wait
        lda #>shapes
        sta gp+1
        lda #>(shapes+256)
        sta np+1
        lda #>(shapes+512)
        sta cp+1
        sta WSYNC
        .include "kernel.inc"
        rts

; ==================================================================== bank 1
        .segment "LOGIC"
        .include "level.inc"            ; tables, each inside a page
boot:   sei
        cld
        ldx #0
        txa
@clear: dex
        txs
        pha
        bne @clear
        dex
        txs
        ldx #$7F
        lda #0
@ram:   sta SCW,x
        dex
        bpl @ram
        lda #5                          ; the cube: twice as wide
        sta NUSIZ0
        lda #$80                        ; what a late HMOVE does not move
        sta HMP0
        sta HMM0
        sta HMBL
        sta WSYNC
        ldx #6
@hw:    dex
        bne @hw                         ; 31
        nop
        sta RESP0                       ; 36: x = 45 + 1, then to the left
        lda #CUBEHM
        sta HMP0
        sta WSYNC
        ldx #13
@hw2:   dex
        bne @hw2                        ; 66
        nop
        nop
        sta HMOVE                       ; 73
        nop
        ldx #6
@hw3:   dex
        bne @hw3
        lda #$80
        sta HMP0
        lda #CUBECOL
        sta COLUP0
        jsr doStart
        jsr restart

frame:  lda #2
        sta WSYNC
        sta VBLANK
        sta VSYNC
        sta WSYNC
        sta WSYNC
        sta WSYNC
        lda #0
        sta VSYNC
        lda #40
        sta TIM64T
        inc frames
        lda dead
        bne @crash
        jsr doMusic
        jmp @on
@crash: lsr
        lsr
        sta AUDV0
        eor #15
        sta AUDF0
        lda #8
        sta AUDC0
        lda #0
        sta AUDV1
@on:    jsr build
        jsr doDraw
        lda #37                         ; to the middle of a line, away from its ends
        sta TIM64T
        jsr update
@over:  lda INTIM
        bne @over
        sta WSYNC
        jmp frame

; ---- from the start
restart:
        ldx #colx - posf
        lda #0
@z:     sta posf,x
        dex
        bpl @z
        ldx #53
@pf:    sta wP0L,x
        dex
        bpl @pf
        ldx #7
        lda #$FF
@sl:    sta slots,x
        dex
        bpl @sl
        sta stage                       ; FF: set below
        lda #9
        sta rcol
        lda #3
        sta sub
        lda #96
        sta cy
        jmp nextStage

; ---- colours of the next part of the level
nextStage:
        inc stage
        lda stage
        asl
        asl
        asl
        tay
        ldx #0
@sky:   lda skies,y
        sta bk+W,x
        iny
        inx
        cpx #7
        bne @sky
        ldy stage
        lda grounds,y
        sta gbright
        and #$F0
        ora #2
        sta gdark
        lda stageHue,y
        sta t0
        ldx #11
@blk:   lda blockShade,x
        cpx #11
        beq @white
        cmp #2
        bcc @white
        ora t0
@white: sta blk+W,x
        dex
        bpl @blk
        rts

; ---- a frame of the game
update: lda dead
        beq @alive
        dec dead                        ; the last two frames: the song's start, then the level's
        beq @again
        lda dead
        cmp #1
        bne @rts
        jmp doStart
@again: jmp restart
@rts:   rts
@alive: lda pos
        sta t0
        clc
        lda posf
        adc #<SPEED
        sta posf
        lda pos
        adc #>SPEED
        sta pos
        bcc :+
        inc posh
:       eor t0
        and #4
        beq :+
        jsr scroll
:
        ; gravity (Game Boy: include/player.h), then the move
        lda vyh
        bmi @pull
        cmp #7
        bcs @brake
@pull:  clc
        lda vyl
        adc #107
        sta vyl
        bcc @move
        inc vyh
        jmp @move
@brake: sec
        lda vyl
        sbc #107
        sta vyl
        bcs @move
        dec vyh
@move:  clc
        lda yf
        adc vyl
        sta yf
        lda cy
        adc vyh
        sta cy
        ; the columns the cube is in: t1, t2; t0 = x inside the first
        clc
        lda pos
        adc #CUBEX
        sta t0
        lda posh
        adc #0
        sta t1
        jsr column
        sta t1                          ; (up to column 255)
        lda t0
        and #15
        sta t0
        ldx t1
        cmp #1
        bcc :+
        inx
:       stx t2
        ; the floor: a block under any of its feet carries it, however deep (src/player.c)
        lda #0
        sta ground
        lda vyh
        bmi @air
        clc
        lda cy
        adc #16
        sta t3
        ldy t1
        jsr blocks
        sta t4
        ldy t2
        jsr blocks
        ora t4
        sta t4
        lda t3
        lsr
        lsr
        lsr
        lsr
        tax
        lda bits,x
        and t4
        beq @air
        lda t3
        and #$F0
        sec
        sbc #16
        sta cy
        lda #0
        sta yf
        sta vyl
        sta vyh
        inc ground
@air:   ; the middle of its front in a block
        clc
        lda cy
        adc #8
        sta t3
        ldy t2
        jsr blocks
        sta t4
        lda t3
        lsr
        lsr
        lsr
        lsr
        tax
        lda bits,x
        and t4
        bne @die
        ; spikes: six points of the cube against the middle of each (src/player.c spike_shape)
        lda cy
        and #15
        sta spy
        lda cy
        lsr
        lsr
        lsr
        lsr
        tax
        lda bits,x
        sta t3                          ; its upper row, its lower row
        lda bits+1,x
        sta t4
        ora t3
        and #$7F
        sta spr
        ldy t1
        lda t0
        jsr spikes
        bne @die
        ldy t2
        lda t0
        ora #$80
        jsr spikes
        beq @safe
@die:   lda #45
        sta dead
        rts
@safe:  ; jump, turn
        lda ground
        beq @turn
        lda angle                       ; on to the next side
        and #63
        beq :+
        lda angle
        clc
        adc #11
        sta angle

        and #63
        cmp #11
        bcs :+
        lda #0
        sta angle
:       bit INPT4
        bmi @done
        lda #<-1424
        sta vyl
        lda #>-1424
        sta vyh
@done:  lda t1                          ; the end of this test
        cmp #LASTCOL
        bcc :+
        lda #2
        sta dead
:       rts
@turn:  clc
        lda angle
        adc #5
        sta angle
        jmp @done

column: lda t0                          ; t1:t0 / 16
        lsr
        lsr
        lsr
        lsr
        sta t5
        lda t1
        asl
        asl
        asl
        asl
        ora t5
        rts
blocks: lda t3                          ; column Y's blocks at height t3: half ones only have a top half
        and #8
        beq :+
        lda hazard,y
        bpl :+
        lda #$80
        rts
:       lda solid,y
        rts
spikes: sta spx                         ; column Y: not zero if one kills
        lda hazard,y
        ldx #0
        jsr @kind
        bne @out
        lda kinds,y
        and #$70
        tax
        lda small,y
@kind:  and spr
        beq @out
        sta spc
        stx spk
        txa
        ora spy
        tax
        lda spikeY,x                    ; which points are at its height: 1, 2 the outer ones, 4, 8 the middle ones
        sta spm                         ; (upper row, lower row)
        lda spk
        ora spx
        tax
        lda spikeX,x                    ; and which at its x
        and spm
        beq @out
        sta spm
        and #5
        beq :+
        lda spc
        and t3
        bne @out
:       lda spm
        and #10
        beq @out
        lda spc
        and t4
@out:   rts

; ---- the playfield 4 clocks to the left
scroll: inc gphase
        ldx sub
        inx
        cpx #4
        bcc @same
        inc rcol
        ldx rcol
        lda solid,x
        and #$7F
        sta csol
        lda kinds,x
        and #$80
        sta cpit
        ldy stage                       ; new colours?
        txa
        cmp stageCol+1,y
        bcc :+
        jsr nextStage
:
@spawn: ldy nextob                      ; new objects?
        lda obcol,y
        cmp rcol
        bne @none
        ldx #7
@free:  lda slots,x
        bmi @put
        dex
        bpl @free
        bmi @next
@put:   sty slots,x
@next:  inc nextob
        bne @spawn
@none:  ldx #0
@same:  stx sub
        lda csol
        sta t0
        ldx #0
@row:   lsr t0
        jsr shift
        inx
        cpx #7
        bne @row
        ; the pit: teeth, then a dark floor
        lda csol
        lsr
        bcs @both
        lda cpit
        beq @both                       ; (C = 0)
        lda sub
        lsr
        bcc :+
        clc
        bcc @teeth
:       sec
@teeth: jsr shift
        inx
        sec
        jmp shift
@both:  php
        jsr shift
        inx
        plp
        ; falls into shift
shift:  lda pfP2R,x
        ror
        sta wP2R,x
        lda pfP1R,x
        rol
        sta wP1R,x
        lda pfP0R,x
        ror
        sta wP0R,x
        and #8
        cmp #8
        lda pfP2L,x
        ror
        sta wP2L,x
        lda pfP1L,x
        rol
        sta wP1L,x
        lda pfP0L,x
        ror
        sta wP0L,x
        rts

; ---- what the drawing needs, per row
build:  ldx #6
@empty: lda #NOTHING
        sta grplo+W,x
        lda #<slot23
        sta veclo+W,x
        lda #>slot23
        sta vechi+W,x
        dex
        bpl @empty
        ; the cube: 3/4 double line per pixel
        lda dead
        beq @show
        cmp #41
        bcs @show
        lda #100                        ; crashed: gone
        bne @cy
@show:  lda cy                          ; cy * 3 / 4, cy >= -64
        clc
        adc #64
        sta t0
        lsr
        sta t1
        lsr
        clc
        adc t1
        sec
        sbc #48 - 12
@cy:    sta t0                          ; lines from the row's top, + 12
        lda angle
        and #63
        lsr
        lsr
        lsr
        tay
        lda cubeAt,y
        sta t1
        ldx #6
@cube:  lda t0
        cmp #24
        bcs @away
        adc t1                          ; (C = 0)
        bcc @set
@away:  lda #CUBENONE
@set:   sta cublo+W,x
        sec
        lda t0
        sbc #12
        sta t0
        dex
        bpl @cube
        ; objects; two in a row take turns
        lda pos
        and #12
        sta t2
        lda pos
        sta t0
        lda posh
        sta t1
        jsr column
        sta t3                          ; first column on screen
        lda frames
        lsr
        bcs @down
        ldx #7
@up1:   jsr object
        dex
        bpl @up1
        rts
@down:  ldx #0
@dn1:   jsr object
        inx
        cpx #8
        bne @dn1
@no:    rts
object: ldy slots,x
        bmi @no2
        lda obnum,y
        sta t4                          ; how many of it
        sec
        lda obcol,y
        sbc t3
        sta t5
        asl                             ; its x / 4
        asl
        sta t0
        lda t2
        lsr
        lsr
        sta t1
        lda t0
        sec
        sbc t1
        bpl @in
@left:  dec t4                          ; the first one has left
        beq @gone
        inc t5
        clc
        adc #4
        bmi @left
@in:    cmp #35
        bcs @no2
        sta t0
        lda #10                         ; what fits on the right
        sec
        sbc t5
        cmp t4
        bcs :+
        sta t4
:       stx colx
        ldx obrow,y
        lda obkind,y
        tay
        lda kindCol,y
        sta col1+W,x
        cpx #0
        bne :+
        sta col1+W+7
        sta col1+W+8
:       lda kindAt,y
        ldy t4
        clc
        adc times12-1,y
        sta grplo+W,x
        ldy t0
        lda slotLo,y
        sta veclo+W,x
        lda slotHi,y
        sta vechi+W,x
        lda slotHm,y
        sta hmv+W,x
        ldx colx
@no2:   rts
@gone:  lda #$FF
        sta slots,x
        rts

; ==================================================================== bank 2
        .segment "MUSIC"
musicStart:
        ldx #2
@ch:    lda starts,x
        sta ptr,x
        lda starts+1,x
        sta ptr+1,x
        lda #1
        sta wait,x
        lda #0
        sta vol,x
        dex
        dex
        bpl @ch
        rts
music:  ldx #2
@write: lda ctl,x                       ; last frame's result: always at the same moment
        ldy half,x
        sta AUDC0,y
        lda frq,x
        sta AUDF0,y
        lda vol,x
        sta AUDV0,y
        dex
        dex
        bpl @write
        ldx #0
        jsr tick
        ldx #2
        .include "player.inc"           ; from musictest.s
half:   .byte 0, 0, 1
        .include "song.inc"
