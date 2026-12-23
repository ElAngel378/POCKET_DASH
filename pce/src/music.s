; Music player. The songs come from tools/mus_compile.py, which describes the bytes.
;
;   mus_init   once, before anything else
;   mus_play   A = song; starts at the next timer interrupt
;   mus_stop   silence
;   mus_irq    the timer interrupt
;   smp_start  the sample at smp_ptr (page 2), smp_bank, over the song or without one. The timer then runs at 6991 Hz
;              and the song's ticks are counted off it (smp_left)
;
; The interrupt borrows pages 2-5 (the song, 32 KB) and 6 (waves) and puts them back.

.setcpu "huc6280"
.include "pce.inc"
.export mus_init, mus_play, mus_stop, mus_irq
.exportzp mus_vol, mus_ended
.export smp_start
.exportzp mus_ahead
.import plain, _practice
.exportzp smp_on, smp_ptr, smp_bank
.import song_bank, song_step, song_whole, song_split
.import song_ptr_lo, song_ptr_hi, song_rot_lo, song_rot_hi
.import __WAVE_BANK__

CHANS = 4
SMP_CHAN = 3                    ; the PSG channel of samples (and of the sounds)

.macro next                     ; A = the stream's next byte
        lda (ptr,x)
        inc ptr,x
        bne :+
        inc ptr+1,x
:
.endmacro

.zeropage
ptr:       .res CHANS * 2       ; next byte of each channel's stream
rot:       .res CHANS * 2       ; next wave phase
back:      .res CHANS * 2       ; where a call returns to
; one byte each, two apart, so that X serves these and the pointers
wait:      .res CHANS * 2       ; ticks until the next bundle
calls:     .res CHANS * 2       ; bundles left in the call, 0 = none
mus_vol:   .res CHANS * 2       ; register 4 as last set
step:      .res 1               ; timer: 1/256 units added each interrupt
whole:     .res 1
acc:       .res 1
split:     .res 1               ; interrupts per tick
left:      .res 1
bank:      .res 1
chan:      .res 1
mus_ended: .res 1               ; 1 once a song without a loop is over
tmp:       .res 2
mus_on:    .res 1
mus_ahead: .res 3               ; how far the song is ahead of the level, in 1/256 of the timer's 1024 cycles, + AHEAD
mus_sel:   .res 1               ; the channel the player works on: a sample's interrupt may come in between
smp_on:    .res 1
smp_ptr:   .res 2               ; two values a byte, high one first: 1-15, 0 ends
smp_bank:  .res 1
smp_hold:  .res 1               ; the low one, bit 7: used
smp_left:  .res 1               ; timer interrupts to the song's next one
smp_tick:  .res 1               ; 1: the song's tick runs inside a sample's interrupt

.bss
copy:      .res 15              ; tin first,$0806,n / tin second,$0806,m / rts

.segment "CODE"

mus_init:
        ldx #14
@c:     lda copy_rom,x
        sta copy,x
        dex
        bpl @c
        jmp mus_stop

copy_rom:
        tin $C000, PSG_WAVE, 32
        tin $C000, PSG_WAVE, 32
        rts

mus_stop:
        stz TMR_ON
        stz mus_on
        stz smp_on
        stz smp_tick
        ldx #5
@c:     stx PSG_SEL
        lda #$40                ; also brings the wave position back to 0
        sta PSG_CTRL
        stz PSG_CTRL
        stz PSG_NOISE
        lda #$FF
        sta PSG_PAN
        dex
        bpl @c
        lda #$FF
        sta PSG_MAIN
        sta PSG_LFOF
        stz PSG_LFOC
        ldx #CHANS * 2 - 1
@v:     stz mus_vol,x
        dex
        bpl @v
        rts

mus_play:
        pha
        jsr mus_stop
        pla
        tay
        stz mus_ended
        stz mus_ahead
        lda #AHEAD
        sta mus_ahead+1
        stz mus_ahead+2
        lda song_bank,y
        sta bank
        lda song_step,y
        sta step
        lda song_whole,y
        sta whole
        lda song_split,y
        sta split
        lda #1
        sta left
        stz acc
        tya                     ; the pointer tables have four entries a song
        asl
        asl
        tay
        clx
