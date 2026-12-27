; The title and the level select: in Stereo Madness's banks, the pictures in its music bank, all else (the frame, the stick) in
; bank 5. What did not fit goes to the cartridge's RAM: 128 bytes for the title (`mdata`, bank 1), 107 for a level's name and what is around it (`MNAMES`,
; bank 9). The menu's song is in bank 2. A level's start (boot) clears
; everything else.
        .if HALF <> 1
menuCold = 0
menuBack = 0
menuDraw = 0
        .if HALF = 0
        .segment "LOGIC"
        .include "menu.inc"
        .segment "MUSIC"
        .endif

        .else
VDELP0 = $25
VDELP1 = $26
mvars = gp
mpat = level + 1       ; the pattern of each double line
msel = mvars            ; the level
mscr = mvars + 1        ; 0 the title, 1 the level select
mheld = mvars + 2       ; nothing counts until everything has been let go
mgo = mvars + 3         ; to a level
mt = mvars + 4
mup = mvars + 5         ; the cube's lowest double line, its picture, its colours
mcp = mvars + 6
mtp = mvars + 8
mend = mpat + 44
mhue = mpat + 45
mj = mtp                ; from bank 5: how far the jump is
mstep = mpat + 46     ; which hue of the title, and where its ground is
mseam = mpat + 47
mg0 = mpat + 48       ; the ground's playfield
mg1 = mpat + 49
mg2 = mpat + 50
ml = mg0
        .assert mg2 < icon, error, "menu: memory"
mptr = mvars + 10       ; 6 columns of the name
mcol = mvars + 22       ; the colours of the patterns
mnew = mvars + 33       ; the song starts
mmask = mvars + 34      ; which dots of the cube show,
mflip = mvars + 35      ; whether it is mirrored, where it is
mcx = mvars + 36
micn = mvars + 37       ; who is on the screen: bits 6, 7 the icon, 0: its ship
mrnd = mvars + 38


; ================================================================ bank 5
        .segment "LOGIC"
menuIn: bcs menuBack
menuCold:
        cld
        lda INTIM                       ; whatever is there: by chance
        eor mstep
        tay
        ldx #0
        txa
@clear: dex
        txs
        pha
        bne @clear
        ldx #$FF
        txs
        inc msel
        sty mrnd
        sty micn
        jmp msong
menuBack:                               ; from level A
        sta msel
        ldx #$FF
        txs
        stx mscr
        inx
        stx mgo
        stx mseam
msong:  lda #1
        sta mnew
mshow:  lda #$80
        sta mheld
mPictures:                              ; a black frame with the time to get this screen's pictures
        lda INTIM
        bne mPictures
        sta WSYNC
        lda #2
        sta VSYNC
        sta WSYNC
        sta WSYNC
        sta WSYNC
        lda #0
        sta VSYNC
        lda #19
        sta T1024T
        jsr mget
:       lda INTIM
        bne :-
        ldx #MREST
:       sta WSYNC
        dex
        bne :-
        lda #8                          ; the rest: until the next frame begins
        sta TIM64T
mwait:  lda INTIM
        bne mwait
        sta WSYNC

mframe: lda #2
        sta VBLANK
        sta VSYNC
        sta WSYNC
        sta WSYNC
        sta WSYNC
        lda #0
        sta VSYNC
        lda mgo
        beq @stay
        lda msel                        ; bank 1 of its four
        asl
        asl
        tax
        inx
        cpx #5
        bne :+
        jmp boot
:       jmp far
@stay:  lda #43
        sta TIM64T
        inc frames
        bne :+
        inc mstep
:       lda frames                      ; its ground goes by: a seam every 20 dots
        lsr
        bcs :+
        dec mseam
        bpl :+
        lda #19
        sta mseam
:       lda mscr                        ; who: on the title anyone, another one each time
        beq :+
        lda icon
        jmp @who
