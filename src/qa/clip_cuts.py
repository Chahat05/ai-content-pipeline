"""clip_cuts.py <clip.mp4> [threshold=15] : list internal camera cuts (hard cuts) in a stock clip, so b-roll segments stay cut-free."""
import sys,subprocess,numpy as np
f=sys.argv[1]; th=float(sys.argv[2]) if len(sys.argv)>2 else 15
a,b=subprocess.check_output(["ffprobe","-v","error","-select_streams","v","-show_entries","stream=r_frame_rate","-of","csv=p=0",f]).decode().strip().split("/"); fps=float(a)/float(b)
raw=subprocess.run(["ffmpeg","-v","error","-i",f,"-vf","scale=160:90,format=gray","-f","rawvideo","-"],capture_output=True).stdout
fr=np.frombuffer(raw,np.uint8).reshape(-1,90,160).astype(np.float32); d=np.abs(np.diff(fr,axis=0)).mean((1,2))
cuts=[round((i+1)/fps,2) for i in np.where(d>th)[0]]
print(f, "dur",round(len(fr)/fps,2),"median diff",round(float(np.median(d)),2),"cuts",cuts)
