#!/usr/bin/env python3
"""Whole-level run in Mesen: collision on, no death (DEBUG_GODMODE), the player's height led by the level's portals,
orbs and pads. Reports dropped frames, the time each part takes and the picture's limits.
Usage: python gg/tools/route.py ROM:level[:out.png] ...   (level: its name; ROMs of build.py -DDEBUG_PROFILE -DDEBUG_GODMODE)"""
import io, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
MESEN = r'C:\Users\soter\OneDrive\Documents\Mesen.exe'
PORT = {0, 1, 2, 3, 8, 9, 24, 25, 121, 126}
HPORT = {16, 17, 18, 19}
HINT = {4, 5, 6, 10, 11, 12, 13, 14, 20, 21, 37}
NAMES = ["", "scroll", "objects", "physics", "camera", "prepare", "wait", "upload", "sprites", "music"]


def route(name):
    t = (ROOT / "src/sprites" / (name + "_sprites.c")).read_text().split('_sp[] = {')[1].split('};')[0]
    W = {}
    for x, y, o in re.findall(r'\{(\d+), (\d+), (\d+)\}', t):
        x, y, o = int(x), int(y), int(o)
        if o in PORT: W.setdefault(x, []).append((0, y + 16))
        elif o in HPORT: W.setdefault(x + 16, []).append((0, y))
        elif o in HINT: W.setdefault(x, []).append((1, y))
    out, last = [], None
    for x in sorted(W):
        c = W[x]
        p = [q for q in c if q[0] == 0] or c
        y = min(p, key=lambda q: abs(q[1] - last))[1] if last is not None else max(q[1] for q in p)
        last = y
        out.append((x, y, int(p[0][0] == 0)))
    return out