:       lda frames
        and #127
        cmp #90
        bne @same
        lda mrnd                        ; (all 256 numbers, then again)
        asl
        asl
        clc
        adc mrnd
        clc
        adc #113
        sta mrnd
        and #63
        cmp #13                         ; one in five: a ship
        lda mrnd
        and #$C0
        bcs @who
        ora #1
@who:   sta micn
@same:  ldx #3                          ; the last jump that has begun: how long ago
:       sec
        lda frames
        sbc mstart,x
        bcs :+
        dex
        bpl :-
:       cmp #32
        bcc :+
        lda #32
:       sta mj
        stx mup
        lda #1                          ; the picture, by the way of the song's start; the next wait has begun after it
        sta over
        jsr doStart

        lda SWCHA
        eor #$FF
        and #$F0
        sta mt
        lda SWCHB
        and #3
        eor #3
        ora mt                          ; 1: Reset, 2: Select, 10 - 80: up, down, left, right
        tax
        lda #$80                        ; the button. (`bit INPT4`, `bpl`: Stella looks for these to know that this is a
        bit INPT4                       ; game for the joystick; without them it plugged in paddles)
        bpl :+
        lda #0
:       sta mt
        txa
        ora mt
        ldy mheld
        sta mheld
        tya
        bne @hold                       ; still held
        lda mscr
        bne @select
        lda mt                          ; the title: on with the button
        bne @other
        beq @hold
@icon:  lda #1                          ; up, down: the icon select (bank 11)
        ldx #11
        jsr far
        jsr mget                        ; (its pictures were in the same memory)
@hold:  jmp mwait
@select:
        lda mt
        sta mgo
        bne @hold
        txa
        beq @hold
        and #$30
        bne @icon
        dex
        beq @title
        ldy msel
        cpx #$3F                        ; to the left
        beq @back
        iny
        cpy #LEVELS
        bcc @level
        ldy #0
        beq @level
@back:  dey
        bpl @level
        ldy #LEVELS - 1
@level: sty msel
        jsr mget
        bmi @hold
@title: txa
@other: sta mscr
        jmp mshow

mget:   ldx #15                         ; to the cartridge's RAM: the title's pictures, or the level's name
:       lda mfetch,x
        sta mpat,x
        dex
        bpl :-
        ldy #127
        lda mscr
        beq :+
        ldx msel
        lda mnameLo,x
        sta mpat + 4
        lda mnameHi,x
        sta mpat + 5
        lda #$E9                        ; bank 9
        sta mpat + 1
        ldy #NAMES - 1
:       jmp mpat
MREST = 10
mnameLo: .byte <MNAMES, <(MNAMES + NAMES), <(MNAMES + 2 * NAMES), <(MNAMES + 3 * NAMES)
mnameHi: .byte >MNAMES, >(MNAMES + NAMES), >(MNAMES + 2 * NAMES), >(MNAMES + 3 * NAMES)
        .assert * - mnameHi = LEVELS, error, "menu: names"
mstart: .byte 10, 46, 158, 222          ; when it jumps
mfetch: .byte $8D, $E1, $1F             ; runs in the RAM: sta $1FE1 (bank 1)
        .byte $B9, <MDATA, >MDATA       ; lda MDATA,y
        .byte $99, <SCW, >SCW           ; sta SCW,y
        .byte $88, $10, $F7             ; dey, bpl
        .byte $8D, $E5, $1F, $60        ; sta $1FE5, rts

; ================================================================ bank 6
        .segment "MUSIC"
menuDraw:
        ldx #0
        stx REFP0
        dex
        stx mmask
        lda mnew
        beq :+
        lsr mnew
        jsr farGo
:       jsr farMusic
        ldx #MPATS - 1
:       lda mpatCol,x
        sta mcol,x
        dex
        bpl :-
        lda #>mcubes
        sta mcp+1
        lda mscr
        beq title
        jmp select

; ---------------------------------------------------------------- the title
title:  ldx #43
:       lda mtiles,x
        sta mpat,x
        dex
        bpl :-
        lda mstep                       ; the sky changes slowly
        and #7
        tax
        lda mhues,x
        sta mhue
        ora #2
        ldx #3
