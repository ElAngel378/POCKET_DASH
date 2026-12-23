// The mixer's inner loops (ws/src/music.c). 12000 samples a second: 201 a frame, one a screen line.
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

// void out8(const int16_t *src: ax, uint8_t *dst: dx, uint16_t pairs: cx): twice the sums, the upper 8 bits. The sums'
// middle is 0x4040: below 0 or above 0x7FFF is too loud, held at the end of the range
	.global out8
out8:
	push	si
	push	di
	mov	si, ax
	mov	di, dx
1:	mov	ax, [si]
	mov	dx, [si + 2]
	add	ax, ax
	jc	5f
2:	add	dx, dx
	jc	6f
3:	mov	dl, ah
	mov	[di], dx
	add	si, 4
	add	di, 2
	dec	cx
	jnz	1b
	pop	di
	pop	si
	retf
5:	add	ax, ax			// (bit 14: set below 0)
	cmc
	sbb	ax, ax
	jmp	2b
6:	add	dx, dx
	cmc
	sbb	dx, dx
	jmp	3b