@c:     lda song_ptr_lo,y
        sta ptr,x
        lda song_ptr_hi,y
        sta ptr+1,x
        lda song_rot_lo,y
        sta rot,x
        lda song_rot_hi,y
        sta rot+1,x
        lda #1
        sta wait,x
        stz calls,x
        iny
        inx
        inx
        cpx #CHANS * 2
        bne @c
        lda whole
        dea
        sta TMR_LEN
        lda #1
        sta mus_on
        sta TMR_ON
        rts

; In a level the song keeps to it: every picture takes its time off `mus_ahead` (engine.s `work`), every interrupt adds
; its own. Carry: the song is ahead (a late frame, a mirror portal), so this interrupt doesn't count.
AHEAD = 240                     ; it swings from there down to 0, + 15 for interrupts that come late
in_step:
        lda plain
        ora _practice           ; (its song goes on over deaths)
        bne @go
        lda mus_ahead
        clc
        adc step
        tax
        lda mus_ahead+1
        adc whole
        tay
        lda mus_ahead+2
        adc #0
        beq @ok
        bpl @wait
@ok:    sta mus_ahead+2
        sty mus_ahead+1
        stx mus_ahead
@go:    clc
        rts
@wait:  sec
        rts

smp_start:                      ; (interrupts off)
        lda #$80
        sta smp_hold
        lda #SMP_CHAN
        sta PSG_SEL
        stz PSG_CTRL
        lda #$FF
        sta PSG_PAN
        lda #$DF                ; on, direct output, full volume
        sta PSG_CTRL
        lda mus_sel
        sta PSG_SEL
        lda smp_on
        bne @x                  ; (another one takes its place)
        lda TMR_LEN             ; what is left of the song's wait
        and #$7F
        ina
        sta smp_left
        lda #1
        sta smp_on
        stz TMR_ON
        stz TMR_LEN
        sta TMR_ON
@x:     rts

smp_irq:
        sta IRQ_ACK
        lda #SMP_CHAN
        sta PSG_SEL
        lda smp_hold
        bpl @low
        phx
        tma #1<<2
        pha
        lda smp_bank
        tam #1<<2
        lda (smp_ptr)
        tax
        pla
        tam #1<<2
        inc smp_ptr
        bne :+
        inc smp_ptr+1
        lda smp_ptr+1
        cmp #$60
        bne :+
        lda #$40
        sta smp_ptr+1
        inc smp_bank
:       txa
        and #$0F
        sta smp_hold
        txa
        plx
        lsr
        lsr
        lsr
        lsr
        bra @out
@low:   smb7 smp_hold           ; (used)
@out:   asl
        beq smp_end
        sta PSG_WAVE
        lda mus_sel
        sta PSG_SEL
        lda mus_on
        beq @x
        dec smp_left
        beq @due
@x:     pla
        rti
@due:   phx
        phy
        lda acc
        clc
        adc step
        sta acc
        lda whole
        adc #0
        sta smp_left
        jsr in_step
        bcc :+
        jmp irq_out
:       dec left
        beq :+
        jmp irq_out
:       inc smp_tick
        cli
        jmp irq_tick

smp_end:
        stz PSG_CTRL
        stz smp_on
        lda mus_sel
        sta PSG_SEL
        stz TMR_ON
        lda mus_on
        beq @x
        phx
        phy
        lda smp_left            ; the song's timer again
        dea
        sta TMR_LEN
        lda #1
        sta TMR_ON
        jmp irq_next
@x:     pla
        rti

mus_irq:
        pha
        lda smp_on
        beq :+
        jmp smp_irq
:
        phx
        phy
        sta IRQ_ACK
        jsr in_step
        bcc :+
        jmp irq_timer
:       dec left
        beq irq_tick
        jmp irq_timer

irq_tick:  lda split
        sta left
        tma #1<<2
        pha
        tma #1<<3
        pha
        tma #1<<4
        pha
        tma #1<<5
        pha
        tma #1<<6
        pha
        lda bank
        tam #1<<2
        ina
        tam #1<<3
        ina
        tam #1<<4
        ina
        tam #1<<5

        clx
chan_loop:  dec wait,x
        beq chan_run
