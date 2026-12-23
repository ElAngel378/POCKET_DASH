"""What gcc and the game call by name, by hand. Arguments: WA DE BC, then the stack (taken off here); WA (DE) back"""
ASM = {"_fmemset": """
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
"""}
