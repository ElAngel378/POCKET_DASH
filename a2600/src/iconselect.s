; The icon select: from the level select with the stick up or down. In Back on Track's banks, where there was room: its frame
; loop and the drawing in bank 11, the stick and the pictures in bank 10; what is on the screen goes to the cartridge's RAM.
; The song goes on in bank 2. A few bytes of code in the RAM lead from one to another.
mvars = gp                              ; (as in menu.s)
mheld = mvars + 2
mt = mvars + 4
mdot = mvars + 5                        ; which dot
mout = mvars + 6                        ; 1: back
icu = mvars + 10                        ; the cube, its colours, those of the ship
ict = mvars + 12
ist = mvars + 14
iram = level + 1
IBOX = $90
scube = SCR + 64                        ; (the level's name before it stays)
stint = SCR + 76
sship = SCR + 88
sshipC = SCR + 100

        .segment "MUSIC"
        .include "iconwhich.inc"
        ; left, right: another icon; anything else: back
ilogic: lda #0
        sta mout
        lda SWCHB
        and #3
        eor #3
        sta mt
        bit INPT4
        bmi :+
        inc mt
:       lda SWCHA
        eor #$FF
        and #$F0
        ora mt
        ldy mheld
        sta mheld
        tax
        beq @same
        tya
        bne @same                       ; still held
        ldy #$40
        txa
        asl
        bcs @turn                       ; right
        ldy #$C0
        asl
        bcs @turn
        inc mout
        bne @same
@turn:  tya
        clc
        adc saved
        sta saved
@same:  lda saved                       ; the icon
        rol
        rol
        rol
        and #3
        tax
        lda icubeLo,x
        sta icu
        lda itintLo,x
        sta ict
        lda ishipLo,x
        sta ist
        lda idot,x
        sta mdot
        lda #>icons
        sta icu+1
        sta ict+1
        sta ist+1
        ldy #11
@copy:  lda (icu),y
        sta scube+W,y
        lda (ict),y
        sta stint+W,y
        lda iship,y
        sta sship+W,y
        lda (ist),y
        sta sshipC+W,y
        dey
        bpl @copy                       ; (over a page's end the 6507 also reads at FFxx: never a bank switch, FFE0 - FFEF)
        .assert <@copy >= $F0 || <@copy < $E0 || >@copy = >*, error, "ilogic: bank switch"
        rts
        .include "iconpics.inc"

        .segment "SPARE"

iedge:  lda #$0E                        ; two white lines, then the box
        sta COLUPF
        lda #$1F
        sta PF1
        lda #$FF
        sta PF2
        ldx #2
        jsr ilines
        lda #IBOX
        sta COLUPF
        rts
ilines: sta WSYNC
        dex
        bne ilines
iret:   rts

icode:  .byte $8D, $E2, $1F             ; runs in the RAM: sta $1FE2 (bank 2)
        .byte $20, <IMUSIC, >IMUSIC     ; jsr music
        .byte $8D, $EA, $1F             ; sta $1FEA (bank 10)
        .byte $20, <ilogic, >ilogic     ; jsr ilogic
        .byte $8D, $EB, $1F, $60        ; sta $1FEB, rts
imusEnd: .byte $8D, $E5, $1F, $60       ; back to bank 5: sta $1FE5, rts
icodeEnd:

iconScreen:
        ldx #icodeEnd - icode - 1
:       lda icode,x
        sta iram,x
        dex
        bpl :-
iframe: lda INTIM
        bne iframe
        sta WSYNC
        lda #2
        sta VBLANK
        sta VSYNC
        sta WSYNC
        sta WSYNC
        sta WSYNC
        lda #0
        sta VSYNC
        sta REFP0
        lda #43
        sta TIM64T
        inc frames
        jsr iram                        ; music, the stick
        lda #7                          ; both four times as wide
        sta NUSIZ0
        sta NUSIZ1
        lda #IBOX + 2
        sta COLUBK
        sta WSYNC
        ldx #5
:       dex
        bne :-                          ; 26
        nop
        nop
        nop
        sta RESP0                       ; 35
        jsr iret
        sta RESP1                       ; 50
:       lda INTIM
        bne :-
        sta WSYNC
        sta VBLANK
        ; ICONS: another picture left and right
        ldx #ITOP
        jsr ilines
        ldx #4
        ldy #4
@text:  sta WSYNC
        txa
        asl
        adc #$C6
        sta COLUPF                      ; 9
        lda itext,x
        sta PF1
        lda itext+5,x
        sta PF2                         ; 23
        lda itext+10,x
        sta PF0                         ; 30
        lda itext+15,x
        nop
        sta PF1                         ; 39
        lda #0
        nop
        nop
        nop
        sta PF2                         ; 50
        bit mt
        sta PF0                         ; 56
        dey
        bne @text
        ldy #4
        dex
        bpl @text
        lda #0
        sta WSYNC
        sta PF1
        lda #1
        sta CTRLPF
        ldx #18
        jsr ilines
        ; the box: the cube and the ship, the arrows beside it
        jsr iedge
        ldx #12
        jsr ilines
        lda #23
        sta mt
        ldy #11
        ldx #IBOX
        sta WSYNC
@row:   lda scube,y
        sta GRP0
        lda stint,y
        sta COLUP0                      ; 14
        lda sship,y
        sta GRP1
        nop
        nop
        nop
        stx COLUPF                      ; 30: the box's, between the arrow and the box
        lda sshipC,y
        sta COLUP1
        lda #$0E                        ; 39
        ldy mt
        jsr iret
        bit mt
        nop
        nop
        nop
        nop
        sta COLUPF                      ; 68: the arrow's
        sta WSYNC
        lda iarrow,y
        sta PF0
        lsr                             ; (bit 0: its fifth dot)
        lda #$3F
        ror
        sta PF1                         ; 16
        dec mt
        nop
        nop
        nop
        stx COLUPF                      ; 30
        lda mt
        lsr
        tay
        lda #$0E                        ; 39
        jsr iret
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        sta COLUPF                      ; 68
        nop
        bit mt
        bpl @row                        ; 76
        .assert >* = >@row, error, "iconselect: page"
        lda #0
        sta GRP0
        sta GRP1
        stx COLUPF
        ldx #12
        jsr ilines
        jsr iedge
        lda #0
        sta PF1                         ; (in time: 22, 25)
        sta PF2
        sta WSYNC
        nop
        nop
        nop
        nop
        ; a dot for each icon, and the one that is chosen
        ldx #6
:       dex
        bne :-
        sta RESP0
        sta WSYNC
        nop
        nop
        nop
        nop
        ldx #6
:       dex
        bne :-
        sta RESP1
        ldx #9
        jsr ilines
        lda #$1E
        sta COLUP0
        lda #$96
        sta COLUP1
        lda mdot
        sta GRP0
        lda #$AA
        sta GRP1
        ldx #6
        jsr ilines
        stx GRP0
        stx GRP1
        stx GRP0                        ; (its delayed copy too: the level select shows that one)
        ldx #IREST
        jsr ilines
        ; the corners
        ldy #5
@corner:
        ldx icorner0,y
        lda icornerC,y
        sta WSYNC
        sta COLUPF
        stx PF0
        lda icorner1,y
        sta PF1
        ldx #5
        jsr ilines
        dey
        bpl @corner
        lda #2
        sta VBLANK
        stx PF0
        stx PF1
        stx CTRLPF
        lda #36
        sta TIM64T
        lda mout
        bne :+
        jmp iframe
:       jmp iram + imusEnd - icode
        .include "iconselect.inc"
