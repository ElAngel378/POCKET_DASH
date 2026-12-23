#!/usr/bin/env python3
"""Dropped frames of a level along its real route: python pce/tools/check_route.py clubstep

The player's height is steered along the portals, orbs, pads and coins (random presses without dying end up above the
level, where there is little to draw: they hid 109 dropped frames in Clubstep)."""
import sys,bisect; sys.path.insert(0,'pce/tools')
import play, level_pack as L
name=sys.argv[1]; b=(play.OUT/"levels.txt").read_text().split(); lb=play.labels()
a=lambda n: lb[n]+0x2000 if lb[n]<256 else lb[n]
import os
W=os.path.getsize(f"levels/level_data/{name}.bin")//64*16
o=sorted((x,y+(16 if i in (0,1,2,3,8,9,24,25,121,126) else 0)) for x,y,i in L.objects(name) if i<42 or i in (121,126))
pts=[]
for x,y in o:
    if not pts or x-pts[-1][0]>40: pts.append((x,min(1006,max(16,y))))
print(name,"points",len(pts),pts[:4],file=sys.stderr)
xs=[p[0] for p in pts]; ys=[]
for x in range(0,W+64,16):
    k=bisect.bisect(xs,x)
    if k==0: y=1006
    elif k==len(xs): y=pts[-1][1]
    else:
        (x0,y0),(x1,y1)=pts[k-1],pts[k]; y=y0+(y1-y0)*(x-x0)/(x1-x0)
    ys.append(int(y))
X=f'''
local Y={{{",".join(map(str,ys))}}}
local g,seen,lastc,total,late=0,0,-1,0,{{}}
emu.addMemoryCallback(function() emu.write({a("lvl")},{b.index(name)},M); emu.write({a("_noclip")},1,M) end, emu.callbackType.exec,{lb["play"]},{lb["play"]},cpu,M)
emu.addMemoryCallback(function() g=g+1; seen=seen+1
 local x=w({a("_px")}) local y=Y[(x//16)+1] or 200
 local yb=math.floor(math.min(768,math.max(w({a("_top_px")}),y-128))/16)*16
 emu.write({a("_y_base")},yb&255,M) emu.write({a("_y_base")}+1,yb>>8,M) emu.write({a("_wy")},0,M) emu.write({a("_wy")}+1,y-yb,M) emu.write({a("_vel")},0,M) emu.write({a("_vel")}+1,0,M) emu.write({a("held")},0,M)
end, emu.callbackType.exec,{lb["_game_frame"]},{lb["_game_frame"]},cpu,M)
local last,mx,st,hist=0,0,0,{{}}
emu.addEventCallback(function()
 total=total+1; local d=r({a("drops")}) local bz=r({a("busy")}) if g>5 and g<4900 and bz>mx then mx=bz end
 if g>5 and d~=last then print("D "..g.." cam "..w({a("cam")}).." camy "..w({a("camy")}).." mode "..r({a("_mode")}).." n "..((d-last)&255).." satn "..r({a("satn")}).." starved "..r({a("starved")})) end
 last=d
 if g>5 and w({a("cam")})>{W-420} then print("E frames "..total.." game "..g.." busy most "..mx.." starved "..r({a("starved")})) emu.stop(0) end end, emu.eventType.endFrame)
'''
for l in play.run(9000,extra=X,each=99999,timeout=110)[2]:
    if l[:2] in("D ","E "): print(name,l)
