; Music test: plays Dry Out in the keys of build_musictest.py. Joystick left / right: another key. Button: from the start.
; One 4 KB bank per key (F6 bank switching); the code is the same in every bank, at the same address.
        .p02
VSYNC = $00
VBLANK = $01
WSYNC = $02
NUSIZ0 = $04
COLUP0 = $06
COLUPF = $08
COLUBK = $09
CTRLPF = $0A
PF0 = $0D
PF1 = $0E
PF2 = $0F
RESP0 = $10
AUDC0 = $15
AUDF0 = $17
AUDV0 = $19
GRP0 = $1B
INPT4 = $3C
SWCHA = $280
INTIM = $284
TIM64T = $296
BANKS = $1FF6
ZONES = 11              ; 0 empty, 1-8 letter rows, 9 / 10 the volume bars

        .zeropage
ptr:    .res 4          ; both channels interleaved: 0, 2 (+1: high bytes)
ret:    .res 8          ; two levels
ctl:    .res 4          ; ctl, frq: +0, +2
frq     = ctl + 1
vol:    .res 4
wait    = vol + 1
song:   .res 1
stick:  .res 1
keep:   .res 1
grp:    .res ZONES
pf1:    .res ZONES
pf2:    .res ZONES
col:    .res ZONES

        .segment "CODE"
back:   .incbin "back.bin"      ; colour of each line, 256 bytes
zone:   .incbin "zone.bin"      ; which zone it shows, 256 bytes

reset:  sei
        cld
        ldx #0
        txa
@clear: dex
        txs
        pha
        bne @clear
        dex
        txs
        lda #0
        sta song
        jmp choose

; ---- a song: its bank, then its start
choose: ldx song
        lda BANKS,x             ; the same code goes on in the new bank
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
        ldx #7                  ; the letter
@row:   lda letter,x
        sta grp+1,x
        dex
        bpl @row
        lda bright
        sta COLUP0
        sta col+9
        lda bright+1
        sta col+10
        lda #7                  ; four times as wide
        sta NUSIZ0
        lda #1
        sta CTRLPF
        sta WSYNC
        ldx #7                  ; to the middle of the screen
@wait:  dex
        bne @wait
        nop
        sta RESP0

frame:  lda #2
        sta WSYNC
        sta VBLANK
        sta VSYNC
        sta WSYNC
        sta WSYNC
        sta WSYNC
        lda #0
        sta VSYNC
        lda #43                 ; 37 lines
        sta TIM64T

        ldx #2
@write: lda ctl,x               ; last frame's result: always at the same moment
        ldy half,x
        sta AUDC0,y
        lda frq,x
        sta AUDF0,y
        lda vol,x
        sta AUDV0,y
        dex
        dex
        bpl @write
        ldx #2
@tick:  jsr music
        dex
        dex
        bpl @tick

        ldy vol                 ; volume bars
        lda bar1,y
        sta pf1+9
        lda bar2,y
        sta pf2+9
        ldy vol+2
        lda bar1,y
        sta pf1+10
        lda bar2,y
        sta pf2+10

@vb:    lda INTIM
        bne @vb
        ldy #192
        sta WSYNC
        sta VBLANK
@line:  sta WSYNC
        lda back-1,y
        sta COLUBK
        ldx zone-1,y
        lda col,x
        sta COLUPF
        lda pf1,x
        sta PF1
        lda pf2,x
        sta PF2
        lda grp,x
        sta GRP0
        dey
        bne @line
@drawn: sta WSYNC
        lda #2
        sta VBLANK
        lda #33                 ; 29 lines
        sta TIM64T

        ldy song                ; joystick
        lda SWCHA
        and #$C0
        sta keep
        lda INPT4
        and #$80
        lsr
        lsr
        ora keep
        cmp stick
        beq @same
        sta stick
        ldx #0
        asl
        bcs @noright
        iny
        inx
@noright:
        asl
        bcs @noleft
        dey
        inx
@noleft:
        asl
        bcs @nofire
        inx
@nofire:
        cpy #SONGS
        bcc @ok
        ldy #0
        lda song
        bne @ok
        ldy #SONGS-1
@ok:    sty song
        cpx #0
        beq @same
@os1:   lda INTIM
        bne @os1
        jmp choose
@same:
@os:    lda INTIM
        bne @os
        jmp frame

; ---- one frame of channel X (0 or 2)
music:  dec wait,x
        bne done
event:  jsr fetch
        tay
        bpl setvol
        sty keep
        jsr fetch
        cmp #64
        bcs special
        tay
        lda audf,y
        sta frq,x
        lda audc,y
        sta ctl,x
        ldy keep
        jmp setvol
special:
        cmp #$FE
        beq return
        cmp #$FD
        bne call
        lda starts,x            ; FD: from the start
        sta ptr,x
        lda starts+1,x
        sta ptr+1,x
        jmp event
return: lda ret,x
        sta ptr,x
        lda ret+1,x
        sta ptr+1,x
        lda ret+4,x
        sta ret,x
        lda ret+5,x
        sta ret+1,x
        jmp event
call:   tay                     ; 64 + the phrase
        lda ret,x
        sta ret+4,x
        lda ret+1,x
        sta ret+5,x
        lda ptr,x
        sta ret,x
        lda ptr+1,x
        sta ret+1,x
        lda phlo-64,y
        sta ptr,x
        lda phhi-64,y
        sta ptr+1,x
        jmp event
setvol: tya
        and #7
        clc
        adc #1
        sta wait,x
        tya
        lsr
        lsr
        lsr
        and #15
        sta vol,x
done:   rts

fetch:  lda (ptr,x)
        inc ptr,x
        bne :+
        inc ptr+1,x
:       rts

half:   .byte 0, 0, 1
bar1:   .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 3, 7, $F, $1F, $3F, $7F
bar2:   .byte 0, $80, $C0, $E0, $F0, $F8, $FC, $FE, $FF, $FF, $FF, $FF, $FF, $FF, $FF, $FF
        .include "song.inc"     ; starts, letter, bright, audc, audf, phlo, phhi, the stream

        .segment "VECTORS"
        .word reset, reset, reset
