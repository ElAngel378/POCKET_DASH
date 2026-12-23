// The mixer's inner loops (ws/mixer/main.c). 12000 samples a second: 201 a frame, one a screen line.
	.arch	i186,jumps
	.code16
	.intel_syntax noprefix

#define MAXN 202

	.section .fartext.mix, "ax"

// void mix(Voice *v: ax, int16_t *dst: dx, uint16_t n: cx): adds n samples of a voice to dst. 9 clocks a sample.
// Voice: pos, frac, step's fraction, its whole (0, 1), volume (byte), -, bank (byte)
	.global mix
mix:
	push	si
	push	di
	push	bp
	push	ds
	push	ax
	mov	bx, ax
	mov	bp, dx
	mov	ax, MAXN
	sub	ax, cx
	shl	ax, 1
	sub	bp, ax
	sub	bp, 256
	mov	di, ax
	shl	di, 1
	add	ax, di			// (12 bytes a sample: 2 n * 6)
	shl	ax, 1
	add	ax, offset 1f
	mov	di, ax
	mov	al, [bx + 10]
	out	0xC3, al
	mov	si, [bx]
	mov	dx, [bx + 2]
	mov	cx, [bx + 6]
	push	di
	mov	di, [bx + 4]
	mov	bl, [bx + 8]
	pop	ax
	push	0x3000
	pop	ds
	jmp	ax
1:
	.set	i, 0
	.rept	MAXN
	.byte	0x8A, 0x04		// mov al, [si]
	.byte	0xF6, 0xEB		// imul bl
	.byte	0x01, 0x86		// add [bp + 256 + 2 i], ax
	.word	256 + 2 * i
	.byte	0x01, 0xFA		// add dx, di
	.byte	0x11, 0xCE		// adc si, cx
	.set	i, i + 1
	.endr
	pop	bx
	pop	ds
	mov	[bx], si
	mov	[bx + 2], dx
	pop	bp
	pop	di
	pop	si
	retf

// void clear(uint16_t *dst: ax, uint16_t value: dx, uint16_t n: cx)
	.global clear
clear:
	push	di
	push	es
	push	ds
	pop	es
	mov	di, ax
	mov	ax, dx
	cld
	rep stosw
	pop	es
	pop	di
	retf

// void out8(const int16_t *src: ax, uint8_t *dst: dx, uint16_t pairs: cx): 8 bits for channel 2
	.global out8
out8:
	push	si
	push	di
	mov	si, ax
	mov	di, dx
1:	mov	al, [si + 1]
	mov	ah, [si + 3]
	mov	[di], ax
	add	si, 4
	add	di, 2
	dec	cx
	jnz	1b
	pop	di
	pop	si
	retf

// void out4(const int16_t *src: ax, uint8_t *dst: dx, uint16_t pairs: cx): 4 bits, a waveform
	.global out4
out4:
	push	si
	push	di
	mov	si, ax
	mov	di, dx
1:	mov	al, [si + 1]
	mov	ah, [si + 3]
	shr	al, 4
	and	ah, 0xF0
	or	al, ah
	mov	[di], al
	add	si, 4
	inc	di
	dec	cx
	jnz	1b
	pop	di
	pop	si
	retf

// void out44(const int16_t *src: ax, uint8_t *dst: dx, uint16_t pairs: cx): 8 bits in two waveforms: the upper 4 into channel 1's (volume 15),
// the lower 4 into channel 3's (volume 1)
	.global out44
out44:
	push	si
	push	di
	mov	si, ax
	mov	di, dx
1:	mov	al, [si + 1]
	mov	ah, [si + 3]
	mov	bx, ax
	shr	al, 4
	and	ah, 0xF0
	or	al, ah
	mov	[di], al
	and	bl, 0x0F
	shl	bh, 4
	or	bl, bh
	mov	[di + 32], bl
	add	si, 4
	inc	di
	dec	cx
	jnz	1b
	pop	di
	pop	si
	retf
