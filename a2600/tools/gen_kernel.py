"""Writes the drawing code (kernel.inc): every line counted in CPU cycles, 76 a line, and checked.

A band is a row of blocks: 24 lines, as 12 double lines (Y = 11 at the top .. 0). X = the row on screen, up to 8 at
the top .. 0. The picture is 95 double lines; the camera moves up and down by double lines, so the top band and the
bottom band may be cut (game.s `view` works out where).
  line A   one of 10 versions: strobes RESP1 / RESM1 at another moment each (coarse x of the row's object)
  line B   the cube's first double line, the object's shape, HMOVE late in the line (fine x, no black comb)
  L1, L2   double lines 10 .. 1: block colours, object, cube
  Z1, Z2   double line 0, and all the next band needs
Three kinds of band are different:
  top      line A / B show its first double line `ys` and go on with the next (at least 3)
  bottom   ends after double line `stop` + 1; with pits (`botm` plus): rows 9 and 10 are its middle (teeth) and lowest part
  `wrow`   below a ceiling with spikes: its upper 4 double lines have teeth, the rest is row 9
The playfield is different left and right, so its 6 registers are written in every line, each in its window.
"""
import re
WINDOW = {"P0L": (0, 22), "P1L": (0, 27), "P2L": (0, 38), "P0R": (28.4, 48), "P1R": (38.8, 54), "P2R": (49.4, 64.5)}
PF = ("P0L", "P1L", "P2L", "P0R", "P1R", "P2R")
SLOTS = (23, 28, 33, 37, 42, 47, 52, 57, 62, 67)                           # the cycle RESP1 is done; x = 3 * cycle - 63


class Line:
    nine = False                                         # the playfield of row 9

    def __init__(self, name, start=0, src="pf"):
        self.out, self.c, self.name, self.src, self.done = [], start, name, src, set()

    def op(self, text, cycles):
        self.out.append(f"        {text:<28}; {self.c + cycles}")
        self.c += cycles
        return self

    def pad(self, to):
        n = to - self.c
        assert n >= 0 and n != 1, f"{self.name}: cannot wait from {self.c} to {to}"
        while n >= 7 and n != 8 and self.name in ("B", "L1", "L2"):         # shorter; changes the flags
            self.op("pha", 3).op("pla", 4)
            n -= 7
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
            self.op(f"lda {self.src}{r}" + ("+9" if self.nine else ",x"), 4).op(f"sta PF{r[1]}", 3)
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
                if not todo and s - 3 - n.c >= 9:
                    n.op("lda cublo,x", 4).op("sta kp", 3)
                n.pad(s - 3).op("sta RESP1", 3).op("sta RESM1", 3)
                strobed = True
                continue
        n.pf(todo.pop(0))
    if "sta kp" not in "".join(n.out):                   # the cube's colours in this band
        n.op("lda cublo,x", 4).op("sta kp", 3)
    n.pad(74)
    return n.op("jmp (bv)", 5).end(79)                   # line B: of the top band, or lineB


def l1(start, before=(), first=False, tint=True, wide=False):
    n = Line("L1", start)
    n.out += before
    n.op(*("lda blk+10", 3) if first else ("lda blk,y", 4)).op("sta COLUPF", 3).pf(*PF)
    n.op("lda (gp),y", 5).op("sta GRP1", 3)
    for _ in range(3):
        n.op("lsr", 2)
    n.op("sta a:ENAM1" if wide else "sta ENAM1", 3 + wide)
    return n.op("lda (kp),y", 5) if tint else n          # the player's colour, for the L2 that comes next


def l2(start, tint=True):
    n = Line("L2", start)
    if tint:
        n.op("sta COLUP0", 3)
    n.op("lda (cp),y", 5).op("sta GRP0", 3).pf(*PF)
    return n.op("lda (np),y", 5).op("sta NUSIZ1", 3).op("lda col1,x", 4).op("sta COLUP1", 3)


def bottom():
    """the lowest band, after its line B; two versions"""
    o = Line("bottom", -1).op("dey", 2).op("bit botm", 3).op("bmi plainIn", 2).out
    o += l1(6, first=True, tint=False).pad(73).op("jmp pitStart", 3).end()
    o += ["plainIn:"] + l1(7, first=True, tint=False).pad(76).end()
    for name, wide in (("plain", False), ("pit", True)):
        # its double line 10 has no time for a colour
        o += [f"{name}Start:"] + l2(0, tint=False).op("dey", 2).op("cpy stop", 3).op(f"beq {name}Out", 2).pad(76).end()
        n = Line("low", 0)
        if name == "pit":
            n.op("ldx pitRow,y", 4)
        o += [f"{name}Next:"] + l1(n.c, before=n.out, wide=wide).pad(76).end()
        o += l2(0).op("dey", 2).op("cpy stop", 3).op(f"bne {name}Next", 3).end()
        o += ["plainOut:", "        jmp floorIn", "        .align 256", "pitOut:", "        jmp floorIn"] if name == "plain" else []
    # the ground, as far as it is on screen: a white line, a bright edge, then tiles (X = how far they have moved)
    o += """floorIn: lda #$0E                    ; (cycle 0)
        ldy gcnt
        bmi noGround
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
        sta WSYNC
        sta WSYNC
        sta COLUBK
        sta WSYNC
        sta WSYNC""".split("\n")
    n = Line("ground", 0, "gr").op("lda gdark", 3).op("sta COLUBK", 3).pf(*PF).op("dey", 2)
    o += ["groundLoop:", "        sta WSYNC"] + n.op("bpl groundLoop", 3).out
    o += """        sta WSYNC
noGround:
        lda #2
        sta VBLANK
        lda #0
        sta COLUBK
        sta PF0
        sta PF1
        sta PF2
        sta GRP0
        sta GRP1
        sta ENAM1
        rts""".split("\n")
    return o


