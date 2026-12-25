"""Writes the drawing code (kernel.inc): every line counted in CPU cycles, 76 a line, and checked.

A band is a row of blocks: 24 lines, as 12 double lines (Y = 11 at the top .. 0). X = the row, 6 at the top .. 0.
  line A   one of 11 versions: strobes RESP1 / RESM1 at another moment each (coarse x of the row's object)
  line B   the cube's first double line, the object's shape, HMOVE late in the line (fine x, no black comb)
  L1, L2   double lines 10 .. 1: block colours, object, cube
  Z1, Z2   double line 0, and all the next band needs
The bottom row is written out (its lower part has other playfield rows: the pit's teeth, X = 7 and 8).
The playfield is different left and right, so its 6 registers are written in every line, each in its window.
"""
import re
WINDOW = {"P0L": (0, 22), "P1L": (0, 28), "P2L": (0, 38), "P0R": (28.4, 49), "P1R": (38.8, 54), "P2R": (49.4, 64.5)}
PF = ("P0L", "P1L", "P2L", "P0R", "P1R", "P2R")
SLOTS = (23, 28, 33, 37, 42, 47, 52, 57, 62, 67)                           # the cycle RESP1 is done; x = 3 * cycle - 63


class Line:
    def __init__(self, name, start=0, src="pf"):
        self.out, self.c, self.name, self.src, self.done = [], start, name, src, set()

    def op(self, text, cycles):
        self.out.append(f"        {text:<28}; {self.c + cycles}")
        self.c += cycles
        return self

    def pad(self, to):
        n = to - self.c
        assert n >= 0 and n != 1, f"{self.name}: cannot wait from {self.c} to {to}"
        if n % 2:
            self.op("bit tmp", 3)
            n -= 3
        for _ in range(n // 2):
            self.op("nop", 2)
        return self

    def pf(self, *regs):
        for r in regs:
            lo, _ = WINDOW[r]
            need = int(-(-lo // 1)) - 7
            if self.c < need:
                self.pad(need if need - self.c != 1 else need + 1)
            self.op(f"lda {self.src}{r},x", 4).op(f"sta PF{r[1]}", 3)
            assert lo <= self.c <= WINDOW[r][1], f"{self.name}: {r} at {self.c}"
            self.done.add(r)
        return self

    def end(self, at=76):
        assert self.c == at, f"{self.name}: ends at {self.c}, not {at}"
        assert len(self.done) == 6, self.name
        return self.out


def line_a(s):
    n = Line(f"A{s}").op("sta COLUBK", 3).op("sty COLUPF", 3)
    todo = list(PF)
    strobed = False
    while todo or not strobed:
        if not strobed:
            nxt = None
            if todo:                                     # does the next write fit before the strobe?
                lo = WINDOW[todo[0]][0]
                at = max(n.c, int(-(-lo // 1)) - 7)
                at += at - n.c == 1
                gap = s - 3 - (at + 7)
                nxt = gap >= 0 and gap != 1
            if not nxt:
                n.pad(s - 3).op("sta RESP1", 3).op("sta RESM1", 3)
                strobed = True
                continue
        n.pf(todo.pop(0))
    n.pad(76)
    return n.op("jmp lineB", 3).end(79)


def l1(start, last=False):
    n = Line("L1", start).op("lda blk,y", 4).op("sta COLUPF", 3).pf(*PF)
    n.op("lda (gp),y", 5).op("sta GRP1", 3)
    for _ in range(3):
        n.op("lsr", 2)
    return n.op("sta ENAM1", 3)


def l2(start):
    n = Line("L2", start).op("lda (cp),y", 5).op("sta GRP0", 3).pf(*PF)
    return n.op("lda (np),y", 5).op("sta NUSIZ1", 3).op("lda col1,x", 4).op("sta COLUP1", 3)


def bottom():
    # the bottom row
    o = []
    for y in range(10, -1, -1):
        n = Line(f"bottom {y}", -1 if y == 10 else 0)
        if y == 10:
            n.op("ldy #10", 2)
        n.op("lda blk,y", 4).op("sta COLUPF", 3).pf(*PF).op("lda (gp),y", 5).op("sta GRP1", 3)
        for _ in range(3):
            n.op("lsr", 2)
        o += n.op("sta ENAM1", 3).pad(76).end()
        n = l2(0).op("dey", 2)
        if y in (6, 3):
            n.op(f"ldx #{7 if y == 6 else 8}", 2)
        o += n.pad(76).end()
    # the ground: a white line, a bright edge, then tiles (X = how far they have moved)
    o += """        lda #$0E
        sta COLUBK
        lda #0
        sta PF0
        sta PF1
        sta PF2
        sta GRP0
        sta GRP1
        sta ENAM1
        lda gphase
        and #15
        tax
        lda gbright
        sta COLUPF
        ldy #16
        sta WSYNC
        sta WSYNC
        sta COLUBK
        sta WSYNC
        sta WSYNC""".split("\n")
    n = Line("ground", 0, "gr").op("lda gdark", 3).op("sta COLUBK", 3).pf(*PF).op("dey", 2)
    o += ["groundLoop:", "        sta WSYNC"] + n.op("bpl groundLoop", 3).out
    o += """        sta WSYNC
        lda #2
        sta VBLANK
        lda #0
        sta PF0
        sta PF1
        sta PF2
        rts""".split("\n")
    return o


def generate():
    o = []
    n = Line("top").op("lda #0", 2).op("sta VBLANK", 3)
    for a, b in (("hmv+6", "HMP1"), ("hmv+6", "HMM1"), ("veclo+6", "vp"), ("vechi+6", "vp+1"), ("cublo+6", "cp")):
        n.op(f"lda {a}", 4).op(f"sta {b}", 3)
    o += n.op("ldx #6", 2).op("ldy #TOPCOL", 2).op("lda bk+6", 4).pad(71).op("jmp (vp)", 5).out
    for s in SLOTS:
        o += [f"slot{s}:"] + line_a(s)
    # double line 10 of a row, its first line: just before line B, a branch must reach it
    o += ["        .align 256", "rowIn:"]
    n = Line("first").op("ldy #10", 2).op("lda blk,y", 4).op("sta COLUPF", 3).pf(*PF)
    n.op("lda (gp),y", 5).op("sta GRP1", 3)
    for _ in range(3):
        n.op("lsr", 2)
    o += n.op("sta ENAM1", 3).pad(73).op("jmp rowRest", 3).end()
    n = Line("B", 3).op("ldy #11", 2).pf("P0L", "P1L").op("lda (cp),y", 5).op("sta GRP0", 3)
    n.pf("P2L", "P0R", "P1R", "P2R").op("lda grplo,x", 4).op("sta gp", 3).op("sta np", 3)
    n.pad(68).op("cpx #0", 2).op("sta HMOVE", 3)
    o += ["lineB:"] + n.op("bne rowIn", 3).end()         # 75: on into the bottom row
    o += bottom()
    o += ["rowRest:"]
    o += l2(0).op("dey", 2).pad(76).end()
    o += ["rowLoop:"] + l1(0).pad(76).end()
    n = l2(0).op("dey", 2)
    n.pad(73)
    o += n.op("bne rowLoop", 3).end()                    # 75 when it goes on
    n = Line("Z1", -1).pf("P0L", "P1L", "P2L").op("lda veclo-1,x", 4).op("sta vp", 3).pf("P0R", "P1R")
    n.op("lda vechi-1,x", 4).op("sta vp+1", 3).pf("P2R").op("lda hmv-1,x", 4).op("sta HMP1", 3).op("sta HMM1", 3)
    o += n.op("lda (cp),y", 5).pad(76).end()
    n = Line("Z2").op("sta GRP0", 3).pf("P0L", "P1L", "P2L", "P0R").op("lda cublo-1,x", 4).op("sta cp", 3)
    n.pf("P1R", "P2R").op("sty GRP1", 3).op("sty ENAM1", 3).op("ldy #TOPCOL", 2).op("dex", 2).op("lda bk,x", 4)
    o += n.pad(71).op("jmp (vp)", 5).end()
    # a taken branch into another page takes a cycle more: never
    out = []
    for s in o:
        out.append(s)
        b = re.match(r"\s+(bne|bpl|bmi|bcc|bcs|beq)\s+(\w+)", s)
        if b:
            out.append(f'        .assert >* = >{b[2]}, error, "branch to {b[2]} crosses a page"')
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    print(generate())
