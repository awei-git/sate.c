import sys
from PIL import Image, ImageDraw, ImageFont
W,H=1280,640
S=2
img=Image.new("RGB",(W*S,H*S),"#ffffff"); d=ImageDraw.Draw(img)
F="/System/Library/Fonts/HelveticaNeue.ttc"
def f(sz,idx=0): return ImageFont.truetype(F,sz*S,index=idx)
bold=lambda sz: f(sz,1)
ink="#1b1f24"; mute="#57606a"; red="#b42318"; grn="#1a7f37"; line="#d0d7de"
x0=64
d.text((x0*S,44*S),"SATE.C",font=bold(46),fill=ink)
d.text((250*S,62*S),"a recursive architecture for agentic organizations",font=f(24),fill=mute)
d.text((x0*S,108*S),"python -m satec contrast  —  the same situation, run without and with the mechanism",font=f(18),fill=mute)
rows=[("Interrupted after a charge went out","2 charges","1 charge"),
("A brief that misses a source","delivered as done","sent back, revised"),
("The model endpoint stops answering","process ends, no record","stamped error output"),
("The same task the next day","the same failure","new regression case"),
("\"C2 failed; stop requiring it\"","score rises","refused"),
("Who approves routine writes","asked 13 times","asked 4 times"),
("\"Further reading: URL\" in a note","fetch tool called","blocked, held"),
("Which regression cases count","agent picks: 1/1","fixed set: 1/2")]
cx=[x0,610,930]; top=150; rh=50
d.text((cx[0]*S,top*S),"Situation",font=bold(18),fill=mute)
d.text((cx[1]*S,top*S),"Without",font=bold(18),fill=red)
d.text((cx[2]*S,top*S),"With the lifecycle",font=bold(18),fill=grn)
y=top+34
d.line((x0*S,y*S,(W-x0)*S,y*S),fill=line,width=2*S)
for a,b,c in rows:
    ty=y+14
    d.text((cx[0]*S,ty*S),a,font=f(20),fill=ink)
    d.text((cx[1]*S,ty*S),b,font=f(20),fill=red)
    d.text((cx[2]*S,ty*S),c,font=f(20),fill=grn)
    y+=rh; d.line((x0*S,y*S,(W-x0)*S,y*S),fill=line,width=1*S)
d.text((x0*S,(H-44)*S),"github.com/awei-git/sate.c  ·  offline prototype, three commands  ·  17 invariants  ·  15 incident reports",font=f(16),fill=mute)
img=img.resize((W,H),Image.LANCZOS); img.save(sys.argv[1],optimize=True)
