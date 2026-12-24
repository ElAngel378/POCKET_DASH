"""What gcc and the game call by name, by hand. Arguments: WA DE BC, then the stack (taken off here); WA (DE) back. To keep: IX IY IZ, the
second bank's upper halves (es, ds). SPR_MAX: 64"""
ASM = {"memcpy": """           ; to, from, how many
or bc,bc
br z done
push xix
push xiy
ld ix,wa
ld iy,de
ldir (xix+),(xiy+)
pop xiy
pop xix
done:
ret
""", "memset": """           ; where, the byte, how many
or bc,bc
br z done
push xix
ld ix,wa
again:
ld (xix+),e
sub bc,1
br nz again
pop xix
done:
ret
""", "dma_start": """        ; where, its 64 KB, how many pairs
ld (0x7c),0
ld qwa,de
ldc dmas0,xwa
ld xwa,0xa2
ldc dmad0,xwa
ld wa,bc
ldc dmac0,wa
ld a,0x09                   ; a pair, from ever higher places to always the same
ldc dmam0,a
ld (0x7c),0x11              ; timer 1
ld xwa,0
ret
""", "flash_write": """     ; its place in the chip (the lower half: 1Fxxxx), 256 bytes from; 0: done
di
ld (0x6f),0x4e
push wa
push de
ldf 3                       ; the BIOS takes them in the fourth bank
ld xhl,0
pop hl
ld xde,0x1f0000
pop de
ld bc,1
ld wa,0x0600                ; FLASHWRITE, chip 0
push xix
push xiy
push xiz
swi 1
pop xiz
pop xiy
pop xix
push wa
ldf 0
pop wa
ld w,0
ld (0x6f),0x4e
ei 0
ret
""", "flash_erase": """             ; the block
di
ld (0x6f),0x4e
push wa
ldf 3
pop bc
ld b,c
ld wa,0x0800                ; FLASHERS
push xix
push xiy
push xiz
swi 1
pop xiz
pop xiy
pop xix
push wa
ldf 0
pop wa
ld w,0
ld (0x6f),0x4e
ei 0
ret
""", "_fmemset": """
pop xhl1
pop de                      ; how many
push xhl1
or de,de
br z done
push xix
ld ix,wa
again:
ld (xix+),c
sub de,1
br nz again
pop xix
done:
ret
""", "put": """             ; x, y (GBC's screen), map word
add wa,7
cp wa,167
br nc out
sub wa,7
add de,15
cp de,159
br nc out
sub de,7
ld w,e
ld h,0
ld l,(<spr_n+0>)
cp l,64
br nc lost
inc 1,(<spr_n+0>)
push xix
ld ix,hl
add ix,ix
add ix,ix
ld (xix+<spr+2>),wa
ld a,b
and a,0xc1
or a,0x10
bit 5,b
br z behind
or a,0x18
behind:
ld w,a
ld a,c
ld (xix+<spr+0>),wa
srl 1,b
and b,15
ld (xhl+<spr_pal+0>),b
pop xix
out:
ret
lost:
incw 1,(<spr_lost+0>)
ret
""", "draw_objects": """    ; the objects from WA on, by x: x, y, states, kind
push xix
push xiy
push xiz
ld iy,wa
ld wa,(<rom0+0>)
ld qiy,wa
ld hl,(<view+0>)
ld de,hl
sub de,48
br nc from
ld de,0
from:
add hl,184
ld rhl1,hl                  ; the first x too far right
again:
ld wa,(xiy)
cp wa,de
br nc first
add iy,8
br t again
first:
push iy
ld wa,(<obj_x+0>)
ld rde1,wa
ld wa,(<obj_y+0>)
ld rbc1,wa
next:
ld wa,(xiy+)
cp wa,rhl1
br nc done
ld bc,(xiy+)
sub bc,rbc1
ld de,bc
add de,48
cp de,225
br c shown
add iy,4
br t next
shown:
sub wa,rde1
ld de,(xiy+)                ; its states
ld hl,(xiy+)                ; its kind
push iy
ld iy,de
ld d,0
ld e,(xhl+<st_ofs+0>)
add iy,de
ld iy,(xiy)
ld h,0                      ; where to: sprites at IX, palettes at HL
ld l,(<spr_n+0>)
ld ix,hl
add ix,ix
add ix,ix
add ix,<spr+0>
add hl,<spr_pal+0>
ld iz,0                     ; none of it on the screen, all of it, or some (IZ: 1)?
ld e,(xiy+1)
exts de
add de,wa
cp de,159
br gt over
cp de,0xfff9
br ge in1
ld iz,1
in1:
ld e,(xiy+2)
exts de
add de,wa
cp de,0xfff9
br lt over
cp de,159
br le in2
ld iz,1
in2:
ld e,(xiy+3)
exts de
add de,bc
cp de,151
br gt over
cp de,0xfff9
br ge in3
ld iz,1
in3:
ld e,(xiy+4)
exts de
add de,bc
cp de,0xfff9
br lt over
cp de,151
br le in4
ld iz,1
in4:
or iz,iz
br nz clip
ld d,(<spr_n+0>)            ; room for all of it?
add d,(xiy)
cp d,64
br ugt clip
ld e,(xiy)
or e,e
br z over
add (<spr_n+0>),e
add iy,6
ld b,a
all:
ld wa,(xiy+)
ld (xix+),wa
ld wa,(xiy+)
add a,b
add w,c
ld (xix+),wa
ld wa,(xiy+)
ld (xhl+),a
sub e,1
br nz all
over:
pop iy
br t next
clip:                       ; (some of it is near: 8 bits do, objects are at most 72 wide and high)
ld b,a
add b,7
add c,7
ld e,(xiy)
or e,e
br z over
ld d,(<spr_n+0>)
add iy,6
each:
ld iz,(xiy+)
ld wa,(xiy+)
add a,b
cp a,167
br nc out
add w,c
cp w,159
br nc out
cp d,64
br nc full
sub wa,0x0707
ld (xix+),iz
ld (xix+),wa
ld a,(xiy)
ld (xhl+),a
inc 1,d
out:
add iy,2
sub e,1
br nz each
ld (<spr_n+0>),d
br t over
full:
ld (<spr_n+0>),d
incw 1,(<spr_lost+0>)
pop iy
done:
pop wa
pop xiz
pop xiy
pop xix
ret
""", "column_put": """      ; the level's column WA on the map, 16 rows from `band` on
push xix
push xiy
push xiz
ld de,wa
ld l,a
cp (<view_rev+0>),0
br z k
neg l
k:
and l,15
sla 2,l
ld h,0
add de,de
add de,de
add de,(<L+30>)             ; vcol: where its cells' numbers are
ld iy,de
ld wa,(<rom0+0>)
ld qiy,wa
ld de,(xiy)
ld wa,(xiy+2)
ld c,(<band+0>)
sub c,(<L+3>)
ld b,0
add bc,bc
add de,bc
ld iy,de
ld qiy,wa
ld a,(<L+2>)
ld w,0
ld qiz,wa
ld w,(<band+0>)
and w,15
ld a,0
srl 1,wa
add wa,hl
add wa,0x9000
ld ix,wa
ld de,(<L+18>)
ld c,16
cp (<view_rev+0>),0
br nz turned
row:
ld iz,(xiy+)
add iz,de
ld xwa,(xiz+)
ld (xix),xwa
ld xwa,(xiz)
ld (xix+64),xwa
add ix,128
cp ix,0x9800
br c on
sub ix,0x800
on:
sub c,1
br nz row
br t end
turned:
ld iz,(xiy+)
add iz,de
ld wa,(xiz+)
xor w,0x80
ld (xix+2),wa
ld wa,(xiz+)
xor w,0x80
ld (xix),wa
ld wa,(xiz+)
xor w,0x80
ld (xix+66),wa
ld wa,(xiz+)
xor w,0x80
ld (xix+64),wa
add ix,128
cp ix,0x9800
br c on2
sub ix,0x800
on2:
sub c,1
br nz turned
end:
pop xiz
pop xiy
pop xix
ret
""", "sprites_turn": """    ; the sprites from A on, for the mirrored view
ld e,(<spr_n+0>)
sub e,a
br ule none
ld h,0
ld l,a
add hl,hl
add hl,hl
add hl,<spr+0>
ld bc,4
each:
xor (xhl+1),0x80
ld a,152
sub a,(xhl+2)
ld (xhl+2),a
add hl,bc
sub e,1
br nz each
none:
ret
""", "blend": """           ; to, from, number: mix_t quarters of each, mix_rb and mix_g added
push xix
push xiy
ld ix,wa
ld iy,de
ld de,(<mix_t+0>)
each:
ld wa,(xiy+)
ld hl,wa
and wa,0x0f0f
mul xwa,de
add wa,(<mix_rb+0>)
srl 2,wa
and wa,0x0f0f
and hl,0x00f0
mul xhl,de
add hl,(<mix_g+0>)
srl 2,hl
and hl,0x00f0
or wa,hl
ld (xix+),wa
sub bc,1
br nz each
pop xiy
pop xix
ret
""", "_fmemcpy": """
pop xhl1
pop hl                      ; from
pop de
pop bc                      ; how many
push xhl1
push xix
push xiy
ld ix,wa
ld iy,hl
ld qiy,de
or bc,bc
br z done
ldir (xix+),(xiy+)
done:
pop xiy
pop xix
ret
"""}
