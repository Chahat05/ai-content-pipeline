"""Build sample.srt subtitles from timeline.json + lines.txt + per-line word timings (vo/lNN.json)."""
import json, re
tl=json.load(open("timeline.json")); lines=[l.strip() for l in open("lines.txt") if l.strip()]
def ts(x): ms=int(round(x*1000)); return f"{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d},{ms%1000:03d}"
def chunks(text,maxc=42):
    parts=re.split(r'(?<=[.?!])\s+',text); out=[]
    for p in parts:
        while len(p)>maxc:
            cut=p.rfind(", ",0,maxc+1)
            if cut<12: cut=p.rfind(" ",0,maxc+1)
            out.append(p[:cut+1].strip()); p=p[cut+1:].strip()
        if p: out.append(p)
    # merge tiny tails
    m=[]
    for c in out:
        if m and len(c)<10 and len(m[-1])+len(c)<52: m[-1]+=" "+c
        else: m.append(c)
    return m
cues=[]
for l,text in zip(tl["lines"],lines):
    w=json.load(open(f"vo/l{l['i']:02d}.json")); a=l["start"]+w[0]["s"]; b=l["start"]+w[-1]["e"]
    cs=chunks(text); tot=sum(len(c) for c in cs); t=a
    for c in cs:
        d=(b-a)*len(c)/tot; cues.append([t,t+d,c]); t+=d
for i in range(len(cues)-1): cues[i][1]=min(cues[i][1]+0.25,cues[i+1][0]-0.04)
cues[-1][1]+=0.4
with open("../sample.srt","w") as f:
    for i,(a,b,c) in enumerate(cues,1): f.write(f"{i}\n{ts(a)} --> {ts(b)}\n{c}\n\n")
print(len(cues))