:       sta mcol,x
        dex
        bpl :-
        lda mhue
        ora #4
        sta COLUBK
        lda #0                          ; the ground's seams
        sta mg0
        sta mg1
        sta mg2
        lda mseam
        ldy #<mg0
        clc
        adc #4
        cmp #8
        bcc @put
        ldy #<mg2
        sbc #16
        bcs @put
        ldy #<mg1                        ; its bits the other way round
        eor #7
        and #7
@put:   tax
        lda mbit,x
        sta 0,y
        ; the cube runs by, two dots a frame, and is away for a while: 0 .. at the left edge, 160 .. at the right one
        ldy #$FF
        lda frames
        asl
        cmp #16
        bcs @in
        lsr                             ; as far in as it is, its right dots: they come round the screen's end
        tax
        cpx #6
        bcc :+
        ldx #5                          ; (no way to put it further right)
:       txa
        asl
        adc #154
        ldy mbit,x
        dey
        jmp @there
@in:    sta mt
        cmp #160
        bcc @whole
        sbc #160
        lsr
        tax
        cpx #6
        bcs @away
        lda #0                          ; its left dots
        sbc mbit,x
        adc #1
        tay
@whole: lda mt
        sec
        sbc #6
        bne @there
@away:  ldy #0
        lda #164
@there: sta mcx
        sty mmask
        ; its jumps, half a turn each
        ldx mup
        lda mj
        lsr
        tay
        lda mjump,y
        sta mup
        lda mj
        asl
        adc mj
        lsr
        lsr
        lsr
        lsr                             ; 0 .. 6
        cpx #1
        beq @second
        cpx #3
        beq @second
        cpx #$FF
        bne :+
@second:
        clc
        adc #6
:       ldy #0
        cmp #7
        bcc :+
        cmp #12
        beq @round
        eor #$FF                        ; the other half of the turn: mirrored
        adc #12
        ldy #8
        .byte $2C                       ; (bit: the next two bytes do nothing)
@round:
        lda #0
:       sty mflip
        jsr micon
        lda micn
        lsr
        bcc :+
        inc mup
        inc mup
        lda #<mship
        sta mcp
        lda #0
        sta mflip
:       lda #5                          ; the button: player 0 its triangle, twice as wide, player 1 the cross, four times
        sta NUSIZ0
        lda #7
        sta NUSIZ1
        lda #XTRI
        ldx #0
        jsr mpos
        lda #XCROSS
        inx
        jsr mpos
        jsr mmove
        jsr vbEnd
        ldx #5
        jsr lines
        ldx #4                          ; the logo: another picture left and right
        ldy #5
@logo:  sta WSYNC
        lda mlogoC,x
        sta COLUPF
        lda mlogo,x
        sta PF0
        lda mlogo+5,x
        sta PF1
        lda mlogo+10,x
        sta PF2                         ; 28
        lda mlogo+15,x
        sta PF0
        lda mlogo+20,x
        sta PF1                         ; 42
        lda mlogo+25,x
        dey
        sta PF2                         ; 51
        bne @logo
        ldy #5
        dex
        bpl @logo
        jsr mclear
        ldx #43                         ; tiles
        lda #29
        jsr mpairs
        ldx #3
        jsr mclear2
        lda #1
        sta CTRLPF
        lda #$AC
        sta COLUPF
        lda #$1E
        sta COLUP0
        ldx #11
@button:
        sta WSYNC
        lda mbutG1,x
        sta GRP1
        lda mbutC,x
        sta COLUP1
        lda mbutG0,x
        sta GRP0
        lda mbutP2,x
        sta PF2                         ; 28
        sta WSYNC
        dex
        sta WSYNC
        bpl @button
        jsr mclear
        sta CTRLPF
        lda mflip
        sta REFP0
        lda mcx                         ; (this far right its place takes a line more)
        cmp #120
        bcs :+
        sta WSYNC
