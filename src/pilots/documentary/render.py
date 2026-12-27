"""Documentary-style 1080p renderer: Ken Burns moves, crossfades, grain, vignette, dust particles, title cards.
usage: python render.py START_S END_S out.mp4"""
import sys, json, math, subprocess, numpy as np, cv2, os
from PIL import Image, ImageDraw, ImageFont
W,H,FPS=1920,1080,30
tl=json.load(open("timeline.json")); SH=tl["shots"]; T=tl["total"]
XF=0.5  # crossfade
SRCW,SRCH=2304,1296
# crop variants (x0,y0,w) fraction, keep 16:9
CROP={"s07b":(0.36,0.22,0.6),"s25b":(0.30,0.12,0.62),"s22b":(0.48,0.22,0.52),"s18":(0.07,0.13,0.87),"s07":(0.067,0,0.866)}
FIRE={"s31x","s11","s19","s25","s25b","s26","s28","s22","s22b","s15","s17"}
DUST={"s31","s32","s01","s02","s03","s04","s06","s08","s09","s10","s20","s23","s12"}
cache={}
def src(name):
    if name in cache: return cache[name]
    base=name[:3]
    import glob; f=glob.glob(f"img/{base}_*.png")[0]
    im=cv2.imread(f)[:,:,:].astype(np.uint8)
    h,w=im.shape[:2]
    x0,y0,cw=CROP.get(name,(0,0,1)); ch=cw*w*9/16/h
    im=im[int(y0*h):int(y0*h+ch*h), int(x0*w):int(x0*w+cw*w)]
    im=cv2.resize(im,(SRCW,SRCH),interpolation=cv2.INTER_LANCZOS4)
    bl=cv2.GaussianBlur(im,(0,0),1.6); im=cv2.addWeighted(im,1.45,bl,-0.45,0)  # mild unsharp
    cache[name]=im; return im
def ease(x): return x*x*(3-2*x)
def shot_frame(s,t):
    im=src(s["img"]); d=s["end"]-s["start"]+XF; p=min(max((t-s["start"]+XF/2)/d,0),1); p=ease(p)*0.85+p*0.15
    mv=s["mv"]; base=W/SRCW  # scale at zoom 1 so source width maps to output exactly... we want output=crop of source
    if mv=="in": z=1.0+0.10*p; cx,cy=0.5,0.5
    elif mv=="out": z=1.10-0.10*p; cx,cy=0.5,0.5
    elif mv=="left": z=1.08; cx,cy=0.54-0.08*p,0.5
    elif mv=="right": z=1.08; cx,cy=0.46+0.08*p,0.5
    elif mv=="card": z=1.12+0.04*p; cx,cy=0.5,0.5
    sc=base*z  # output px per source px
    # map source center (cx*SRCW, cy*SRCH) to output center
    tx=W/2-sc*cx*SRCW; ty=H/2-sc*cy*SRCH
    # clamp so no borders
    tx=min(0,max(W-sc*SRCW,tx)); ty=min(0,max(H-sc*SRCH,ty))
    M=np.float32([[sc,0,tx],[0,sc,ty]])
    return cv2.warpAffine(im,M,(W,H),flags=cv2.INTER_CUBIC,borderMode=cv2.BORDER_REFLECT)
