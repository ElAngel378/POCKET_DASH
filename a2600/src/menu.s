; The title and the level select. All of it is in the music bank of the second half; the first half's has only the ways to
; and from it (`far...`, at the bank's start, switch in the middle: the same bytes at the same place in both halves).
; `saved`: the coins of finished levels, 3 bits each, and which are finished. A level's start (boot) clears everything else.
        .if HALF = 0
menuCold = 0
menuBack:                               ; from this level: A = its number
        lda #0
        jmp doOther
menuSwitch:                             ; and to it
        lda #>(boot - 1)                ; `boot` in bank 1, by the end of the music's way back
        pha
        lda #<(boot - 1)
        pha
        jmp doMusic + 6
mPictures:                              ; a black frame with the time for it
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
        lda #>mdata
        sta mcopy+1
        ldy #127
:       lda (mcopy),y
        sta SCW,y
        dey
        bpl :-
:       lda INTIM
        bne :-
        ldx #MREST
:       sta WSYNC
        dex
        bne :-
        lda #8                          ; the rest: until the next frame begins
        sta TIM64T
        rts
MREST = 10
        .include "menu.inc"

        .else
mPictures = 0
VDELP0 = $25
VDELP1 = $26
mvars = gp
mpat = level + 1       ; the pattern of each double line
msel = mvars            ; the level
mscr = mvars + 1        ; 0 the title, 1 the level select
mheld = mvars + 2       ; nothing counts until everything has been let go
mgo = mvars + 3
mt = mvars + 4
mup = mvars + 5         ; the cube's lowest double line, its picture, its colours
mcp = mvars + 6
mtp = mvars + 8
mend = mpat + 44
mhue = mpat + 45
mstep = mpat + 46     ; which hue of the title, and where its ground is
mseam = mpat + 47
mg0 = mpat + 48       ; the ground's playfield
mg1 = mpat + 49
mg2 = mpat + 50
ml = mpat + 51
mptr = mcopy            ; 6 columns of the name
mcol = mvars + 22       ; the colours of the patterns

menuCold:
        sei
        cld
        ldx #0
        txa
@clear: dex
        txs
        pha
        bne @clear
        ldx #$FF
        txs
        inc msel
        jsr mCopy
        jsr mGo
        jmp menuOn
menuBack:
        lda #1
menuSwitch:
        sta msel
        ldx #$FF
        txs
        stx mscr
        lda #0
        sta mgo
        sta mstep
        sta mseam
        sta VDELP0
        jsr mCopy
        jsr mGo
@wait:  lda INTIM
        bne @wait
        sta WSYNC
menuOn: lda #$80
        sta mheld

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
        lda msel
        bne :+
        jmp doOther
:       lda #>(boot - 1)
        pha
        lda #<(boot - 1)
        pha
        jmp doMusic + 6
@stay:  lda #43
        sta TIM64T
        inc frames
        bne :+
        inc mstep
:       lda msel
        beq :+
        jsr music
        jmp @played
:       jsr farMusic
@played:
        ldx #MPATS - 1
:       lda mpatCol,x
        sta mcol,x
        dex
        bpl :-
        lda #>mcubes
        sta mcp+1
        sta mtp+1
        lda mscr
        beq title
        jmp select

; ---------------------------------------------------------------- the title
title:  ldx #43
:       lda mtiles,x
        sta mpat,x
        dex
        bpl :-
        lda mstep                       ; the sky's colour changes slowly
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
        ; the ground goes by: a seam every 20 dots
        lda frames
        lsr
        bcs @seam
        dec mseam
        bpl @seam
        lda #19
        sta mseam
@seam:  lda #0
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
        ; the cube: a jump every 64 frames, a quarter turn each
        lda frames
        and #63
        cmp #32
        bcc :+
        lda #0
:       lsr
        tax
        lda mjump,x
        sta mup
        txa
        lsr
        lsr
        tax
        lda mangle,x
        sta mcp
        ldy #<mtint
        cpx #0
        beq :+
        ldy #<(mtint + 12)
:       sty mtp
        lda #5                          ; the button: player 0 its triangle, twice as wide, player 1 the cross, four times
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
        lda #XCUBE
        ldx #0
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
        ldx #25
        jsr lines
        jmp mdone

; ---------------------------------------------------------------- the level select
select: ldx msel
        lda mskies,x
        sta mhue
        ora #2
        sta COLUBK
        lda mnameAt,x                   ; the name's columns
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
        lda #<mcubes
        sta mcp
        lda #<mtint
        sta mtp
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
        ldx #19
        jsr lines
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
        lda saved                       ; the coins: player 0 the rings, player 1 those brought home
        ldx msel
        beq :+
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

; ---------------------------------------------------------------- after both: the stick, the button, the switches
mdone:  lda #2
        sta VBLANK
        jsr mclear
        sta CTRLPF
        lda #36
        sta TIM64T
        lda SWCHA
        eor #$FF
        and #$C0
        sta mt
        lda SWCHB
        and #3
        eor #3
        ora mt                          ; 1: Reset, others: another level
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
        bne @over                       ; still held
        lda mscr
        bne @select
        lda mt                          ; the title: on with the button
        beq @over
        lda #1
        bne @other
@select:
        lda mt
        sta mgo
        bne @over
        txa
        beq @over
        dex
        beq @title
        lda msel
        eor #1
        sta msel
        jsr mGo
        jmp @over
@title: txa
@other: sta mscr
        jsr mCopy
@over:  lda INTIM
        bne @over
        sta WSYNC
        jmp mframe

; ---------------------------------------------------------------- parts
mCopy:  lda mscr                        ; the pictures of this screen
        beq :+
        lda #$80
:       sta mcopy
        jmp farCopy
mGo:    lda msel
        beq :+
        jmp musicGo
:       jmp farGo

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
:       sbc #15
        bcs :-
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
:       dey
        bne :-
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