:       ldx #0
        jsr mpos
        jsr mmove
        ldx #29                         ; tiles and the cube
        lda #$FF
        jsr mpairs
        lda #$0E                        ; the ground
        sta WSYNC
        sta COLUBK
        ldy #0
        sty PF0
        sty PF1
        sty PF2
        sty GRP0
        lda mhue
        ora #6
        sta WSYNC
        sta COLUBK
        sta COLUPF
        sta WSYNC
        lda mhue
        sta WSYNC
        sta COLUBK
        lda mg0
        sta PF0
        lda mg1
        sta PF1
        lda mg2
        sta PF2
        ldx #24
        jsr lines
        jmp mdone

; ---------------------------------------------------------------- the level select
mhues:  .byte $80, $70, $60, $50, $60, $70, $80, $90
select: ldx msel
        lda mskies,x
        sta mhue
        ora #2
        sta COLUBK
        lda #<mnames + 5                ; the name's columns
        ldx #0
:       sta mptr,x
        ldy #>mnames
        sty mptr+1,x
        clc
        adc #10
        inx
        inx
        cpx #12
        bne :-
        lda frames                      ; the cube hops
        and #63
        cmp #16
        bcc :+
        lda #0
:       lsr
        tax
        lda mhop,x
        sta mup
        lda #0
        jsr micon
        ldx #MTOP                       ; the corners: below, 3 double lines a step
:       lda #4
        cpx #18
        bcs @blank
        lda mthird,x
        adc #5
@blank: sta mpat,x
        dex
        bpl :-
        lda #3                          ; the name: 48 dots, both players three times
        sta NUSIZ0
        sta NUSIZ1
        lda #$0E
        sta COLUP0
        sta COLUP1
        lda #1
        sta CTRLPF
        lda #XNAME
        ldx #0
        jsr mpos
        lda #XNAME + 8
        inx
        jsr mpos
        jsr mmove
        jsr vbEnd
        sta WSYNC
        lda #$CA                        ; the ornament at the top
        sta COLUPF
        lda #$FF
        sta PF2
        ldx #4
        jsr lines
        lda #$AC
        sta COLUPF
        lda #$FC
        sta PF2
        ldx #3
        jsr lines
        lda #0
        sta PF2
        lda #1
        sta VDELP0
        sta VDELP1
        ldx #MCROWN
        jsr lines
        lda msel                        ; a crown on the box: the level has been beaten
        lsr
        tax
        lda saved,x
        bcs :+
        asl
:       tax                             ; (its sign)
        bmi :+
        lda mhue                        ; none
        ora #2
        .byte $2C                       ; (bit: skips two bytes)
:       lda #$1E
        sta COLUPF
        ldy #3
@crown: lda mcrown,y
        sta PF2
        ldx #4
        jsr lines
        dey
        bpl @crown
        jsr medge
        ldx #8
        jsr lines
        jsr mtext
        ldx #10                         ; the second word
:       lda mptr,x
        sec
        sbc #5
        sta mptr,x
        dex
        dex
        bpl :-
        ldx #3
        jsr lines
        jsr mtext
        lda mhue                        ; below the box: the sky (also for the coins)
        ora #2
        sta mhue
        ldx #9
        jsr lines
        jsr medge
        jsr mclear
        sta VDELP0
        sta VDELP1
        lda msel                        ; the coins: player 0 the rings, player 1 those brought home
        lsr
        tax
        lda saved,x
        bcc :+
        lsr
        lsr
        lsr
:       and #7
        tay
        lda mcoinN,y
        sta NUSIZ1
        lda #$1C
        sta COLUP0
        cpy #1
        bcs :+
        lda mhue                        ; none
:       sta COLUP1
        lda mcoinX,y
        ldx #1
        jsr mpos
        lda #XCOIN
        dex
        jsr mpos
        jsr mmove
        lda #$0E
        sta COLUPF
        ldx #10