# overlays
yy,xx=np.mgrid[0:H,0:W]; r=np.sqrt(((xx-W/2)/(W/2))**2+((yy-H/2)/(H/2))**2)
VIG=(1-0.38*np.clip(r-0.55,0,1)**1.6).astype(np.float32)[...,None]
rng=np.random.default_rng(7)
GRAIN=[cv2.resize(rng.normal(0,1,(H//2,W//2)).astype(np.float32),(W,H))[...,None] for _ in range(6)]
PART=rng.random((140,4))  # x,y,size,speed
def particles(fr,t,amt):
    ov=np.zeros((H,W),np.float32)
    for x,y,s,v in PART:
        px=int(((x+t*0.02*(0.5+v))%1)*W); py=int(((y-t*0.01*(0.3+v)+0.02*math.sin(t*0.7+x*9))%1)*H)
        cv2.circle(ov,(px,py),int(1+s*2.5),float(0.25+0.6*s),-1,cv2.LINE_AA)
    ov=cv2.GaussianBlur(ov,(0,0),1.2)[...,None]*amt
    return fr+ov*np.array([150,200,255],np.float32)  # warm (BGR)
F_CIN=lambda sz: ImageFont.truetype("fonts/Cinzel.ttf",sz)
def text_layer(lines_spec,left=None):
    img=Image.new("RGBA",(W,H),(0,0,0,0)); d=ImageDraw.Draw(img)
    for (txt,font,y,spacing,col) in lines_spec:
        chars=list(txt); widths=[d.textlength(c,font=font) for c in chars]; tw=sum(widths)+spacing*(len(chars)-1)
        x=(W-tw)/2 if left is None else left
        for c,wd in zip(chars,widths):
            d.text((x+2,y+2),c,font=font,fill=(0,0,0,160)); d.text((x,y),c,font=font,fill=col); x+=wd+spacing
    a=np.array(img).astype(np.float32); return a
LOC={"s02":"THE SAHARA DESERT  \u00b7  1352","s04":"TAGHAZA","s16":"HAN CHINA  \u00b7  c. 117 BC","s18":"FRANCE  \u00b7  1780s","s20":"INDIA  \u00b7  1930","s24":"EASTERN EUROPE  \u00b7  c. 6000 BC"}
TXT={}
for k,v in LOC.items(): TXT[k]=text_layer([(v,F_CIN(38),H-128,6,(240,228,205,255))],left=110)
TXT["card"]=text_layer([("CHAPTER  1",F_CIN(34),H/2-95,10,(225,205,170,255)),("THE FIRST SALT",F_CIN(96),H/2-40,8,(250,242,228,255))])
def over(fr,layer,a):
    if a<=0: return fr
    al=layer[...,3:4]/255*a; rgb=layer[...,2::-1]  # RGBA->BGR
    return fr*(1-al)+rgb*al
def frame(t,fi):
    act=[s for s in SH if s["start"]-XF/2<=t<s["end"]+XF/2]
    acc=None; wsum=0
    for s in act:
        w=1.0
        if t<s["start"]+XF/2 and s is not SH[0]: w=ease(min(1,(t-(s["start"]-XF/2))/XF))
        fr=shot_frame(s,t).astype(np.float32)
        if s["img"] in FIRE: fr*= (0.94+0.06*math.sin(t*11.3)*math.sin(t*3.7+1)+0.03*math.sin(t*23.1))
        acc=fr*w if acc is None else acc*(1-w)+fr*w
    fr=acc
    cur=[s for s in SH if s["start"]<=t<s["end"]]; cur=cur[0] if cur else SH[-1]
    if cur["img"] in DUST: fr=particles(fr,t,0.55)
    if cur["mv"]=="card":
        p=(t-cur["start"])/(cur["end"]-cur["start"]); fr*= (1-0.55*min(1,p*2))
    # grade: gentle s-curve + warm highlights
    x=fr/255; x=np.clip(x,0,1); x=x+0.08*(x-x*x)*(2*x-1)*-1  # slight contrast
    fr=x*255
    fr=fr*VIG
    fr=fr+GRAIN[fi%6]*7
    # text
    if cur["mv"]=="card":
        p=(t-cur["start"]); fr=over(fr,TXT["card"],min(1,max(0,(p-0.3)/0.8)))
    for k in LOC:
        ss=[s for s in SH if s["img"]==k]
        if not ss: continue
        s=ss[0]; st=s["start"]+0.5; en=min(s["start"]+3.6,s["end"]+0.8)
        if st<=t<=en: fr=over(fr,TXT[k],min(1,(t-st)/0.6,(en-t)/0.6))
    # fade in from black at very start, fade out at end
    if t<0.8: fr*=t/0.8
    if t>T-0.6: fr*=max(0,(T-t)/0.6)
    return np.clip(fr,0,255).astype(np.uint8)
if __name__=="__main__":
    a,b,out=float(sys.argv[1]),float(sys.argv[2]),sys.argv[3]
    f0,f1=int(round(a*FPS)),int(round(min(b,T)*FPS))
    p=subprocess.Popen(["ffmpeg","-y","-v","error","-f","rawvideo","-pix_fmt","bgr24","-s",f"{W}x{H}","-r",str(FPS),"-i","-","-c:v","libx264","-preset","veryfast","-crf","20","-pix_fmt","yuv420p",out],stdin=subprocess.PIPE)
    for fi in range(f0,f1):
        p.stdin.write(frame(fi/FPS,fi).tobytes())
    p.stdin.close(); p.wait(); print("done",out,f1-f0)
