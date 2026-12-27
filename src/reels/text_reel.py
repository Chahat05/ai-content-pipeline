#!/usr/bin/env python3
"""Text-beat reel renderer: spec.json {"beats":[{"type":"big"|"strike"|"type"|"result"|"cta","text":..,"dur":s}]} -> 1080x1920 mp4 (silent; add trending sound in app)."""
import json, os, sys, subprocess
from PIL import Image, ImageDraw, ImageFont
W, H, FPS = 1080, 1920, 30
BG=(17,19,22); LIME=(198,255,61); WHITE=(245,245,245); GREY=(150,155,160); BOX=(32,35,40); RED=(255,85,85)
F=os.environ.get("SYSTEM_FONT_DIR","/usr/share/fonts/truetype/dejavu/").rstrip("/")+"/"
HANDLE=os.environ.get("WATERMARK","@yourhandle")
bold=lambda s: ImageFont.truetype(F+"DejaVuSans-Bold.ttf",s); reg=lambda s: ImageFont.truetype(F+"DejaVuSans.ttf",s); mono=lambda s: ImageFont.truetype(F+"DejaVuSansMono.ttf",s)
def wrap(d,t,f,w):
    out,cur=[], ""
    for word in t.split():
        x=(cur+" "+word).strip()
        if d.textlength(x,font=f)<=w: cur=x
        else: out.append(cur); cur=word
    if cur: out.append(cur)
    return out
def center_block(d,lines,f,y,fill,lh=1.2):
    for ln in lines:
        d.text(((W-d.textlength(ln,font=f))/2,y),ln,font=f,fill=fill); y+=int(f.size*lh)
    return y
def frame(b,t,gt,total,logo):
    im=Image.new("RGB",(W,H),BG); d=ImageDraw.Draw(im)
    d.rectangle((0,0,int(W*gt/total),12),fill=LIME)
    im.paste(logo,(W//2-45,1700),logo); d.text(((W-d.textlength(HANDLE,font=bold(34)))/2,1800),HANDLE,font=bold(34),fill=GREY)
    p=min(1,t/0.25); k=b["type"]; txt=b["text"]
    if k=="big":
        f=bold(int(110*(0.85+0.15*p))); ls=wrap(d,txt,f,W-140); h=len(ls)*int(f.size*1.2)
        y=center_block(d,ls,f,(H-h)//2-80,WHITE)
        d.rectangle((W//2-160,y+10,W//2-160+int(320*p),y+24),fill=LIME)
    elif k=="strike":
        if b.get("kicker"): center_block(d,[b["kicker"].upper()],bold(44),640,LIME)
        f=bold(86); ls=wrap(d,txt,f,W-160); y0=760; y=center_block(d,ls,f,y0,GREY)
        sp=min(1,max(0,(t-0.6)/0.4))
        if sp>0:
            for i,ln in enumerate(ls):
                yy=y0+i*int(f.size*1.2)+f.size//2+8; lw=d.textlength(ln,font=f); x0=(W-lw)/2
                d.rectangle((x0,yy,x0+lw*sp,yy+12),fill=RED)
    elif k=="type":
        center_block(d,[b.get("kicker","PASTE THIS INSTEAD").upper()],bold(44),420,LIME)
        f=mono(48); n=int(len(txt)*min(1,t/(b["dur"]*0.75))); shown=txt[:n]+("▌" if int(t*2)%2==0 else " ")
        ls=wrap(d,txt,f,W-240); bh=len(ls)*66+100
        d.rounded_rectangle((70,520,W-70,520+bh),32,fill=BOX,outline=LIME,width=4)
        y=570; rem=shown
        for ln in ls:
            part=rem[:len(ln)]; rem=rem[len(ln):].lstrip(" ")
            d.text((115,y),part,font=f,fill=WHITE); y+=66
            if not rem: break
    elif k=="result":
        center_block(d,["RESULT"],bold(44),620,LIME)
        f=bold(84); ls=wrap(d,txt,f,W-160); im2=Image.new("RGB",(W,H),BG)
        center_block(d,ls,f,int(720+40*(1-p)),WHITE)
    elif k=="cta":
        f=bold(92); y=center_block(d,wrap(d,txt,f,W-140),f,640,WHITE)
        f2=bold(56); center_block(d,wrap(d,b.get("sub",""),f2,W-160),f2,y+60,LIME)
    return im
def main(spec,logo_path,out):
    s=json.load(open(spec)); beats=s["beats"]; total=sum(b["dur"] for b in beats)
    logo=Image.open(logo_path).convert("RGBA").resize((90,90))
    ff=subprocess.Popen(["ffmpeg","-loglevel","error","-y","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}","-r",str(FPS),"-i","-",
        "-f","lavfi","-i","anullsrc=r=44100:cl=stereo","-shortest","-c:v","libx264","-pix_fmt","yuv420p","-crf","20","-c:a","aac",out],stdin=subprocess.PIPE)
    gt=0
    for b in beats:
        for i in range(int(b["dur"]*FPS)):
            t=i/FPS; ff.stdin.write(frame(b,t,gt+t,total,logo).tobytes())
        gt+=b["dur"]
    ff.stdin.close(); ff.wait()
if __name__=="__main__":
    if len(sys.argv)<4: sys.exit("usage: text_reel.py spec.json logo.png out.mp4")
    main(*sys.argv[1:4])
