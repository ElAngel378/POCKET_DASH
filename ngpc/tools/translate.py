#!/usr/bin/env python3
"""C for the Neo Geo Pocket Color: gcc's 8086 assembly -> TLCS-900/H.

The processors are close relatives: ax bx cx dx si di bp sp -> WA HL BC DE IX IY IZ SP, each byte half has its twin, a far call leaves
4 bytes on the stack in both, flags and conditions are nearly the same. A far pointer's segment is the address's upper 16 bits here (no
object crosses 64 KB). The upper halves of XHL XIX XIY XIZ XSP are always 0, so (XHL) is [bx] in the RAM. es is the upper half of XWA1,
ds that of XBC1 (the second register bank, not used otherwise); XDE1 XHL1 are for short use here."""
import re
import sys
from functools import lru_cache

import kit                              # (finds NgpCraft's assembler)
from asm900 import encoder as enc

for b in range(4):
    for i, r in enumerate(("WA", "BC", "DE", "HL")):
        enc._EXT_WORD["Q%s%d" % (r, b)] = b * 16 + i * 4 + 2
R16 = dict(ax="wa", bx="hl", cx="bc", dx="de", si="ix", di="iy", bp="iz", sp="sp")
R8 = dict(al="a", ah="w", bl="l", bh="h", cl="c", ch="b", dl="e", dh="d")
W3 = ["wa", "bc", "de", "hl", "ix", "iy", "iz", "sp"]
CC = dict(je="z", jne="nz", jc="c", jnc="nc", jb="c", jae="nc", jbe="ule", ja="ugt", jl="lt", jge="ge", jle="le", jg="gt", js="mi", jns="pl", jz="z", jnz="nz")
SEGQ = dict(es="qwa1", ds="qbc1")
SETS = set("cmp add sub and or xor test neg shl shr sar sbb adc inc dec rcl rcr rol ror cmc mul imul div idiv aam raw".split())
KEEP = set("mov push pop lea xchg cwd cbw not leave enter cld lds les xlat lahf nop".split())


class Err(Exception):
    pass


class Unit:
    """one file: its sections' data, its functions as lists of lines"""
    def __init__(self, name, text):
        self.name, self.data, self.bss, self.funcs, self.glob = name, [], [], [], set()
        self.relocs_seg = []
        sec, cur, items, local = ".text", None, None, set()
        seg = None
        for raw in text.splitlines():
            l = raw.split("\t#")[0].rstrip()
            if not l.strip() or l.lstrip().startswith(("#", "/")):
                continue
            m = re.match(r'^([\w.$]+):\s*$', l)
            if m:
                n = m[1]
                if sec.startswith((".text", ".fartext")):
                    if not n.startswith(".L"):
                        cur = [n, []]
                        self.funcs.append(cur)
                    else:
                        cur[1].append(("label", n))
                else:
                    items = [n, sec, bytearray(), []]
                    self.data.append(items)
                continue
            if l.lstrip().startswith("@@"):         # an instruction of this processor (inline assembly)
                cur[1].append(("raw", l.strip()[2:].strip()))
                continue
            op, _, a = l.strip().partition("\t")
            if " " in op and not a:
                op, _, a = op.partition(" ")
            a = a.strip()
            if op[0] == ";":
                continue
            if op[0] != ".":
                cur[1].append((op.rstrip(";"), a))
                continue
            if op == ".section":
                sec = a.split(",")[0]
            elif op in (".data", ".bss", ".text"):
                sec = op
            elif op in (".global", ".globl"):
                self.glob.add(a)
            elif op == ".local":
                local.add(a)
            elif op == ".comm":
                p = a.split(",")
                self.bss.append((p[0], int(p[1]), int(p[2]) if len(p) > 2 else 1))
                if p[0] not in local:
                    self.glob.add(p[0])
            elif op == ".reloc":
                seg = re.search(r'"(.*)!"', a)[1]
            elif op in (".byte", ".hword", ".word", ".value", ".long", ".int"):
                n = {".byte": 1, ".long": 4, ".int": 4}.get(op, 2)
                if sec.startswith((".text", ".fartext")):           # a switch's table
                    cur[1].append(("case", a))
                    continue
                for v in a.split(","):
                    v = v.strip()
                    if seg:
                        items[3].append((len(items[2]), "seg", seg))
                        v, seg = "0", None
                    if re.search(r"[A-Za-z_.]", v) and not re.match(r"-?0x", v):
                        items[3].append((len(items[2]), "off", v))
                        v = "0"
                    items[2] += (int(v, 0) & (1 << 8 * n) - 1).to_bytes(n, "little")
            elif op in (".string", ".ascii"):
                items[2] += eval("b" + a.replace('"', '"""', 1)[:-1] + '"""') if False else unquote(a) + (b"\0" if op == ".string" else b"")
            elif op in (".skip", ".zero", ".space"):
                items[2] += bytes(int(eval(a.split(",")[0])))
            elif op == ".p2align":
                if sec.startswith((".text", ".fartext")) or not items:
                    continue
                while len(items[2]) % (1 << int(a.split(",")[0])):
                    items[2] += b"\0"
            elif op == ".set":
                x, y = [z.strip() for z in a.split(",")]
                raise Err(".set %s %s" % (x, y))