@arrow: sta WSYNC
        lda marrow0,x
        sta PF0
        lda #$80
        sta PF1
        lda mring,x
        sta GRP0
        lda mfull,x
        sta GRP1                        ; 28
        dex
        sta WSYNC
        bpl @arrow
        jsr mclear
        lda #5
        sta NUSIZ0
        lda #XHOP
        ldx #0
        jsr mpos
        jsr mmove
        ldx #MTOP
        lda #$FF
        jsr mpairs
        sta WSYNC

; ---------------------------------------------------------------- after both
mdone:  lda #2
        sta VBLANK
        jsr mclear
        sta CTRLPF
        lda #36
        sta TIM64T
        rts

; ---------------------------------------------------------------- parts
micon:  ldx micn                       ; the icon's picture A: a face has 7, the square 3, over and over
        cpx #$40
        bcs @face
:       cmp #3
        bcc @put
        sbc #3
        bcs :-
@face:  adc #2
@put:   tax
        lda mangle,x
        sta mcp
        lda micn
        rol
        rol
        rol
        and #3
        tax
        lda mtintAt,x
        sta mtp
        lda #>mcubes
        sta mtp+1
        rts

vbEnd:  lda INTIM
        bne vbEnd
        sta WSYNC
        sta VBLANK
        rts

lines:  sta WSYNC
        dex
        bne lines
        rts

mclear: ldx #1                          ; nothing on the screen; A = 0
mclear2:
        jsr lines
        lda #0
        sta PF0
        sta PF1
        sta PF2
        sta GRP0
        sta GRP1
        sta GRP0
        rts

mpos:   sec                             ; player X to column A, with mmove
        sta WSYNC
@far:   sbc #15
        bcs @far
        .assert >* = >@far, error, "mpos: page"
        eor #$F7
        asl
        asl
        asl
        asl
        sta HMP0,x
        sta RESP0,x
        rts
mmove:  sta WSYNC                       ; HMOVE so late that it leaves no black mark at the left: only to the left, 0 - 15
        ldy #13
@late:  dey
        bne @late
        .assert >* = >@late, error, "mmove: page"
        nop
        nop
        sta HMOVE
        rts

medge:  lda #$0E                        ; the box's edge, then its inside
        sta COLUPF
        lda #$3F
        sta PF1
        lda #$FF
        sta PF2
        ldx #2
        jsr lines
        lda mhue
        sta COLUPF
        lda #$7F
        sta PF1
        rts

        ; double lines X .. A + 1: the playfield's pattern, the cube
mpairs: sta mend
@pair:  sta WSYNC
        ldy mpat,x
        lda mcol,y
        sta COLUPF                      ; 11
        lda mpatP0,y
        sta PF0
        lda mpatP1,y
        sta PF1
        lda mpatP2,y
        sta PF2                         ; 32
        txa
        sec
        sbc mup
        cmp #12
        bcs @none
        tay
        lda (mtp),y
        sta mt
        lda (mcp),y
        and mmask
        jmp :+
@none:  lda #0
:       sta WSYNC
        sta GRP0
        lda mt
        sta COLUP0
        dex
        cpx mend
        bne @pair
        rts

        ; a word of 48 dots, 15 lines; a line is 76 cycles without WSYNC
mtext:  lda #14
        sta ml
        sta WSYNC
        ldy #11
:       dey
        bne :-
        nop
        nop
        nop                             ; 62
@line:  ldy ml                          ; (-14)
        lda mthird,y
        tay
        lda (mptr),y
        sta GRP0
        lda (mptr+2),y
        sta GRP1
        lda (mptr+4),y
        sta GRP0
        lda (mptr+6),y
        sta mt
        .byte $B3, mptr + 8             ; lax (mptr+8),y
        lda (mptr+10),y
        tay
        lda mt
        sta GRP1                        ; 45: the dots 65, 73, 81, 89 must be drawn, 73, 81, 89, 97 not yet
        stx GRP0
        sty GRP1
        sta GRP0
        dec ml
        bpl @line
        .assert >* = >@line, error, "the name: page"
        lda #0
        sta GRP1
        sta GRP0
        sta GRP1
        rts
        .include "menu.inc"
        .endif
