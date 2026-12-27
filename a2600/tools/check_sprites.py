"""Is every sprite in a level drawn where the level has it, in every frame? python a2600/tools/check_sprites.py LEVEL SEED [ROM]
SEED 0: the way passable.py found; others: wild pressing without dying. Also counts the lines of every frame (all 262)."""
import sys,random; sys.path.insert(0, 'a2600/tools')
import build_game as g
from tia_view import *
from collections import Counter
import io,contextlib
i=int(sys.argv[1]); seed=int(sys.argv[2]); g.use(i); k=g.L['key']; rom=bytearray(open(sys.argv[3] if len(sys.argv)>3 else 'a2600/bin/pocketdash.a26','rb').read())
with contextlib.redirect_stdout(io.StringIO()): objs=g.objects(g.collision())
lab={l.split()[2][1:]:int(l.split()[1],16) for l in open(f'a2600/build/{k}.lbl').read().splitlines()}
if seed:                                         # nobody dies, wild pressing
    pat=bytes([0xA9,45,0x85,lab['dead']])
    n=0
    for b in range(i*4,i*4+4):
        q=rom.find(pat,b*4096,b*4096+4096)
        while q>=0: rom[q:q+4]=b'\xEA'*4; n+=1; q=rom.find(pat,q+4,b*4096+4096)
    print('patched',n)
held=set() if seed else set(eval(open(f"a2600/build/{k}/{'coins' if i>1 else 'way'}.txt").read()))
rnd=random.Random(seed); m=View(bytes(rom)); start(m,i,0); G=lambda n:m.ram[lab[n]-128]
CELL={}
for c,r,kd,n in objs:
    for j in range(n): CELL.setdefault((r,c+j),[]).append(kd)
SH={kk:[a for a,_ in v[0]] for kk,v in g.KINDS.items()}
COP={0:(0,),1:(0,16),3:(0,16,32),5:(0,),7:(0,),2:(0,32),4:(0,64),6:(0,32,64)}
def ok(t,kd):
    s=SH[kd]; return any(t==s[a:a+len(t)] for a in range(13-len(t)))
n=0; p1=0; hm=0; fr=0; nu=0; bad=[]; tot=0; odd=Counter(); press=False; left=0; X0=3.5
while G('over')<1 and not G('dead') and fr<6500:
    if seed:
        left-=1
        if left<0: press=not press; left=rnd.choice((2,6,15,30,60) if press else (1,4,12,25,40))
        m.fire=press
    else: m.fire=n+1 in held
    x=G('pos')|G('posh')<<8; cam=G('cam'); l=m.frame(); n+=(G('pos')|G('posh')<<8)!=x; fr+=1
    f0=m.frames[-2]; cur=None; runs=[]; odd[m.frames[-1]-f0]+=1
    for c,a,v in l:
        clk=c%76*3-68; line=c//76-f0
        if a==33: hm=v
        elif a==17: p1=(max(clk,-3)+5)%160; cur=None
        elif a==5: nu=v
        elif a==42:
            p1=(p1-((hm>>4^8)&15)+(0 if c%76 in (73,74) else 8))%160
            cur=[line,p1,[]]; runs.append(cur)
        elif a==28 and cur: cur[2].append((line,v,nu))
    for line,p,gr in runs:
        z=[q for q,(_,v,_) in enumerate(gr) if v]
        if not z: continue
        gr=gr[z[0]:z[-1]+1]; t=[v for _,v,_ in gr]; tot+=1
        for o in COP[gr[-1][2]&7]:
            px=(p+o)%160; col=round((px-X0+x)/16); dx=px-X0+x-col*16
            rw=(cam+91.5-line/2)/12
            c=[(r,kd) for r in range(max(0,int(rw)-2),int(rw)+4) for kd in CELL.get((r,col),()) if ok(t,kd) and abs(r-rw)<1.3]
            if not c or abs(dx)>4: bad.append((fr,x//16,x&15,cam,'line',line,'x',px,'copy',o,[f'{v:x}' for v in t],round(rw,1),round(dx,1),[CELL.get((r,col)) for r in range(max(0,int(rw)-1),int(rw)+3)]))
print(k,'seed',seed,'dead' if G('dead') else 'ok',fr,'lines',dict(odd),tot,'drawn',len(bad),'wrong')
for b in bad[:int(sys.argv[4]) if len(sys.argv)>4 else 14]: print('  ',b)
