"""clip_cuts_rel.py <clip.mp4>: relative hard-cut detector (spike >3x local median AND histogram jump), fewer false hits on fast-motion clips than clip_cuts.py; run both."""
import sys,subprocess,numpy as np
f=sys.argv[1]
a,b=subprocess.check_output(["ffprobe","-v","error","-select_streams","v","-show_entries","stream=r_frame_rate","-of","csv=p=0",f]).decode().strip().split("/"); fps=float(a)/float(b)
raw=subprocess.run(["ffmpeg","-v","error","-i",f,"-vf","scale=160:90,format=gray","-f","rawvideo","-"],capture_output=True).stdout
fr=np.frombuffer(raw,np.uint8).reshape(-1,90,160).astype(np.float32)
d=np.abs(np.diff(fr,axis=0)).mean((1,2))
# histogram distance
h=np.array([np.histogram(x,32,(0,256))[0]/x.size for x in fr]); hd=np.abs(np.diff(h,axis=0)).sum(1)
out=[]
for i in range(len(d)):
    lo=max(0,i-5);hi=min(len(d),i+6); nb=np.concatenate([d[lo:i],d[i+1:hi]])
    med=np.median(nb) if len(nb) else 0
    if d[i]>max(8,3*med) and hd[i]>0.25: out.append((round((i+1)/fps,2),round(float(d[i]),1),round(float(med),1),round(float(hd[i]),2)))
print(f,"dur",round(len(fr)/fps,2),"cuts",out)
