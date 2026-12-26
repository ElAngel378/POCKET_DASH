; The menu, in the music bank of each half: its own level's name, coins and song. Joystick left or right (or Select): the
; other half's; the button starts the level. `saved`: the coins of finished levels, 3 bits each, and which are finished.
mheld = level           ; nothing counts until everything has been let go
mgo = level + 1
mcnt = level + 2
mtmp = level + 3
mup = level + 4
mc0 = level + 6         ; the pictures of the three coins
mc1 = level + 8
mc2 = level + 10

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
        jsr musicGo
        jmp menuOn
menuSwitch:
menuBack:
        lda #0
        ldx #levelEnd - level - 1
@zero:  sta level,x
        dex
        bpl @zero
        txs
        jsr musicGo
@wait:  lda INTIM
        bne @wait
        sta WSYNC
menuOn:
        lda #$80
        sta mheld
        lda #5
        sta NUSIZ0
        lda #6
        sta NUSIZ1
mframe: lda #2
        sta VBLANK
        sta VSYNC
        sta WSYNC
        sta WSYNC
        sta WSYNC
        lda #0
        sta VSYNC
        lda mgo
        beq :+
        lda #>(boot - 1)                ; the level: `boot` in bank 1, by the end of the music's way back
        pha
        lda #<(boot - 1)
        pha
        jmp doMusic + 6
:       lda #43
        sta TIM64T
        inc frames
        jsr music
        ldx #0                          ; the coins: full ones have been brought home
        lda saved
        .if HALF
        lsr
        lsr
        lsr
        .endif
@coin:  lsr
        tay
        lda #<mring
        bcc :+
        lda #<mfull
:       sta mc0,x
        lda #>mring
        sta mc0+1,x
        tya
        inx
        inx
        cpx #6
        bne @coin
        lda frames                      ; the cube hops
        and #63
        cmp #16
        bcc :+
        lda #0
:       lsr
        tax
        lda mhop,x
        sta mup
        sta WSYNC
        ldx #8
:       dex
        bne :-
        sta RESP0
        sta WSYNC
        ldx #6
:       dex
        bne :-
        nop
        sta RESP1
        lda #MSKY
        sta COLUBK
@vb:    lda INTIM
        bne @vb
        sta WSYNC
        sta VBLANK
        ; the words
        ldx #MROWS - 1
@row:   lda #5
        sta mcnt
@line:  lda mcol,x
        sta WSYNC
        sta COLUPF
        lda mP0L,x
        sta PF0
        lda mP1L,x
        sta PF1
        lda mP2L,x
        sta PF2                         ; 24
        lda mP0R,x
        sta PF0                         ; 31
        nop
        lda mP1R,x
        sta PF1                         ; 40
        bit mtmp
        lda mP2R,x
        sta PF2                         ; 50
        dec mcnt
        bne @line
        dex
        bpl @row
        ; the coins: GRP1 changes between them
        lda #$1C
        sta COLUP1
        ldy #13
@coins: sta WSYNC
        sty mcnt
        lda (mc2),y
        sta mtmp
        lda (mc1),y
        tax
        lda (mc0),y
        sta GRP1                        ; 26
        ldy mtmp
        nop
        nop
        nop
        nop
        bit mtmp
        bit mtmp
        stx GRP1                        ; 46
        nop
        nop
        nop
        nop
        sty GRP1                        ; 57
        ldy mcnt
        dey
        bpl @coins
        iny
        sta WSYNC
        sty GRP1
        ; the cube
        sec
        lda #10
        sbc mup
        tax
@above: sta WSYNC
        dex
        bne @above
        ldx #9
@cube:  lda mtint,x
        ldy mcube,x
        sta WSYNC
        sta COLUP0
        sty GRP0
        sta WSYNC
        dex
        bpl @cube
        ldx mup
        inx
        lda #0
@below: sta WSYNC
        sta GRP0
        dex
        bne @below
        lda #$0E                        ; the ground
        ldy #MGROUND
        sta COLUBK
        sta WSYNC
        sty COLUBK
        ldx #2
        lda #MDARK
@edge:  sta WSYNC
        dex
        bne @edge
        sta COLUBK
        ldx #MLEFT
@floor: sta WSYNC
        dex
        bne @floor
        lda #2
        sta VBLANK
        lda #36
        sta TIM64T
        ; the stick and the button
        lda SWCHA
        eor #$FF
        and #$C0
        sta mtmp
        lda SWCHB
        and #2
        eor #2
        ora mtmp                        ; not zero: the other level
        tax
        lda #$80                        ; the button. (`bit INPT4`, `bpl`: Stella looks for these to know that this is a
        bit INPT4                       ; game for the joystick; without them it plugged in paddles)
        bpl :+
        lda #0
:       sta mtmp
        txa
        ora mtmp
        ldy mheld
        sta mheld
        tya
        bne @over                       ; still held
        cpx #0
        beq :+
        jmp doOther
:       lda mtmp
        sta mgo
@over:  lda INTIM
        bne @over
        sta WSYNC
        jmp mframe
MLEFT = 194 - MROWS * 5 - 14 - 1 - 10 - 20 - 1 - 4
        .include "menu.inc"
        .assert >mring = >(mring + 13) && >mfull = >(mfull + 13) && >mring = >mfull, error, "the coins: pages"