chan_next:
        inx
        inx
        cpx #CHANS * 2
        bne chan_loop

        pla
        tam #1<<6
        pla
        tam #1<<5
        pla
        tam #1<<4
        pla
        tam #1<<3
        pla
        tam #1<<2

irq_timer: lda smp_tick
        beq irq_next
        sei
        stz smp_tick
        bra irq_out
irq_next: lda acc                 ; the length after the one now running
        clc
        adc step
        sta acc
        lda whole
        adc #$FF                ; minus 1, plus the carry
        sta TMR_LEN
irq_out: ply
        plx
        pla
        rti

chan_run:   lda psg,x
        sta mus_sel
        sta PSG_SEL

op:     lda (ptr,x)
        inc ptr,x
        bne :+
        inc ptr+1,x
:       cmp #$20
        bcs @high
        cmp #$10
        bcs @misc
        tay                     ; period
        lda (ptr,x)
        inc ptr,x
        bne :+
        inc ptr+1,x
:       sta PSG_FINE
        sty PSG_ROUGH
        bra op

@high:  cmp #$40
        bcc @short
        cmp #$60
        bcc @volume
        cmp #$80
        bcc @wave
        sbc #$80 - 33           ; carry is set
        bra @waited
@short: sbc #$1F - 1            ; carry is clear
@waited:
        sta wait,x
        lda calls,x
        beq @done
        dec calls,x
        bne @done
        lda back,x
        sta ptr,x
        lda back+1,x
        sta ptr+1,x
@done:  jmp chan_next

@volume:
        eor #$C0
@ctrl:  sta mus_vol,x
        sta PSG_CTRL
        bra op

@misc:  and #$0F
        asl
        sax
        sta tmp                 ; the channel, while X picks the routine
        jmp (misc,x)

@wave:  and #$1F
        clc
        adc #<__WAVE_BANK__
        tam #1<<6
        stz tmp
        lda (ptr,x)             ; 32 bytes a wave
        inc ptr,x
        bne :+
        inc ptr+1,x
:       lsr
        ror tmp
        lsr
        ror tmp
        lsr
        ror tmp
        ora #$C0
        sta copy+2
        sta copy+9
        lda tmp
        sta copy+8
        ldy #$5F
        sty PSG_CTRL
        ldy #$1F
        sty PSG_CTRL
        lda (rot,x)
        inc rot,x
        bne :+
        inc rot+1,x
:       ldy #$60                ; phase 0: one piece, so an rts in place of the second tin
        cmp #0
        beq :+
        ldy #$D3
:       sty copy+7
        sta copy+12
        ora tmp
        sta copy+1
        lda #32
        sec
        sbc copy+12
        sta copy+5
        jsr copy
        lda mus_vol,x
        sta PSG_CTRL
        jmp op

; 10-17
misc:   .word do_noise, do_pan, do_off, do_end, do_loop, do_call, do_ctrl, do_clock
psg:    .byte 0,0, 1,0, 2,0, 4,0

do_noise:
        ldx tmp
        next
        sta PSG_NOISE
        jmp op

do_pan: ldx tmp
        next
        sta PSG_PAN
        jmp op

do_off: ldx tmp
        stz mus_vol,x
        stz PSG_CTRL
        jmp op

do_ctrl:
        ldx tmp
        next
        sta mus_vol,x
        sta PSG_CTRL
        jmp op

do_clock:
        ldx tmp
        stz acc
        jmp op

do_end: ldx tmp                 ; silent, and asks again in 255 ticks; the stream stays here
        lda ptr,x
        bne :+
        dec ptr+1,x
:       dec ptr,x
        stz mus_vol,x
        stz PSG_CTRL
        stz PSG_NOISE
        lda #1
        sta mus_ended
        lda #255
        sta wait,x
        jmp chan_next

do_loop:
        ldx tmp
        next
        pha
        next
        pha
        next
        pha
        next
        sta rot+1,x
        pla
        sta rot,x
        pla
        sta ptr+1,x
        pla
        sta ptr,x
        jmp op

do_call:
        ldx tmp
        next
        sta calls,x
        next
        pha
        next
        pha
        lda ptr,x
        sta back,x
        lda ptr+1,x
        sta back+1,x
        pla
        sta ptr+1,x
        pla
        sta ptr,x
        jmp op