LUA = r'''
local M=emu.memType.smsMemory
local P,CT,CC=%(player)d,%(scratch_buf)d,%(collision_columns)d
local W={%(route)s}
local SH={%(shots)s} local si=1
local rd=function(a) return emu.read(a,M) end
local function w16(a) return rd(a)+256*rd(a+1) end
local i,n,snaps,walls=1,0,0,0
local function tgt(x)
 while i<#W and W[i+1][1]<=x do i=i+1 end
 if #W==0 then return nil,false end
 local a,b=W[i],W[i+1]
 if x<a[1] then return a[2],(a[3]==1 and a[1]-x<=26) end
 if not b then return a[2],false end
 if b[3]==1 and b[1]-x<=26 then return b[2],true end
 if a[3]==1 and x-a[1]<12 then return a[2],true end
 return a[2]+(b[2]-a[2])*(x-a[1])/(b[1]-a[1]),false
end
local solid={[5]=1,[6]=1,[7]=1,[9]=1,[0x16]=1}
local function sol(c,r) return solid[rd(CT+rd(CC+c*16+r))]~=nil end
local function sety(y) if y<0 then y=0 elseif y>238 then y=238 end emu.write(P+2,0,M) emu.write(P+3,math.floor(y),M) emu.write(P+4,0,M) emu.write(P+5,0,M) end
local function free(y,t)
 local best,bd=nil,9999
 for r=0,14 do if not sol(0,r) and not sol(1,r) then local d=math.abs(r*16-y)+0.2*math.abs(r*16-t); if d<bd then best,bd=r*16,d end end end
 return best
end
emu.addMemoryCallback(function()
 local x,y,yb,mode,g=w16(P),rd(P+3),w16(P+24),rd(P+9),rd(P+8)
 local T,near=tgt(x); if not T then T=y+yb end; local t=T-yb; n=n+1
 local press
 if mode==1 or mode==3 then
  press=(y>t+3); if g~=0 then press=(y<t-3) end
  if mode==3 and press then press=(x%%30)<8 end
  if math.abs(y-t)>((near and 12) or 28) then local s=(near and 14) or 5; if y>t then y=y-s else y=y+s end; if y<0 then y=0 elseif y>238 then y=238 end emu.write(P+3,math.floor(y),M); snaps=snaps+1 end
 else
  press=(x%%150)<40
  if mode==2 then press=(x%%190)<12 end
  if near and math.abs(y-t)>20 then sety(t) y=t snaps=snaps+1
  elseif math.abs(y-t)>84 then local f=free(t,t) if f then sety(f) y=f snaps=snaps+1 end end
 end
 local r=math.floor((y+8)/16)
 if r>=0 and r<16 and sol(((x%%16)==0) and 0 or 1,r) then local f=free(y,t) if f and f~=y then sety(f) walls=walls+1 end end
 emu.write(%(bot_joy)d, press and %(ja)d or 0, M)
end, emu.callbackType.exec,%(player_update)d,%(player_update)d,emu.cpuType.sms,M)

local sec,secmax,it,iters={}, {}, {}, 0
for k=1,9 do sec[k]=0 secmax[k]=0 it[k]=0 end
local last,lc,seen,busyall=nil,0,false,{}
local shown={0,0,0,0} local over8,lost8,full,maxspr,sprsum,late,laten,colmin=0,0,0,0,0,0,0,99
local on=false local big={}
 local over10,lost10=0,0
emu.addMemoryCallback(function(a,v)
 local s=emu.getState() local c=s["cpu.cycleCount"]
 if v<1 or v>9 then return end
 if v==7 and last==7 then       -- the upload's end
  local line=s["vdp.scanline"]
  if on and line<168 then if line>=24 then laten=laten+1 end if line>late then late=line end end
  return
 end
 if last and on then it[last]=it[last]+(c-lc) end
 if v==1 and last==7 and on then
  iters=iters+1 if iters%%8==0 then print("CAM "..w16(%(cam_px)d).." "..w16(%(yb)d)) end local b=0 local itl={} for k=1,9 do itl[k]=it[k] end
  for k=1,9 do local t=it[k] sec[k]=sec[k]+t if t>secmax[k] then secmax[k]=t end if k~=6 then b=b+t end it[k]=0 end
  if b>62000 and #big<200 then big[#big+1]="x"..w16(P).." ="..b.." fx"..rd(%(fx)d).." mode"..rd(P+9).." obj"..itl[2].." phy"..itl[3].." cam"..itl[4].." pre"..itl[5].." up"..itl[7].." spr"..itl[8].." mus"..itl[9] end
  local q=math.floor(b/5974)+1 if q>12 then q=12 end busyall[q]=(busyall[q] or 0)+1
  -- the map columns: how many are ready past the right edge
  local m=w16(%(col_next)d)*16-(w16(%(cam_px)d)+128) if w16(%(cam_px)d)>40 and w16(%(col_next)d)<%(w)d and m<colmin then colmin=m end
 end
 if v==7 and last~=9 then     -- (after 9 it is the music interrupt putting the mark back)
  seen=true
  local k=rd(%(sat_n)d) sprsum=sprsum+k if k>maxspr then maxspr=k end if k>=64 then full=full+1 end
  local L={} for q=0,k-1 do local y=rd(0xDA00+q)+1 for z=y,y+15 do L[z]=(L[z] or 0)+1 end end
  local o,z,o2=false,0,false for y=24,167 do local h=L[y] or 0 if h>8 then o=true z=z+h-8 end if h>10 then o2=true lost10=lost10+h-10 end end if o2 then over10=over10+1 end
  if o then over8=over8+1 lost8=lost8+z end
 end
 last=v lc=c
end, emu.callbackType.write,%(gpmark)d,%(gpmark)d,emu.cpuType.sms,M)
local frames,drops,dl,px=0,0,{},-1
emu.addEventCallback(function()
 local x=w16(%(cam_px)d)
 if x>3 and x<40 then on=true end
 if on then
  if x+300<px or frames>7000 then   -- (a little lower: the frame ended between the two bytes)
   print("END x "..px.." frames "..frames.." snaps "..snaps.." walls "..walls)
   print("DROP "..(frames-iters-1).." (frames without an upload: "..drops..") "..table.concat(dl," "))
   for k=1,9 do print("SEC "..k.." "..math.floor(sec[k]/iters).." "..secmax[k]) end
   local b={} for q=1,12 do b[q]=busyall[q] or 0 end print("BUSY "..table.concat(b," "))
   for _,l in ipairs(big) do print("BIG "..l) end
   print("LATE "..late.." "..laten.." COLMIN "..colmin.." ANIM "..rd(%(anim_steps)d).." SKY "..(rd(%(sky_skips)d)+256*rd(%(sky_skips)d+1)))
   print("SPR avg "..math.floor(sprsum/iters).." max "..maxspr.." full "..full.." over8 "..over8.." lostlines "..lost8.." over10 "..over10.." lostlines "..lost10.." iters "..iters)
   emu.stop(0) return
  end
  frames=frames+1
  if not seen then drops=drops+1 dl[#dl+1]=tostring(x) end
  if SH[si] and x>=SH[si] then si=si+1 local p=emu.takeScreenshot() print("P "..x.." "..(p:gsub('.',function(c) return string.format('%%02x',c:byte()) end))) end
  px=x
 end
 seen=false
end, emu.eventType.endFrame)
'''


