"""STRIPES for the CGB parallax: every other pixel column of the panel bodies (colour 2) becomes
colour 3, in pattern space (phase p is phase 0 moved p pixels, so the stripes move with it).
famidash_bg.c / rainbow.c set palette 3 colour 3 to the body colour (STRIPES off: no change) or
the sky (on, like Famidash). The DMG menu sky turns colour 3 back into 2 when it loads the tiles.
Rewrites src/graphics/bg_parallax_data_*.c in place; running it again changes nothing."""
import os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def stripe(b, p):
    out = list(b)
    for t in range(48):
        for y in range(8):
            lo, hi = out[t * 16 + 2 * y], out[t * 16 + 2 * y + 1]
            for x in range(8):
                bit = 7 - x
                if ((hi >> bit) & 1) and not ((lo >> bit) & 1) and ((t % 8) * 8 + x + p) & 1:
                    lo |= 1 << bit
            out[t * 16 + 2 * y] = lo
    return out

for f in range(4):
    path = os.path.join(ROOT, 'src', 'graphics', 'bg_parallax_data_%d.c' % f)
    s = open(path, newline='').read()
    parts = s.split('// Phase ')
    for i in range(1, len(parts)):
        p = int(re.match(r'\d+', parts[i]).group())
        ms = list(re.finditer(r'0x([0-9A-F]{2})', parts[i]))[:768]
        nb = stripe([int(m.group(1), 16) for m in ms], p)
        q = parts[i]
        for m, v in reversed(list(zip(ms, nb))):
            q = q[:m.start()] + '0x%02X' % v + q[m.end():]
        parts[i] = q
    open(path, 'w', newline='').write('// Phase '.join(parts))