def unquote(a):
    a = a[a.index('"') + 1:a.rindex('"')]
    out, i = bytearray(), 0
    esc = dict(n=10, t=9, r=13, b=8, f=12, v=11, a=7)
    while i < len(a):
        if a[i] != "\\":
            out += a[i].encode("latin1", "replace")
            i += 1
            continue
        m = re.match(r"[0-7]{1,3}", a[i + 1:])
        if m:
            out.append(int(m[0], 8) & 255)
            i += 1 + len(m[0])
        else:
            out.append(esc.get(a[i + 1], ord(a[i + 1])))
            i += 2
    return bytes(out)


def split(a):
    out, d, s = [], 0, ""
    for c in a:
        d += (c in "[(") - (c in "])")
        if c == "," and not d:
            out.append(s.strip())
            s = ""
        else:
            s += c
    return out + [s.strip()] if s.strip() else out


class Fn:
    """a function's lines -> self.out: ('text', instruction) with <symbol+n>, <hi:symbol>, <lo:symbol>; ('label', x), ('br', cc, x), ('call', x), ('table', x)"""
    def __init__(self, unit, name, lines, check=False):
        self.u, self.name, self.l, self.out, self.check = unit, name, lines, [], check
        self.labels = {a: i for i, (o, a) in enumerate(lines) if o == "label"}
        self.segments()
        i = 0
        while i < len(lines):
            self.i = i
            try:
                i += self.one(*lines[i]) or 1
            except Err as e:
                raise Err("%s: %s: %s %s: %s" % (unit.name, name, *lines[i], e))

    # ---- is ds surely the RAM here?
    def segments(self):
        n = len(self.l)
        self.near = [None] * n
        todo = [(0, True)]
        while todo:
            i, s = todo.pop()
            while i < n:
                old = self.near[i]
                new = s if old is None else old and s
                if old is not None and new == old:
                    break
                self.near[i] = s = new
                op, a = self.l[i]
                if op == "pop" and a == "ds":
                    s = i > 0 and self.l[i - 1] == ("push", "ss")
                elif op == "lds" or op == "mov" and a.startswith("ds"):
                    s = False
                if op == "jmp" and "[" in a:
                    todo += [(j, s) for x, j in self.labels.items()]
                    break
                if op == "jmp" or op in CC:
                    t = a.split()[0]
                    if t in self.labels:
                        todo.append((self.labels[t], s))
                if op in ("jmp", "retf", "ret"):
                    break
                i += 1

    # ---- are the flags as they are after line i used?
    def live(self, i, carry=False, seen=None):
        seen = set() if seen is None else seen
        i += 1
        while i < len(self.l) and i not in seen:
            seen.add(i)
            op, a = self.l[i]
            if op in CC:
                if not carry or op in ("jc", "jnc", "jb", "jae", "jbe", "ja"):
                    return op
                if a in self.labels and self.live(self.labels[a], carry, seen):
                    return op
            elif op in ("sbb", "adc", "rcl", "rcr", "cmc"):
                return op
            elif op == "lahf":
                return op
            elif op in ("inc", "dec"):
                if not carry:
                    return None
            elif op in SETS or op in ("call", "retf", "ret"):
                return None
            elif op == "jmp":
                if a not in self.labels:
                    return None
                i = self.labels[a]
                continue
            i += 1
        return None

    def t(self, s):
        self.out.append(("text", s))

    # ---- operands
    def expr(self, s):
        """a constant: number or <symbol+n>"""
        s = s.replace("offset ", "").strip()
        sym = re.findall(r'[A-Za-z_.$][\w.$]*', re.sub(r"0x[0-9a-fA-F]+", "0", s))
        if not sym:
            return int(eval(s))
        if len(sym) > 1:
            raise Err("two symbols")
        n = int(eval(re.sub(re.escape(sym[0]) + r"(?![\w.$])", "0", s)))
        return "%s%+d" % (sym[0], n)

    def mem(self, s):
        """-> (segment or None, registers, number or symbol)"""
        m = re.match(r"(?:(byte|word|dword) ptr )?(?:(\w\w):)?\[(.*)\]$", s)
        if not m:
            return None
        parts = re.findall(r"[+-]?[^+-]+", m[3])
        regs, rest = [], ""
        for p in parts:
            q = p.lstrip("+").strip()
            if q in R16:
                regs.append(q)
            else:
                rest += p if p[0] in "+-" else "+" + p
        return m[2], regs, self.expr(rest.lstrip("+")) if rest else 0

    def adr(self, s, plus=0):
        """the memory operand s as text for the assembler; what has to come before it is put out (never touches the flags)"""
        seg, regs, d = self.mem(s)
        if isinstance(d, str) and not regs:
            n, k = re.match(r"(.*)([+-]\d+)$", d).groups()
            return "(<%s%+d>)" % (n, int(k) + plus)
        if "bp" in regs or "sp" in regs or seg == "ss":
            near = True
        else:
            near = seg is None and self.near[self.i]
        base = [R16[r] for r in regs]
        if isinstance(d, str):          # an array in the RAM (or in the ROM, with its segment in ds / es)
            n, k = re.match(r"(.*)([+-]\d+)$", d).groups()
            d = "<%s%+d>" % (n, int(k) + plus)
        else:
            d += plus
        small = isinstance(d, int) and -0x100 < d < 0x100
        if near:
            if not base:
                return "(0x%x)" % (d & 0xFFFF)
            if len(base) == 1 and (small or isinstance(d, str) or 0 < d < 0x8000):
                return "(x%s)" % base[0] if d == 0 else "(x%s+%s)" % (base[0], d)
            q = "de1"                   # (its upper half is always 0)
        else:
            q = "wa1" if seg == "es" else "bc1"
            if not base:
                self.t("ld r%s,0x%x" % (q, d & 0xFFFF))
                return "(x%s)" % q
        # a sum of 16 bits, as the 8086 has it: here an index would be signed, and nothing goes round at 64 KB
        self.t("ld r%s,%s" % (q, base[0]))
        rest = base[1:] + ([] if small else [d if isinstance(d, str) else "0x%x" % (d & 0xFFFF)])
        op = self.l[self.i][0]
        keep = rest and (op in KEEP and self.live(self.i) or op in ("adc", "sbb", "rcl", "rcr"))
        if keep:
            self.t("ex f,f'")
        for x in rest:
            if x in W3:                 # (only this bank's registers can be added to)
                self.t("add %s,%s" % (base[0], x))
                self.t("ex %s,r%s" % (base[0], q))
            else:
                self.t("add r%s,%s" % (q, x))
        if keep:
            self.t("ex f,f'")
        return "(x%s%+d)" % (q, d) if small and d else "(x%s)" % q

    def one(self, op, a):
        L, i = self.l, self.i
        nxt = L[i + 1] if i + 1 < len(L) else ("", "")
        if op == "label":
            self.out.append(("label", a))
            return
        if op == "case":
            return
        if op == "cld":
            return
        if op == "raw":
            self.t(a)
            return
        o = split(a)
        if op in CC:
            self.out.append(("br", CC[op], a))
            return
        if op == "jmp":
            if a in self.labels:
                self.out.append(("br", "", a))
            elif re.match(r'[\w.$]+$', a):
                self.out.append(("jp", a))
            elif "@SEG" in a:
                self.out.append(("jp", re.search(r'"(.*)!"', a)[1]))
            else:
                self.table(a)
            return
        if op == "call":
            m = re.match(r'\("(.*)!"@SEG\):', a)
            if m:
                self.out.append(("call", m[1]))
            elif self.mem(a):           # a far pointer in memory
                self.t("ld rhl1,wa")
                self.t("push xix")
                x = self.adr(a)
                if "sp" in x:
                    raise Err("sp")
                self.t("ld xix,%s" % x)
                self.t("ld xhl1,xix")
                self.t("pop xix")
                self.t("call (xhl1)")
            else:
                self.out.append(("call", a))
            return
        if op in ("retf", "ret"):
            self.t("retd %s" % a if a else "ret")
            return
        if op == "enter":
            n = int(eval(o[0]))
            self.t("push iz")
            self.t("ld iz,sp")
            if n:
                self.t("lda xsp,xsp-%d" % n)
            return
        if op == "leave":
            self.t("ld sp,iz")
            self.t("pop iz")
            return
        if op == "push":
            if a == "cs":
                if nxt[0] != "call":
                    raise Err("push cs")
                return
            if a == "ss":
                if nxt[0] == "pop" and nxt[1] in SEGQ:
                    self.t("ld %s,0" % SEGQ[nxt[1]])
                    return 2
                self.t("pushw 0")
            elif a in SEGQ:
                self.t("push %s" % SEGQ[a])
            elif a in R16:
                self.t("push %s" % R16[a])
            elif self.mem(a):
                self.t("pushw %s" % self.adr(a))
            else:
                self.t("pushw %s" % self.imm(a, 2))
            return
        if op == "pop":
            if a in SEGQ:
                self.t("pop %s" % SEGQ[a])
            elif a in R16:
                self.t("pop %s" % R16[a])
            else:
                self.t("popw %s" % self.adr(a))
            return
        if op == "cwd":
            self.t("ld de,wa")
            self.t("exts xde")
            self.t("ld de,qde")
            return
        if op == "cbw":
            self.t("exts wa")
            return
        if op == "cmc":
            self.t("ccf")
            return
        if op == "lahf":
            if nxt != ("shl", "ah,\t1"):
                raise Err("lahf alone")
            self.t("scc z,w")
            self.t("rrc 1,w")
            return 2
        if op == "aam":
            self.t("extz wa")
            self.t("div wa,%s" % a)
            self.t("ex w,a")
            if self.live(i):
                self.t("or a,a")
            return
        if op == "xlat":                # al = [bx + al]
            seg = self.mem(a)[0] if a else None
            self.t("ld rh1,w")
            self.t("ld w,0")
            if seg in ("ds", "es") or seg is None and not self.near[i]:
                q = "wa1" if seg == "es" else "bc1"
                self.t("ld r%s,hl" % q)
                self.t("ld a,(x%s+wa)" % q)
            else:
                self.t("ld a,(xhl+wa)")
            self.t("ld w,rh1")
            return
        if op == "rep":
            self.movs(a)
            return
        if op in ("lds", "les"):
            d = R16[o[0]]
            m = self.adr(o[1], 2)
            self.t("pushw %s" % m)
            self.t("ld %s,%s" % (d, self.adr(o[1])))
            self.t("pop %s" % SEGQ[op[1:]])
            return
        if op == "lea":
            self.lea(R16[o[0]], o[1])
            return
        if op == "mov":
            return self.mov(*o)
        if op == "xchg":
            x, y = [self.reg(z)[1] for z in o]
            self.t("ex %s,%s" % (x, y))
            return
        if op in ("cmp", "add", "sub", "and", "or", "xor", "adc", "sbb", "test"):
            return self.alu(op, *o)
        if op in ("inc", "dec"):
            r = self.reg(a)
            if r:
                if r[0] == 2 and not self.live(i):
                    self.t("%s 1,%s" % (op, r[1]))
                elif r[0] == 2:
                    if self.live(i, True):
                        raise Err("carry kept")
                    self.t("%s %s,1" % ("add" if op == "inc" else "sub", r[1]))
                else:
                    self.t("%s 1,%s" % (op, r[1]))
            else:
                self.t("%s%s 1,%s" % (op, "w" if self.size(a) == 2 else "", self.adr(a)))
            return
        if op in ("neg", "not"):
            r = self.reg(a)
            if r:
                self.t("%s %s" % ("neg" if op == "neg" else "cpl", r[1]))
            else:
                z = self.size(a)
                if op == "not":
                    if self.live(i):
                        raise Err("flags")
                    self.t("xor%s %s,%s" % ("w" if z == 2 else "", self.adr(a), "0xffff" if z == 2 else "0xff"))
                else:
                    m = self.adr(a)
                    x = "wa" if z == 2 else "a"
                    self.t("push wa")
                    self.t("ld %s,%s" % (x, m))
                    self.t("neg %s" % x)
                    self.t("ld %s,%s" % (m, x))
                    self.t("pop wa")
            return
        if op in ("shl", "shr", "sar", "rcl", "rol", "ror", "rcr"):
            return self.shift(op, *o)
        if op in ("mul", "div", "idiv", "imul"):
            return self.muldiv(op, o)
        raise Err("?")

    def reg(self, a):
        return (2, R16[a]) if a in R16 else (1, R8[a]) if a in R8 else None

    def size(self, a):
        return 2 if a.startswith("word") else 1 if a.startswith("byte") else 0

    def imm(self, a, size):
        if "@SEG" in a:
            return "<hi:%s+0>" % re.search(r'"(.*)!"', a)[1]
        v = self.expr(a)
        if isinstance(v, str):
            return "<lo:%s>" % v
        return "0x%x" % (v & (0xFF if size == 1 else 0xFFFF))

    def mov(self, d, s):
        if d in SEGQ:
            if s == "ss":
                self.t("ld %s,0" % SEGQ[d])
            elif s in SEGQ:
                self.t("push %s" % SEGQ[s])
                self.t("pop %s" % SEGQ[d])
            elif s in R16:
                self.t("ld %s,%s" % (SEGQ[d], R16[s]))
            else:
                self.t("pushw %s" % self.adr(s))
                self.t("pop %s" % SEGQ[d])
            return
        r = self.reg(d)
        if s in SEGQ:
            if r:
                self.t("ld %s,%s" % (r[1], SEGQ[s]))
            else:
                m = self.adr(d)
                self.t("push %s" % SEGQ[s])
                self.t("popw %s" % m)
            return
        if s == "ss":
            if r:
                self.t("ld %s,0" % r[1])
            else:
                self.t("ldw %s,0" % self.adr(d))
            return
        q = self.reg(s)
        if r:
            self.t("ld %s,%s" % (r[1], q[1] if q else self.adr(s) if self.mem(s) else self.imm(s, r[0])))
        elif q:
            self.t("ld %s,%s" % (self.adr(d), q[1]))
        else:
            z = self.size(d)
            self.t("ld%s %s,%s" % ("w" if z == 2 else "", self.adr(d), self.imm(s, z)))

    def alu(self, op, d, s):
        T = dict(cmp="cp", sbb="sbc").get(op, op)
        r, q = self.reg(d), self.reg(s)
        nxt = self.live(self.i)
        if op == "test":
            if r and q and r == q:
                self.t("cp %s,0" % r[1])
                return
            if r and not q and not self.mem(s):
                v = self.imm(s, r[0])
                if int(v, 0) == (0xFF if r[0] == 1 else 0xFFFF):
                    self.t("cp %s,0" % r[1])
                    return
                if nxt in ("je", "jne", "lahf") and bin(int(v, 0)).count("1") == 1:
                    self.t("bit %d,%s" % (int(v, 0).bit_length() - 1, r[1]))
                    return
                x = {1: "rl1", 2: "rhl1"}[r[0]]
                self.t("ld %s,%s" % (x, r[1]))
                self.t("and %s,%s" % (x, v))
                self.signed(x, nxt)
                return
            if r:
                x = {1: "rl1", 2: "rhl1"}[r[0]]
                m = q[1] if q else self.adr(s)
                self.t("ld %s,%s" % (x, r[1]))
                self.t("and %s,%s" % (r[1], m))
                self.signed(r[1], nxt)
                self.t("ld %s,%s" % (r[1], x))
                return
            if q:
                self.i_swap = 1
                return self.alu("test", s, d)
            z = self.size(d)
            v = int(self.imm(s, z), 0)
            if v == (0xFF if z == 1 else 0xFFFF):
                self.t("cp%s %s,0" % ("w" if z == 2 else "", self.adr(d)))
                return
            if nxt in ("je", "jne", "lahf") and bin(v).count("1") == 1:
                n = v.bit_length() - 1
                self.t("bit %d,%s" % (n & 7, self.adr(d, n >> 3)))
                return
            m = self.adr(d)
            x = "wa" if z == 2 else "a"
            self.t("push wa")
            self.t("ld %s,%s" % (x, m))
            self.t("and %s,0x%x" % (x, v))
            self.signed(x, nxt)
            self.t("pop wa")
            return
        if r:
            self.t("%s %s,%s" % (T, r[1], q[1] if q else self.adr(s) if self.mem(s) else self.imm(s, r[0])))
        elif q:
            self.t("%s %s,%s" % (T, self.adr(d), q[1]))
        else:
            z = self.size(d)
            self.t("%s%s %s,%s" % (T, "w" if z == 2 else "", self.adr(d), self.imm(s, z)))
        if op in ("and", "or", "xor"):
            if r:
                self.signed(r[1], nxt)
            elif nxt in ("jl", "jg", "jle", "jge"):
                raise Err("signed after memory")

    def signed(self, x, nxt):           # (the parity is where the overflow should be)
        if nxt in ("jl", "jg", "jle", "jge"):
            self.t("cp %s,0" % x)

    def shift(self, op, d, n="1"):
        T = dict(shl="sla", shr="srl", sar="sra", rcl="rl", rcr="rr", rol="rlc", ror="rrc")[op]
        r = self.reg(d)
        nxt = self.live(self.i)
        if n == "cl":
            if not r or r[0] != 2 or nxt:
                raise Err("shift by cl")
            x = r[1]
            k = len(self.out)
            if x == "wa":
                self.t("ld de1?")
                self.out.pop()
                self.t("ld rhl1,bc")
                self.t("ex bc,wa")      # the value in BC, the number in A
                y = "bc"
            else:
                self.t("ld rhl1,wa")
                self.t("ld a,c")
                y = x
            s = ".S%d" % k
            self.t("cp a,0")
            self.out.append(("br", "z", s))
            self.labels[s] = -1
            self.t("%s a,%s" % (T, y))
            self.out.append(("label", s))
            if x == "wa":
                self.t("ld wa,bc")
                self.t("ld bc,rhl1")
            else:
                self.t("ld wa,rhl1")
            return
        n = int(eval(n))
        if not r:
            m = self.adr(d)
            for _ in range(n):
                self.t("%s%s %s" % (T, "w" if self.size(d) == 2 else "", m))
            return
        if op == "shl" and n <= 2 and r[0] == 2:
            for _ in range(n):
                self.t("add %s,%s" % (r[1], r[1]))
        elif op == "shl" and n <= 2:
            for _ in range(n):
                self.t("add %s,%s" % (r[1], r[1]))
        elif n == 8 and r[1] in ("wa", "bc", "de", "hl") and not nxt and op in ("shl", "shr"):
            lo, hi = r[1][1], r[1][0]
            self.t("ld %s,%s" % ((hi, lo) if op == "shl" else (lo, hi)))
            self.t("ld %s,0" % (lo if op == "shl" else hi))
        else:
            self.t("%s %d,%s" % (T, n, r[1]))
        if nxt in ("jl", "jg", "jle", "jge"):
            self.t("cp %s,0" % r[1])

    def muldiv(self, op, o):
        if self.live(self.i):
            raise Err("flags of " + op)
        T = dict(mul="mul", div="div", imul="muls", idiv="divs")[op]
        if len(o) == 1:
            r = self.reg(o[0])
            z = r[0] if r else self.size(o[0])
            if z == 1:
                self.t("%s wa,%s" % (T, r[1] if r else self.adr(o[0])))
                return
            if "div" in op:
                if r and r[1] == "de":
                    raise Err("div dx")
                x = r[1] if r else self.adr(o[0])
                self.t("ld qwa,de")
                self.t("%s xwa,%s" % (T, x))
            else:
                self.t("%s xwa,%s" % (T, r[1] if r else self.adr(o[0])))
            self.t("ld de,qwa")
            return
        d = R16[o[0]]
        if len(o) == 3:
            s = self.reg(o[1])
            if not s or s[1] != d:
                self.t("ld %s,%s" % (d, s[1] if s else self.adr(o[1])))
            self.t("mul x%s,%s" % (d, self.imm(o[2], 2)))
        else:
            s = self.reg(o[1])
            self.t("mul x%s,%s" % (d, s[1] if s else self.adr(o[1]) if self.mem(o[1]) else self.imm(o[1], 2)))
        if d in ("hl", "ix", "iy", "iz"):
            self.t("ld q%s,0" % d)

    def lea(self, r, s):
        seg, regs, d = self.mem(s)
        b = ["x" + R16[regs[0]]] + [R16[x] for x in regs[1:]]
        if isinstance(d, str):
            if len(b) > 1:
                raise Err("lea")
            self.t("lda %s,%s+<lo:%s>" % (r, b[0], d))
            return
        if len(b) == 1:
            self.t("lda %s,%s%+d" % (r, b[0], d) if d else "ld %s,%s" % (r, b[0][1:]))
            return
        self.t("lda %s,%s+%s" % (r, *b))
        while d:
            k = min(8, abs(d))
            if abs(d) > 24:
                self.t("lda %s,x%s%+d" % (r, r, d))
                if r in ("wa", "bc", "de"):
                    raise Err("lea far")
                break
            self.t("%s %d,%s" % ("inc" if d > 0 else "dec", k, r))
            d -= k if d > 0 else -k

    def movs(self, a):
        w = {"movsw": "w", "movsb": ""}[a]
        s = ".M%d" % len(self.out)
        self.labels[s] = -1
        self.t("push xhl")
        self.t("push xde")
        self.t("ld hl,ix")
        self.t("ld rde1,wa")
        self.t("ld wa,qbc1")
        self.t("ld qhl,wa")
        self.t("ld de,iy")
        self.t("ld wa,qwa1")
        self.t("ld qde,wa")
        self.t("ld wa,rde1")
        self.t("cp bc,0")
        self.out.append(("br", "z", s))
        self.t("ldir%s (xde+),(xhl+)" % w)
        self.out.append(("label", s))
        self.t("ld ix,hl")
        self.t("ld iy,de")
        self.t("pop xde")
        self.t("pop xhl")

    def table(self, a):
        m = re.match(r"word ptr cs:\[(\w\w)\+(\.L\w+)\]$", a)
        if not m:
            raise Err('jump')
        r, lab = R16[m[1]], m[2]
        k = self.labels[lab] + 1
        c = []
        while k < len(self.l) and self.l[k][0] == "case":
            c.append(self.l[k][1])
            k += 1
        self.t("ld rhl1,hl")
        if r != "hl":
            self.t("ld hl,%s" % r)
        self.t("add hl,hl")
        self.t("add xhl,<%s!+0>" % lab)
        self.t("ld xhl,(xhl)")
        self.t("push xhl")
        self.t("ld qhl,0")
        self.t("ld hl,rhl1")
        self.t("ret")
        self.out.append(("table", lab + "!", c))


@lru_cache(None)
def encode(s):
    if s == "call (xhl1)":
        return bytes([0xF3, 0x1C, 0xE8])
    e = enc.encode_line(s)
    if e.relocs:
        raise Err("reloc " + s)
    return bytes(e.data if hasattr(e, "data") else e.code)