def line_b(kind):
    n = Line("B", 3).op("ldy #11" if kind == "lineB" else "ldy ys", 2 if kind == "lineB" else 3)
    n.pf("P0L", "P1L").op("lda (cp),y", 5).op("sta GRP0", 3)
    n.pf("P2L", "P0R", "P1R", "P2R").op("lda grplo,x", 4).op("sta gp", 3).op("sta np", 3)
    if kind == "lineB":
        n.pad(68).op("txa", 2).op("sta HMOVE", 3).op("bne rowIn", 3)     # 75: on into the bottom row
    else:
        n.op("dey", 2).pad(70).op("sta HMOVE", 3).op("jmp rowLoop" if kind == "topB" else "jmp teethLoop", 3)
    return [f"{kind}:"] + n.end()


def z1(start):
    n = Line("Z1", start)
    if start != -1:
        n = Line("Z1", -1).op("ldx wrow", 3)
        n.nine = True
    n.pf("P0L", "P1L", "P2L").op("lda veclo-1,x", 4).op("sta vp", 3).pf("P0R", "P1R")
    n.op("lda vechi-1,x", 4).op("sta vp+1", 3).pf("P2R").op("lda hmv-1,x", 4).op("sta HMP1", 3).op("sta HMM1", 3)
    n.op("lda (cp),y", 5)
    return n.pad(76).end() if start == -1 else n.pad(76).end()


def z2(nine=False):
    n = Line("Z2")
    n.nine = nine
    n.op("sta GRP0", 3).pf("P0L", "P1L", "P2L", "P0R").op("lda cublo-1,x", 4).op("sta cp", 3)
    n.pf("P1R", "P2R").op("sty GRP1", 3).op("sty ENAM1", 3).op("ldy #TOPCOL", 2).op("dex", 2)
    return n.op("lda #<lineB", 2).op("sta bv", 3).op("lda bk,x", 4).pad(71).op("jmp (vp)", 5).end()


def branches(o):
    """a taken branch into another page takes a cycle more: never"""
    out = []
    for s in o:
        out.append(s)
        b = re.match(r"\s+(bne|bpl|bmi|bcc|bcs|beq)\s+(\w+)", s)
        if b and b[2] != "noGround":                      # (a cycle does not matter there)
            out.append(f'        .assert >* = >{b[2]}, error, "branch to {b[2]} crosses a page"')
    return "\n".join(out) + "\n"


def generate():
    """the first line; line A by its strobe; the rest, each piece at the start of a page"""
    n = Line("top", 3).op("lda #0", 2).op("sta VBLANK", 3).op("ldx topn", 3)
    n.op("lda hmv,x", 4).op("sta HMP1", 3).op("sta HMM1", 3)
    for a, b in (("veclo", "vp"), ("vechi", "vp+1"), ("cublo", "cp")):
        n.op(f"lda {a},x", 4).op(f"sta {b}", 3)
    top = n.op("ldy topcol", 3).op("lda bk,x", 4).pad(71).op("jmp (vp)", 5).out
    slots = {s: "\n".join([f"slot{s}:"] + line_a(s)) + "\n" for s in SLOTS}
    # double line 10 of a row, its first line: just before line B, a branch must reach it
    o = line_b("topB") + line_b("topTeeth")
    o += ["rowIn:"] + Line("in").op("dey", 2).out + l1(2).pad(73).op("jmp rowRest", 3).end()
    o += line_b("lineB")
    o += ["        .assert >topB = >lineB && >topTeeth = >lineB, error, \"line B: pages\""]
    o += bottom()
    o += ["rowRest:"]
    o += l2(0).op("dey", 2).pad(76).end()                # 10
    o += l1(0).pad(76).end() + l2(0).op("dey", 2).pad(73).op("jmp row8", 3).end()
    o += ["        .align 256", "teethTo:", "        jmp teethLoop               ; 76"]
    o += ["row8:"] + l1(0, tint=False).pad(76).end()
    o += l2(0, tint=False).op("dey", 2).op("cpx wrow", 3).op("beq teethTo", 2).pad(76).end()
    o += ["rowLoop:"] + l1(0).pad(76).end()
    n = l2(0).pad(71).op("dey", 2)
    o += n.op("bne rowLoop", 3).end()                    # 75 when it goes on
    o += z1(-1)
    o += z2()
    n = Line("teeth").op("ldx #9", 2)
    o += ["        .align 256", "teethLoop:"] + l1(2, before=n.out).pad(76).end()
    n = l2(0).pad(71).op("dey", 2)
    o += n.op("bne teethLoop", 3).end() + z1(0) + z2(True)
    pieces, now = [], []
    for v in o + ["        .align 256"]:
        if v.strip() == ".align 256":
            pieces.append(branches(now))
            now = []
        else:
            now.append(v)
    return branches(top), slots, pieces


if __name__ == "__main__":
    top, slots, pieces = generate()
    print(top, *slots.values(), *pieces, sep="\n")
