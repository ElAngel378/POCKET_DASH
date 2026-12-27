; Pocket Dash for the Atari 2600. 64 KB cartridge (EF) with 128 bytes of RAM (SC). Assembled once for each level, HALF = 0
; .. (tools/build_game.py, LEVELS): 16 KB, a "half" (once there were two); its banks: 0 drawing (kernel.inc: tools/gen_kernel.py), 1 the frame, what is on
; screen, 2 music and the menu (menu.s), 3 the level, the player's rules (those of src/player.c and src/sp_draw.c:
; tools/check_hits.py), scrolling. TALL: see LEVELS.
; Heights: the player's y (`cy`) counts Game Boy pixels down from map row 48, as the Game Boy's collision window; rows of
; blocks count from the ground up (0 = map row 63). The camera (`cam`) is in double lines (3 = 4 pixels).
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
REFP0 = $0B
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
SWCHA = $280
SWCHB = $282
T1024T = $297
BANK0 = $1FE0 + 4 * HALF


; ---- cartridge RAM: read at $F080, written at $F000
SCR = $F080
SCW = $F000
PFROWS = 11             ; rows on screen 0 (bottom) - 8; 9, 10: see `have`
pfP0L = SCR
pfP1L = SCR + PFROWS
pfP2L = SCR + PFROWS * 2
pfP0R = SCR + PFROWS * 3
pfP1R = SCR + PFROWS * 4
pfP2R = SCR + PFROWS * 5
grplo = SCR + 66        ; per row: the object's shape
veclo = SCR + 75        ; which line A strobes the object
vechi = SCR + 84
hmv = SCR + 93          ; its fine position
col1 = SCR + 102        ; its colour (11: see PFROWS)
bk = SCR + 113          ; the sky
coins = SCR + 122       ; those taken
stage = SCR + 123
buff = SCR + 124        ; pressed in the air: for the next orb
base12 = SCR + 125
gbright = SCR + 126     ; the ground's edge
wreg = SCR + 127        ; the row with teeth below a ceiling, FF: none
W = SCW - SCR           ; add this to write
TOPCOL = $0E
CUBEX = 40
BOOTREST = 15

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
bv:     .res 2          ; line B of the next band
topn:   .res 1          ; the top band, the double line it starts with, the colour of that
ys:     .res 1
topcol: .res 1
stop:   .res 1          ; the bottom band: the double line that is not shown any more
botm:   .res 1          ; 80: no pits in it
gcnt:   .res 1          ; lines of the ground's tiles - 1, 80: no ground
wrow:   .res 1          ; the band with teeth below a ceiling
cublo:  .res 9          ; per band: the cube's lines
blk:    .res 12         ; block colours per double line
gdark:  .res 1
tmp:
frames: .res 1
; all below: 0 at the level's start
level:
gphase: .res 1
posf:   .res 1          ; the camera's x, Game Boy pixels (= colour clocks)
pos:    .res 1
posh:   .res 1
rcol:   .res 1          ; column at the right edge (its low byte), and which quarter of it
sub:    .res 1
rp:     .res 2          ; its place in the map
mp:     .res 2          ; the place of the column the player's left edge is in
cin:    .res 2          ; column rcol: blocks from the bottom row on screen up
cflag:  .res 1          ; 80: a pit, 40: teeth below a ceiling
yf:     .res 1          ; the player's top
cy:     .res 1
vyl:    .res 1
vyh:    .res 1
flip:   .res 1          ; 80: gravity upwards
ship:   .res 1          ; 80: the ship
held:   .res 1          ; the button a frame before; 80: pressed
tnext:  .res 1          ; the next portal, pad, orb, coin
tused:  .res 1
angle:  .res 1
wnext:  .res 1          ; where the next stretch of teeth starts or ends
have:   .res 1          ; rows 9 and 10 hold: 0 the pits (middle, lowest part of row 0), 80 row wreg without its teeth
base:   .res 1          ; the bottom row on screen
cam:    .res 1
fresh:  .res 1          ; the row on screen to draw anew after the rows moved: 80 + its number
did:    .res 1          ; this frame's work: 0 none, 80: the rows moved, 1: something else
dead:   .res 1
over:   .res 1          ; frames since the end of the level
op:     .res 2          ; the first object on screen, how many
ot:     .res 2
on:     .res 1
levelEnd:
t0:     .res 1
t1:     .res 1
t2:     .res 1
t3:     .res 1
t4:     .res 1
t5:     .res 1
spx:    .res 1          ; spikes: x in the column (80: the second one),
spy:    .res 1          ; y in the row, both rows, and scratch
spr:    .res 1
spk:    .res 1
spm:    .res 1
spc:    .res 1
bb      = gp            ; (6: the drawing's, free while the game goes on)
drift:  .res 1          ; until the song waits a frame (a level's only; the menu has these five: mpat)
paus:   .res 1          ; 20: a pause
down:   .res 1          ; the stick a frame before: 0 down, 20 not
        .res 1                  ; free in a level
icon:   .res 1          ; bits 6, 7
saved:  .res 2          ; bits 0 - 5 the coins brought home, 3 a level; 6, 7: the level has been beaten; then the next two levels
ground = bb + 5
many = spm
kp = t0                 ; the picture: the player's colours

; ---- the same in every bank: the ways from one to another. (Cartridge EF: 1FE0 - 1FEF switch banks, no code there;
; "EFSC" tells Stella.) A bank is entered at `entry`.
.macro common
        clc                     ; reset: the title
        ldx #5
        sta $1FE0,x             ; +3: to bank X for good; into the menu's with C = 1, A = the level left
        jmp entry
        sec                     ; +9: the song from its start
        .byte $24               ; (bit: skips the next byte, 2C: two)
        clc                     ; +11: music
        ldx #2
        .byte $2C
        ldx #0                  ; +15: a picture
        .byte $2C
        ldx #3                  ; +18: the game goes on
        sta BANK0,x
        jsr entry
        sta BANK0 + 1
        rts
        .res $38 - 30, $FF
        .byte "EFSC"
        .word $FFC0, $FFC0
.endmacro
entry = $FFBD
far = $FFC3
doStart = $FFC9
doMusic = $FFCB
doDraw = $FFCF
doUpdate = $FFD2
        .segment "ENTRY0"
        jmp draw
        .segment "ENTRY1"
        .if HALF = 1
        jmp menuIn
        .else
        jmp boot
        .endif
        .segment "ENTRY2"
        jmp musicIn
        .segment "ENTRY3"
        jmp update
        .segment "COMMON0"
        common
        .segment "COMMON1"
        common
        .segment "COMMON2"
        common
        .segment "COMMON3"
        common

; (levels 2 and 3: these two are in the song's bank, for room)
MOVED = HALF > 1
EARLY = 24
UPFAR = 16
DOWNFAR = 55
.macro placeCode
; ---- the cube to its place
place:  lda #$80                        ; what a late HMOVE does not move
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
        rts
.endmacro
.macro finishCode
; ---- the level is done: the cube flies on into the wall at its end, turning, faster and faster
finish: inc over
        lda over
        lsr
        lsr
        lsr
        cmp #7
        bcc :+
        lda #7
:       tax
        lda over
        cmp #FLIGHT
        bcs @gone
        lda rightHm,x
        sta HMP0
        sta WSYNC
        sta HMOVE
        lda angle
        clc
        adc #7
        sta angle
        nop
        nop
        nop
        nop
        lda #$80
        sta HMP0
@gone:  lda over                        ; and a tune: up, then a chord that fades
        lsr
        lsr
        lsr
        tax
        cpx #16
        bcc :+
        ldx #15
:       lda tune,x
        sta AUDF0
        lda tuneVol,x
        sta AUDV0
        rts
        .include "tune.inc"
.endmacro

; ==================================================================== bank 0
        .segment "KERNEL"
shapes: .include "shapes.inc"           ; pages 1: GRP1 of the objects, 2: NUSIZ1, 3: icon 0
        .include "tints.inc"            ; 5: the colours of icons 0 and 1
        .include "kernel.inc"           ; the other icons, their colours, the ship, `draw`

; ==================================================================== bank 1
        .segment "LOGIC"
        .if HALF > 1
        .include "menu.inc"             ; (Back on Track: the levels' names, a page)
        .endif
        .include "screen.inc"           ; tables, each inside a page
boot:   lda #19                         ; from the menu, after VSYNC: this takes a frame without a picture
        sta T1024T
        ldx #0
        txa
@clear: sta 0,x                         ; (the TIA's too)
        inx
        cpx #icon
        bne @clear
        ldx #$FF
        txs
        lda #2
        sta VBLANK
        ldx #$7F
        lda #0
@ram:   sta SCW,x
        dex
        bpl @ram
        lda #5                          ; the cube: twice as wide
        sta NUSIZ0
        lda #CUBECOL
        sta COLUP0
        .if !MOVED
        jsr place
        .endif
        jsr doStart
        jsr restart
:       lda INTIM
        bne :-
        ldx #BOOTREST
:       sta WSYNC
        dex
        bne :-

frame:  lda #2
        sta WSYNC
        sta VBLANK
        sta VSYNC
        sta WSYNC
        sta WSYNC
        sta WSYNC
        lda #0
        sta VSYNC
        lda #TIME1                      ; both waits together: 66 lines
        sta TIM64T
        inc frames
        lda dead
        bne @crash
        lda over
        bne @won
        lda paus                        ; (20: no volume)
        bne @quiet
        jsr doMusic
        jmp @on
@crash: lsr
        lsr
        sta AUDV0
        eor #15
        sta AUDF0
        lda #8
        bne @one
@quiet: sta AUDV0
        bne @one
@won:   .if MOVED
        jsr doMusic
        .else
        jsr finish
        .endif
        lda #4
@one:   sta AUDC0
        lda #0
        sta AUDV1
@on:    jsr view
        jsr build
        .if HALF <> 1                   ; time left: the row that has come in already now, the camera waits for it
        lda fresh                       ; (Stereo Madness's banks have no room for this)
        bpl :+
        ldy INTIM
        cpy #EARLY
        bcc :+
        jsr doUpdate
:       .endif
        jsr pages                       ; (after that: the two share memory)
        jsr doDraw
        sta WSYNC
        lda #TIME2                      ; to the middle of a line, away from its ends
        sta TIM64T
        lda dead
        ora over
        bne @still
        lda SWCHA                       ; the stick down: a pause; again: on
        and #$20
        cmp down
        sta down
        beq :+
        tax
        bne :+
        lda paus
        eor #$20
        sta paus
:       lda paus
        bne @over
        jsr goOn
        jmp @over
@still: lda over
        beq @dead
        cmp #150
        bcc @over
        lda coins                       ; brought home; back to the menu
        .if HALF & 1
        asl
        asl
        asl
        .endif
        ora #$40 << (HALF & 1)
        ora saved + HALF / 2
        sta saved + HALF / 2
        jmp @menu
@dead:  dec dead                        ; the last two frames: the song's start, then the level's
        beq @again
        lda dead
        cmp #1
        bne @over
        jsr doStart
        jmp @over
@again: jsr restart
@over:  lda SWCHB                       ; Select, Reset: the menu
        and #3
        cmp #3
        beq :+
@menu:  lda #HALF
        .if HALF = 1
        jmp menuBack
        .else
        sec
        ldx #5
        jmp far
        .endif
:       lda INTIM
        bne :-
        sta WSYNC
        jmp frame

; ---- which pages the picture's pictures come from
pages:  lda #>shapes
        sta gp+1
        lda #>(shapes+256)
        sta np+1
        lda icon
        rol
        rol
        rol
        and #3
        tay
        lda iconPage,y
        bit ship
        bpl :+
        lda #>s4
:       sta cp+1
        lda iconTint,y
        sta kp+1
        ldx topn                        ; the top band's line B
        lda #<topB
        cpx wrow
        bne :+
        lda #<topTeeth
:       sta bv
        lda #>topB
        sta bv+1
        rts
iconPage: .byte >s3, >faces, >faces, >faces
iconTint: .byte >s5, >s5, >tint2, >tint3

goOn:   lda pos
        sta t5
        clc
        lda posf
        adc #<SPEED
        sta posf
        lda pos
        adc #>SPEED
        sta pos
        bcc :+
        inc posh
:       ; the player's column, x inside it
        clc
        adc #8
        and #15
        sta t0
        lda t5
        clc
        adc #8
        and #15
        cmp t0
        bcc :+
        beq :+
        inc mp
        bne :+
        inc mp+1
:       ; the end
        lda posh
        cmp #>ENDX
        bcc @go
        lda pos
        cmp #<ENDX
        bcc @go
        lda #<ENDX
        sta pos
        lda #1
        sta over
        rts
@go:    ; the button; pressed in the air: for an orb
        lda INPT4
        eor #$80
        and #$80
        tax
        beq @orbless
        bit held
        bmi @orbless
        bit ship
        bmi @orbless
        lda vyl
        ora vyh
        beq @orbless
        stx buff+W
@orbless:
        stx spk                         ; (the button, all through the frame)
        jsr touch
        jsr speed
        lda dead
        bne @out
        jsr doUpdate                    ; blocks, spikes, scrolling
        lda dead
        bne @out
        jsr turn
        lda spk
        sta held
        jsr camera
        lda did                         ; colours: with the rows, or when there is time
        bpl :+
        jmp colours
:       bne @out
        ldx stage
        lda rcol
        sec
        sbc stLo+1,x
        bmi @out
        jmp newStage
@out:   rts

        .if !FLIPS
gdown = cube
gup = cube
        .endif
; ---- portals, pads, orbs and coins, one after another (src/sp_draw.c touch_object)
touch:  ldx tnext
        .if PAIRED                      ; a coin above a pad: the next one may have begun as well
        inx
        jsr @one
        ldx tnext
        .endif
@one:   sec
        lda pos
        sbc txlo,x
        sta t1
        lda posh
        sbc txhi,x
        bcc @no                         ; not there yet
        bne @past
        ldy tkind,x
        lda t1
        cmp kindW,y
        bcs @past
        inx                             ; (the last one used, + 1)
        cpx tused
        beq @no
        dex
        sec
        lda cy
        sbc tylo,x
        cmp kindH,y
        bcs @no
        inx
        tya
        asl
        tay
        lda @jump+1,y
        pha
        lda @jump,y
        pha
        rts
@past:  .if PAIRED
        cpx tnext
        bne @no
        .endif
        inc tnext
@no:    rts
@jump:  .word cube-1, shipIn-1, gdown-1, gup-1, pad-1, orb-1, coin1-1, coin2-1, coin3-1
        .if LIFT
        .word shipHigh-1
        .elseif BLUE
        .word cube-1
        .endif
        .if BLUE
        .word blue-1, gdown-1
        .endif
coin1:  lda #1
        bne coin
coin2:  lda #2
        bne coin
coin3:  lda #4
coin:   ora coins
        sta coins+W
        .if PAIRED
        rts                             ; (not `used`: that would be the pad's)
        .else
        bne used
        .endif
cube:   lda #0
        sta ship
        beq used
        .if LIFT
shipHigh:
        lda #$80 | LIFT                 ; its corridor starts that far above the ground
        bne :+
        .endif
shipIn: lda #$80
:       bit ship
        sta ship
        bmi used
        bpl halve
        .if FLIPS
gdown:  lda #0
        beq :+
gup:    lda #$80
:       cmp flip
        beq used
        sta flip
                                        ; from here on it turns the other way: `spin` turns the picture's angle round
        lda #0
        sec
        sbc angle
        sta angle
        .endif
halve:  lda vyh                         ; half the speed, towards 0
        asl
        ror vyh
        ror vyl
        bcc used
        lda vyh
        bpl used
        inc vyl
        bne used
        inc vyh
used:   stx tused
        rts
        .if BLUE
blue:   lda flip                        ; gravity turns round; a push up
        bne noTouch
        sec
        sbc angle
        sta angle
        lda #$80
        sta flip
        ldx #2
        bne launch
        .endif
pad:    ldx #1
        bne launch
orb:    bit spk
        bpl noTouch
        bit held
        bpl :+
        lda buff
        beq noTouch
:       lda #0
        sta buff+W
        stx tused
        ldx #0
launch: bit flip
        bpl :+
        inx
        inx
:       lda forceLo,x
        sta vyl
        lda forceHi,x
        sta vyh
noTouch: rts
forceLo: .byte <-1424, <-1984, <1424, <1984
        .if BLUE
        .byte <-928
        .endif
forceHi: .byte >-1424, >-1984, >1424, >1984
        .if BLUE
        .byte >-928
        .endif

; ---- the cube turns, or jumps
turn:   lda held                        ; (on the ground?)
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
        eor angle
        sta angle
:       bit spk
        bpl @done
        bit ship
        bmi @done
        lda #<-1424
        ldx #>-1424
        bit flip
        bpl :+
        lda #<1424
        ldx #>1424
:       sta vyl
        stx vyh
@done:  rts
@turn:  clc
        lda angle
        adc #5
        sta angle
        rts
; ---- gravity (include/player.h), then the move
speed:  bit ship
        bmi @ship
        bit flip
        bmi @up
        lda vyh
        bmi @plus
        cmp #7
        bcs @minus
@plus:  ldx #0
        beq @add
@up:    lda vyh
        bpl @minus
        cmp #$F9
        bcc @plus
@minus: ldx #1
        bne @add
@ship:  ldx #2                          ; 2 held, rising, 3 held, falling, 4 not held, falling, 5 rising
        lda vyh
        bmi @rises
        ora vyl
        beq @rises
        inx
        bit spk
        bmi @add
        inx
        bne @add
@rises: bit spk
        bmi @add
        ldx #5
@add:   clc
        lda vyl
        adc pullLo,x
        sta vyl
        lda vyh
        adc pullHi,x
        sta vyh
        clc
        lda yf
        adc vyl
        sta yf
        lda cy
        adc vyh
        sta cy
        ror t1                          ; (carry)
        lda t1
        eor vyh                         ; out at the top or the bottom: the carry must be the speed's sign
        bpl :+
        lda #45
        sta dead
        rts
:       bit ship
        bpl @done
        lda vyh                         ; the ship's fastest
        bmi @fast
        cmp #>1091
        bcc @done
        bne @down
        lda vyl
        cmp #<1091
        bcc @done
@down:  lda #<1091
        ldx #>1091
        bne @set
@fast:  cmp #>-873
        bcc @upm
        bne @done
        lda vyl
        cmp #<-873
        bcs @done
@upm:   lda #<-873
        ldx #>-873
@set:   sta vyl
        stx vyh
@done:  rts
pullLo: .byte 107, <-107, <-42, <-52, 34, 50
pullHi: .byte 0, >-107, >-42, >-52, 0, 0

; ---- the camera follows the player (src/gameplay.c update_camera_y, for a screen of 95 double lines)
camera: sec                             ; the player's top above the ground, double lines
        lda #0
        sbc cy
        sta t1
        lsr
        lsr
        sta t2
        sec
        lda t1
        sbc t2
        bit ship
        bmi @ship
        sta t1                          ; not above t1 - 22, not below t1 - 69
        .if BLUE                        ; on a long way up (gravity turned) or down it starts early: rows take time
        ldx #69
        bit flip
        bpl :+
        ldy vyh
        bpl :+
        ldx #UPFAR
:       stx t2
        sec
        sbc t2
        .else
        sec
        sbc #69
        .endif
        bcs :+
        lda #0
:       cmp #100
        bcc :+
        lda #100
:       cmp cam
        beq :+
        bcs @to
:       .if BLUE
        ldx #22
        ldy vyh
        bmi :+
        cpy #6
        bcc :+
        ldx #DOWNFAR
:       stx t2
        lda t1
        sec
        sbc t2
        .else
        lda t1
        sec
        sbc #22
        .endif
        bcs :+
        lda #0
:       cmp cam
        bcs @fit
        bcc @to
@ship:  .if LIFT
        sta t1
        lda ship
        and #$7F
        sta t2
        lda t1
        sec
        sbc t2
        bcs :+
        lda #0
:       .endif
        sec                             ; the ship: its place in the corridor
        sbc #12
        bcs :+
        lda #0
:       lsr
        lsr
        sta t1
        lsr
        clc
        adc t1
        .if LIFT
        clc
        adc t2
        .endif
@to:    sec                             ; there, a half (6 at most, 1 at least) of the way
        sbc cam
        beq @fit
        bcc @less
        lsr
        bne :+
        lda #1
:       cmp #6
        bcc :+
        lda #6
:       clc
        adc cam
        jmp @set
@less:  sec
        ror
        cmp #$FA
        bcs :+
        lda #$FA
:       clc
        adc cam
@set:   sta cam
@fit:   ; it waits for the rows that are there (base12 + 11 .. + 22)
        sec
        lda cam
        sbc base12
        bcc @under
        bit fresh                       ; (a row at the top or the bottom still to be drawn: not onto it)
        bmi @wait
        cmp #24
        bcc @ok
        lda #23
@at:    clc
        adc base12
        sta cam
@ok:    rts
@under: lda base
        beq @ok
        lda #10
        bne @at
@wait:  ldx fresh
        cpx #$88
        bne @low
        cmp #13
        bcc @ok
        lda #12
        bcs @at
@low:   cmp #22
        bcs @ok
        lda #22
        bne @at

; ---- colours: a new stage of the level's, and the sky for the rows on screen
newStage: inx
        stx stage+W
        lda stBlock,x
        sta t1
        lda stGround,x
        sta gbright+W
        and #$F0
        ora #2
        sta gdark
        ldx #11
@blk:   lda blockShade,x
        cpx #11
        beq @white
        cmp #2
        bcc @white
        ora t1
@white: sta blk,x
        dex
        bpl @blk
colours: ldx stage
        lda stSky,x
        sta t0
        lda stSet,x
        clc
        adc base
        tay
        ldx #0
@sky:   .repeat 3, I
        lda shades+I,y
        ora t0
        sta bk+W+I,x
        .endrepeat
        iny
        iny
        iny
        inx
        inx
        inx
        cpx #9
        bne @sky
        rts

        .if !MOVED
        placeCode
        finishCode
        .endif

; ---- from the start
restart:
        .if !MOVED
        jsr place
        .endif
        ldx #levelEnd - level - 1
        lda #0
@z:     sta level,x
        dex
        bpl @z
        sta coins+W
        sta buff+W
        sta base12+W
        ldx #PFROWS * 6 - 1
@pf:    sta pfP0L+W,x
        dex
        bpl @pf
        lda #$FF
        sta wreg+W
        lda #9
        sta rcol
        lda #3
        sta sub
        lda #240
        sta cy
        lda #<(MAP + 9)
        sta rp
        lda #>(MAP + 9)
        sta rp+1
        lda #<(MAP + 2)
        sta mp
        lda #>(MAP + 2)
        sta mp+1
        lda #<obcol
        sta op
        lda #>obcol
        sta op+1
        lda #<obtype
        sta ot
        lda #>obtype
        sta ot+1
        ldx #$FF
        jmp newStage

; ---- which part of the rows the camera sees: 95 double lines, those of the ground included
view:   sec
        lda cam
        sbc base12
        bcs :+
        lda #0
:       cmp #22
        bcc :+
        lda #22
:       ldx base
        beq :+
        cmp #11
        bcs :+
        lda #11
:       tax
        lda viewTop,x
        sta topn
        ldy viewYs,x
        sty ys
        lda blk,y
        sta topcol
        lda viewStop,x
        sta stop
        lda viewGround,x
        sta gcnt
        lda have                        ; the bottom band: with pits?
        ldy base
        beq :+
        lda #$80
:       sta botm
        lda #$FF                        ; the band with teeth
        bit have
        bpl :+
        sec
        lda wreg
        sbc base
:       sta wrow
        rts

.macro spin
        lda angle
        .if FLIPS
        bit flip
        bpl :+
        eor #$FF
        clc
        adc #1
:       .endif
.endmacro
; ---- which picture the player has now: A (of cubeAt); Y stays
pose:   ldx #0
        stx REFP0
        bit ship
        bmi @ship
        lda icon
        cmp #$40
        bcs @face
        spin                            ; icon 0: 8 angles, each quarter turn looks the same
        and #63
        lsr
        lsr
        lsr
        rts
@face:  spin                            ; a face: 12 angles, the last five the other way round
        lsr
        lsr
        sta t1
        asl
        adc t1
        lsr
        lsr
        lsr
        lsr
        cmp #7
        bcc :+
        eor #$FF
        adc #12
        ldx #8
        stx REFP0
:       clc
        adc #11
        rts
@ship:  lda #9                          ; up, level, down
        ldx vyh
        inx
        beq @out
        bmi @climb
        dex
        beq @out
        lda #10
        rts
@climb: lda #8
@out:   rts

; ---- what the drawing needs, per row
build:  lda #NOTHING
        ldy #<slot23
        ldx #>slot23
        .repeat 9, I
        sta grplo+W+I
        sty veclo+W+I
        stx vechi+W+I
        .endrepeat
        ; the player: 3/4 double line per pixel
        lda #CUBENONE
        .repeat 9, I
        sta cublo+I
        .endrepeat
        lda dead
        beq @show
        cmp #41
        bcc @objects                    ; crashed: gone
@show:  lda over
        cmp #FLIGHT
        bcs @objects
        sec                             ; its top above the ground: (256 - cy) * 3 / 4
        lda #0
        sbc cy
        sta t0                          ; (on a ceiling it rests 2 pixels in it: the cube has 2 empty lines there)
        lsr
        lsr
        sta t1
        sec
        lda t0
        sbc t1
        sec
        sbc base12
        sta t0
        cmp #12 * 10
        bcs @objects
        tax                             ; the lower of its two bands: (top - 12) / 12
        ldy band,x
        jsr pose
        tax
        lda band12,y                    ; 12 * band + 24 - top + its shape
        clc
        adc cubeAt,x
        sec
        sbc t0
        cpy #0                          ; (band 0 of `band`: one below the screen)
        beq :+
        sta cublo-1,y
:       cpy #9
        bcs @objects
        clc
        adc #12
        sta cublo,y
@objects:                               ; two in a row take turns
        sec                             ; the first column on screen, and how far it has left
        lda rcol
        ldx sub
        cpx #3
        bne :+
        sbc #9
        ldx #0
        beq @left
:       sec
        sbc #10
        inx
@left:  sta t3
        stx t2
        ldy #0                          ; the first object has left?
        lda (ot),y
        tay
        lda tyNum,y
        ldy #0
        clc
        adc (op),y
        sec
        sbc t3
        beq @drop
        bpl @keep
@drop:  inc op
        bne :+
        inc op+1
:       inc ot
        bne :+
        inc ot+1
:       lda on
        beq @keep
        dec on
@keep:  ldy on                          ; the next one on screen?
        lda (op),y
        sec
        sbc t3
        cmp #10
        bcs :+
        inc on
:       .if TALL
        lda frames                      ; the frame of the timetable (t1)
        and #3
        tax
        lda bit4,x
        sta t1
        .endif
        lda frames
        lsr
        bcs @down
        ldy on
        beq @no
        dey
@up1:   jsr object
        dey
        bpl @up1
@no:    rts
@down:  ldy #0
@dn1:   cpy on
        bcs @no
        jsr object
        iny
        bne @dn1

        .if TALL
bit4:   .byte 1, 2, 4, 8
        .endif
objBack: ldy t4
objOut: rts

object: lda (ot),y
        tax
        .if TALL
        lda tyWhen,x
        and t1
        beq objOut
        .endif
        .if STACKS
@row:   .endif
        sec
        lda tyRow,x                     ; its band
        sbc base
        .if STACKS
        bcc @up
        .else
        bcc objOut
        .endif
        cmp #9
        bcs objOut
        sta t5
        .if STACKS
        stx spx
        tax
        lda grplo,x
        beq :+
        ldx spx
@up:    lda tyNext,x                    ; what stands on it
        beq objOut
        tax
        bne @row
:       sty t4
        ldx spx
        .else
        tax
        lda grplo,x                     ; that one is taken
        bne objOut
        sty t4
        lda (ot),y
        tax
        .endif
        .if STACKS                      ; one alone, as most are: the short way
        lda tyCol,x
        sta spc
        lsr
        bcc :+
        and coins                       ; a coin: taken?
        bne objBack
        lda #COINCOL
        sta spc
:       lda (op),y
        ldy tyNum,x                     ; how many of it
        sec
        sbc t3
        dey
        bne @several
        asl                             ; its x / 4
        asl
        sec
        sbc t2
        bmi objBack
        cmp #35
        bcs objBack
        sta spk
        lda tyShape,x
        bcc @put
@several: iny
        sty many
        sta t0                          ; its first column on screen
        .else
        lda (op),y
        sec
        sbc t3
        sta t0                          ; its first column on screen
        lda tyNum,x                     ; how many of it
        sta many
        lda tyCol,x
        sta spc
        lsr
        bcc :+
        and coins                       ; a coin: taken?
        bne objBack
        lda #COINCOL
        sta spc
:       .endif
        lda t0
        asl                             ; its x / 4
        asl
        sec
        sbc t2
        bpl @in
@left:  dec many                        ; the first one has left
        beq objBack
        inc t0
        clc
        adc #4
        bmi @left
@in:    cmp #35
        bcs objBack
        sta spk
        lda #10                         ; what fits on the right
        sec
        sbc t0
        cmp many
        bcs :+
        sta many
:       lda tyShape,x
        ldy many
        clc
        adc times12-1,y
@put:   ldx t5
        sta grplo+W,x
        lda spc
        sta col1+W,x
        cpx wrow
        bne :+
        sta col1+W+9
:       cpx #0
        bne :+
        bit have
        bmi :+
        sta col1+W+9
        sta col1+W+10
:       ldy spk
        lda slotLo,y
        sta veclo+W,x
        lda slotHi,y
        sta vechi+W,x
        lda slotHm,y
        sta hmv+W,x
        .if STACKS
@more:  ldy spx                         ; what stands on it: the same place, a row higher
        lda tyNext,y
        beq @last
        sta spx
        inx
        cpx #9
        bcs @last
        tay
        lda grplo,x
        bne @more
        lda tyShape,y
        sta grplo+W,x
        lda spc
        sta col1+W,x
        cpx wrow
        bne :+
        sta col1+W+9
:       ldy spk
        lda slotLo,y
        sta veclo+W,x
        lda slotHi,y
        sta vechi+W,x
        lda slotHm,y
        sta hmv+W,x
        jmp @more
@last:  .endif
        ldy t4
        rts

; ==================================================================== bank 2
        .segment "MUSIC"
        .if HALF < 2
farMusic:                               ; from the menu (bank 6): the song in bank 2; the same place in both
        sta $1FE2
        jsr music
        sta $1FE6
        rts
farGo:  sta $1FE2
        jsr loopGo
        sta $1FE6
        rts
        .endif
        .if HALF = 0
loopGo: jsr musicStart                  ; the menu's song
        ldx #3
:       lda loops,x
        sta ptr,x
        dex
        bpl :-
        rts
        .else
loopGo:
        .endif
musicStart:                             ; (over: from the menu, for its picture)
        .if HALF = 1
        lda over
        beq musicGo
        jmp menuDraw
        .endif
        .if MOVED
        jsr place
        .endif
musicGo:
        .if HOLD
        lda #HOLD
        sta drift
        .endif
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
musicIn: bcs musicStart
        .if HOLD                        ; the song is this little bit faster than the level: now and then it waits a frame
        lda frames
        lsr
        bcs :+
        dec drift
        bne :+
        lda #HOLD
        sta drift
        rts
:       .endif
        .if MOVED
        lda over
        bne finish
        jmp music
        finishCode
        placeCode
        .endif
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
        .include "menu.s"

; ==================================================================== bank 3
        .segment "SPARE"
        .include "level.inc"            ; tables, each inside a page
        .if HALF <> 1
        .include "mirror.inc"
        .endif

; ---- blocks and spikes (src/player.c player_update)
move:   ldy #0                          ; the two columns, as seen through 8 of the 16 rows
        lda (mp),y
        tax
        iny
        lda (mp),y
        sta t2
        lda cy
        lsr
        lsr
        lsr
        lsr
        cmp #7
        beq @mid
        bcs @low
        lda window0,x
        sta t1
        ldx t2
        ldy window0,x
        lda #0
        beq @win
@mid:   lda window1,x
        sta t1
        ldx t2
        ldy window1,x
        lda #$40
        bne @win
@low:   lda window2,x
        sta t1
        ldx t2
        ldy window2,x
        lda #$80
@win:   sta spr                         ; the window's top
        sty t2
        lda t0
        bne :+
        ldy t1                          ; all of it in the first column
        sty t2
:       lda #0
        sta ground
        lda vyh
        bmi @rise
        ; its feet: a block under any of them carries it, however deep
        bit flip
        bpl :+
        bit ship
        bpl @front
:       clc
        lda cy
        adc #16
        jsr below
        beq @front
        .if TALL                        ; on a lower half: 8 pixels further down
        lda t3
        and #8
        beq @whole
        ldy t1                          ; (the first column that holds it decides)
        lda lower,y
        and bits,x
        bne :+
        ldy t2
:       lda upper,y
        and bits,x
        bne @whole
        lda t3
        and #$F0
        sec
        sbc #8
        jmp @stand
@whole: .endif
        lda t3
        and #$F0
        sec
        sbc #16
@stand: sta cy
        lda #0
        sta yf
        sta vyl
        sta vyh
        bit flip
        bmi @front
@land:  lda #0
        sta buff+W
        inc ground
        bne @front
@rise:  ; its head
        bit flip
        bmi :+
        bit ship
        bpl @front
:       clc
        lda cy
        adc #2
        jsr below
        beq @front
        lda t3
        and #$F0
        clc
        adc #14
        bit ship
        bpl :+
        sbc #0                          ; (C = 0: one less)
:       sta cy
        lda #0
        sta yf
        sta vyl
        sta vyh
        bit flip
        bmi @land
@front: ; the middle of its front in a block
        lda t1
        ldy t2
        sty t1
        sta t4
        clc
        lda cy
        adc #8
        jsr below
        ldx t4
        stx t1
        tax
        bne @die
        ; spikes: six points of the player against the middle of each (spike_shape)
        lda cy
        and #15
        sta spy
        lda cy
        sec
        sbc spr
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
        sta spr
        ldy t1
        lda #0
        jsr spikes
        bne @die
        ldy t2
        lda #$80
        jsr spikes
        bne @die
        lda ground                      ; (goOn turns the cube and jumps)
        sta held
        rts
@die:
die:    lda #45
        sta dead
        rts
below:  sta t3                          ; blocks in columns t1, t2 at height A; half ones only have a top half
        bcs @solid                      ; below the map
        sec
        sbc spr
        lsr
        lsr
        lsr
        lsr
        tax
        lda t3
        and #8
        bne @low
        ldy t1
        lda upper,y
        ldy t2
        ora upper,y
        and bits,x
        rts
@low:   ldy t1
        lda lower,y
        ldy t2
        ora lower,y
        and bits,x
        rts
@solid: lda #1
        rts
widen:  .byte 0, 3, 12, 15
spikes: sta spx                         ; column Y: not zero if one kills
        lda hazard,y
        ldx #0
        jsr @kind
        bne @out
        .if TALL
        ldx small,y
        lda smallSort,x
        sta spm
        lda smallBits,x
        ldx spm
        .else
        ldx smallKind,y
        lda small,y
        .endif
@kind:  and spr
        beq @out
        sta spc
        txa
        ora t0
        sta bb
        txa
        ora spy
        tax
        lda spikeAt,x                    ; which points are at its height: 1, 2 the outer ones, 4, 8 the middle ones
        sta spm                         ; (upper row, lower row)
        ldx bb
        lda spikeAt,x                   ; and which at its x: bits 4, 5 in the first column, 6, 7 in the second
        bit spx
        bmi :+
        asl
        asl
:       asl
        rol
        rol
        and #3
        tax
        lda widen,x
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
scroll: lda #1
        sta did
        inc gphase
        ldx sub
        inx
        cpx #4
        bcc @same
        inc rcol
        inc rp
        bne :+
        inc rp+1
:       jsr column
        ldx #0
@same:  stx sub
        lda cin
        sta t0
        lda cin+1
        sta t1
        ldy #0                          ; rows 9 and 10
        bit have
        bmi @teeth
        lda t0
        and #1
        beq :+
        ldy #3                          ; a block
        bne @bits
:       bit cflag
        bpl @bits                       ; the pit: teeth, then a dark floor
        ldy #2
        txa
        .if TALL
        ; big ones: the middle two of 4 dots, small ones: every other
        lda cflag
        and #$20
        beq :+
        inx
        txa
        dex
        and #2
        lsr
        bpl @tooth
:       txa
@tooth: .endif
        lsr
        bcc @bits
        iny
        bne @bits
@teeth: sec                             ; row wreg without its teeth, which go into the row itself
        lda wreg
        sbc base
        bcc @bits
        tax
        lda t0
        cpx #8
        bne :+
        ldx #0
        lda t1
:       and bits,x
        beq :+
        iny
:       bit cflag
        bvc @bits
        .if TALL                        ; small ones every other dot
        lda cflag
        and #$10
        beq :+
        lda sub
        lsr
        bcc @bits
        bcs @hang
:       lda sub                         ; big ones: the row itself all 4 dots wide, row 9 the middle two
        clc
        adc #1
        and #2
        beq @hang
        ldy #1
@hang:  .else
        lda sub
        lsr
        bcc @bits
        .endif
        sec
        lda wreg
        sbc base
        tax
        cpx #8
        beq :+
        lda t0
        ora bits,x
        sta t0
        bne @bits
:       inc t1
@bits:  sty t2
        .if TALL                        ; rows 0 - 7 in two rounds (shorter, 60 cycles more), then the other three
        ldx #0
@round: .repeat 4, I
        lsr t0
        lda pfP2R+I,x
        ror
        sta pfP2R+W+I,x
        lda pfP1R+I,x
        rol
        sta pfP1R+W+I,x
        lda pfP0R+I,x
        ror
        sta pfP0R+W+I,x
        and #8
        cmp #8
        lda pfP2L+I,x
        ror
        sta pfP2L+W+I,x
        lda pfP1L+I,x
        rol
        sta pfP1L+W+I,x
        lda pfP0L+I,x
        ror
        sta pfP0L+W+I,x
        .endrepeat
        cpx #4
        beq @three
        ldx #4
        jmp @round
@three: .repeat 3, J
        .if J = 0
        lsr t1
        .else
        lsr t2
        .endif
        lda pfP2R+8+J
        ror
        sta pfP2R+W+8+J
        lda pfP1R+8+J
        rol
        sta pfP1R+W+8+J
        lda pfP0R+8+J
        ror
        sta pfP0R+W+8+J
        and #8
        cmp #8
        lda pfP2L+8+J
        ror
        sta pfP2L+W+8+J
        lda pfP1L+8+J
        rol
        sta pfP1L+W+8+J
        lda pfP0L+8+J
        ror
        sta pfP0L+W+8+J
        .endrepeat
        .else
        .repeat 11, I
        .if I < 8
        lsr t0
        .elseif I = 8
        lsr t1
        .else
        lsr t2
        .endif
        lda pfP2R+I
        ror
        sta pfP2R+W+I
        lda pfP1R+I
        rol
        sta pfP1R+W+I
        lda pfP0R+I
        ror
        sta pfP0R+W+I
        and #8
        cmp #8
        lda pfP2L+I
        ror
        sta pfP2L+W+I
        lda pfP1L+I
        rol
        sta pfP1L+W+I
        lda pfP0L+I
        ror
        sta pfP0L+W+I
        .endrepeat
        .endif
        rts
column: ldy #0                          ; column rcol: its blocks from the bottom row on screen up
        lda (rp),y
        tax
        .if TALL
        lda flags,x
        sta cflag
        lda drawHi,x
        .else
        lda drawHi,x                    ; (bits 7 and 6: its flags; no blocks that high)
        sta cflag
        and #$3F
        .endif
        sta cin+1
        lda drawLo,x
        ldx base
        beq :+
@down:  lsr cin+1
        ror
        dex
        bne @down
:       sta cin
        rts

; ---- between two steps to the left there is time for one of: another row, rows 9 and 10, new colours
update:
        .if HALF <> 1
        tay                             ; (0, or `fresh`)
        bpl :+
        jmp newRow
:       .if HALF = 2                    ; from the menu
        beq :+
        jmp iconScreen
:       .endif
        .endif
        jsr move
        lda dead
        bne pitsOk
        lda pos                         ; 4 pixels further?
        eor t5
        and #4
        beq :+
        jmp scroll
:       lda fresh
        bpl :+
        jmp newRow
:
        lda #0
        sta did
        lda rcol                        ; teeth below a ceiling start or end here?
        ldx wnext
        sec
        sbc wcol,x
        bmi :+
        lda wval,x
        sta wreg+W
        inc wnext
:       sec
        lda cam
        sbc base12
        bcc @lower
        cmp #11
        bcc @lower
        cmp #23
        bcc @rest
        jmp higher
@lower: ldx base
        beq @rest
        jmp lower1
@rest:  lda #0                          ; rows 9 and 10: which should they hold?
        ldx wreg
        bmi :+
        cpx base
        bcc :+
        txa
        sbc base
        cmp #9
        lda #0
        bcs :+
        lda #$80
:       cmp have
        beq pitsOk
        eor #$80                        ; the other ones first (then nobody looks at them)
        bpl :+
        jmp pits
:       inc did
        ldx wreg
        .if TALL
        lda #$40
        ldy #6
        jsr spec2
        .else
        lda #0
        jsr spec
        .endif
        ldx #9
        jsr row
        lda #$80
        sta have
        rts
pitsOk: rts
pits:   inc did                         ; rows 9 and 10 for the pits, one at a time
        ldx #0
        bit have
        bpl :+
        lda #$80
        ldy #15
        jsr spec2
        ldx #10
        jsr row
        lda #1
        sta have
        rts
:       lda #$80
        ldy #5
        jsr spec2
        ldx #9
        jsr row
        lda #0
        sta have
        rts
; one row up
higher: ldx #0
@move:  .repeat 6, I
        lda pfP0L+PFROWS*I+1,x
        sta pfP0L+W+PFROWS*I,x
        .endrepeat
        inx
        cpx #8
        bne @move
        inc base
        lda base12
        clc
        adc #12
        sta base12+W
        ldx #$88
        bne moved
lower1: ldx #7
@move:  .repeat 6, I
        lda pfP0L+PFROWS*I,x
        sta pfP0L+W+PFROWS*I+1,x
        .endrepeat
        dex
        bpl @move
        dec base
        lda base12
        sec
        sbc #12
        sta base12+W
        ldx #$80
moved:  stx fresh
        lda #$80
        sta did
        jmp column
newRow: and #15                         ; the row that came in, a frame later
        sta spx
        clc
        adc base
        tax
        lda #1
        sta did
        lda #0
        sta fresh
        cpx wreg
        bne :+
        lda #$40
:       ldy #5 + 10 * TALL
        jsr spec2
        ldx spx
        jmp row

; ---- row X on screen anew: blocks where the map has them in row t1 / t2 (bits), spc where the flags spm are set
        .if !TALL
spec:   ldy #0
        .endif
spec2:  sta spm                         ; row X of the map; A: flags, Y: 4 dots
        sty spc
        lda #0
        sta t1
        sta t2
        cpx #14 + 2 * TALL
        bcs @high
        cpx #8
        bcs :+
        lda bits,x
        sta t1
        rts
:       lda bits-8,x
        sta t2
@high:  rts
row:    stx spy
        lda #0
        sta bb+5
        sec                             ; from the column that has just left on: 11
        lda rp
        sbc #10
        sta t3
        lda rp+1
        sbc #0
        sta t4
        ldy #10
@col:   lda (t3),y
        tax
        lda drawLo,x
        and t1
        bne @full
        lda drawHi,x
        and t2
        bne @full
        .if TALL
        lda flags,x
        and spm
        beq :+
        lda flags,x
        bit spm
        bpl @hangs
        and #$20                        ; the pit's middle: big spikes there?
        beq @same
        lda spc
        cmp #5
        bne :+
        lda #6
        bne :+
@hangs: and #$10                        ; small ones below a ceiling: every other dot, nothing in row 9
        beq @same
        lda spc
        eor #6
        beq :+
        lda #5
        bne :+
@same:  lda spc
        bne :+
        .else
        lda drawHi,x
        and spm
        beq :+
        lda spc
        bne :+
        .endif
@full:  lda #15
:       sta t0
        tya
        lsr
        tax
        bcs @odd
        lda t0                          ; an even one: the upper 4 dots of byte X
        asl
        asl
        asl
        asl
        ora bb,x
        sta bb,x
        dey
        bpl @col
        bmi @shift
@odd:   lda t0
        sta bb,x
        dey
        bpl @col
@shift: ldy sub                         ; sub + 1 dots have left
@one:   asl bb+5
        rol bb+4
        rol bb+3
        rol bb+2
        rol bb+1
        rol bb
        dey
        bpl @one
        ldy spy
        lda bb
        jsr high
        sta pfP0L+W,y
        lda bb+1
        and #15
        tax
        lda mirrorLo,x
        sta t0
        lda bb+2
        jsr high
        ora t0
        sta pfP2L+W,y
        lda bb
        asl
        asl
        asl
        asl
        sta t0
        lda bb+1
        lsr
        lsr
        lsr
        lsr
        ora t0
        sta pfP1L+W,y
        lda bb+2
        and #15
        tax
        lda mirrorHi,x
        sta pfP0R+W,y
        lda bb+3
        sta pfP1R+W,y
        lda bb+4
        lsr
        lsr
        lsr
        lsr
        tax
        lda mirrorLo,x
        sta t0
        lda bb+4
        and #15
        tax
        lda mirrorHi,x
        ora t0
        sta pfP2R+W,y
        rts
high:   lsr
        lsr
        lsr
        lsr
        tax
        lda mirrorHi,x
        rts
        .if HALF = 1                    ; (here: so that no branch over a page's end reads a bank switch, see `stray` in sim2600.py)
        .include "mirror.inc"
        .endif
        .if HALF = 2
        .include "iconselect.s"
        .endif