def run(rom, level, shots=()):
    p = ROOT / "gg/build" / rom
    sym = {}
    for l in Path(str(p) + ".noi").read_text().splitlines():
        m = re.match(r"DEF _(\w+) 0x([0-9A-Fa-f]+)", l)
        if m:
            sym[m.group(1)] = int(m.group(2), 16) & 0xFFFF
    v = {k: sym[k] for k in ("sky_skips", "player", "scratch_buf", "collision_columns", "bot_joy", "player_update", "gpmark", "sat_n",
                             "col_next", "cam_px", "anim_steps", "fx", "yb")}
    w = len((ROOT / "levels/level_data" / (level + ".bin")).read_bytes()) // 64
    v.update(route=",".join("{%d,%d,%d}" % r for r in route(level)), shots=",".join(map(str, shots)), ja=JA, w=w)
    with tempfile.TemporaryDirectory() as t:
        # the ROM with this level as its first
        rom = bytearray(Path(str(p) + ".sms").read_bytes())
        rom[sym["start_level"]] = (ROOT / "gg/gen/levels.txt").read_text().split().index(level)
        g = Path(t) / "r.sms"
        g.write_bytes(rom)
        s = Path(t) / "r.lua"
        s.write_text(LUA % v)
        r = subprocess.run([MESEN, '--testrunner', str(g), str(s)], capture_output=True, text=True, timeout=400)
    out, seen = [], set()
    for l in dict.fromkeys(r.stdout.splitlines()):      # (Mesen prints lines twice)
        if re.match(r"END|BIG|DROP|SEC|BUSY|LATE|SPR|CAM|P |.*rror", l):
            k = l if l[:2] in ("BI", "P ", "CA") else " ".join(l.split()[:2]) if l.startswith("SEC") else l.split()[0]
            if k not in seen:
                out.append(l)
            seen.add(k)
    return out


JA = int(re.search(r"#define\s+J_A\s+\S*?(0b[01]+|0x\w+|\d+)", Path("C:/gbdk/include/sms/sms.h").read_text()).group(1), 0)


def main():
    jobs = [a.split(":") for a in sys.argv[1:]]

    def go(j):
        sh = []
        if len(j) > 2:
            w = len((ROOT / "levels/level_data" / (j[1] + ".bin")).read_bytes()) // 64 * 16
            sh = [150 + k * (w - 400) // 24 for k in range(24)]
        return run(j[0], j[1], sh)
    with ThreadPoolExecutor(6) as ex:
        for j, out in zip(jobs, ex.map(go, jobs)):
            print("==", *j)
            pics = []
            for l in out:
                if l.startswith("CAM"):
                    pass
                elif l.startswith("P "):
                    pics.append(l.split(" ", 2)[2])
                elif l.startswith("SEC"):
                    _, k, a, m = l.split()
                    print("   %-8s avg %6s  max %6s cycles" % (NAMES[int(k)], a, m))
                else:
                    print("  ", l[:400])
            if pics:
                from PIL import Image
                L = [Image.open(io.BytesIO(bytes.fromhex(h))).convert("RGB") for h in pics]
                sheet = Image.new("RGB", (6 * 162, -(-len(L) // 6) * 146), (255, 0, 255))
                for i, m in enumerate(L):
                    sheet.paste(m, (i % 6 * 162, i // 6 * 146))
                sheet.save(j[2])


if __name__ == "__main__":
    main()
