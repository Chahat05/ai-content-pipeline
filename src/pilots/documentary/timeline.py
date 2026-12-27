"""Lay out narration lines and shots (image, camera move) into timeline.json."""
import json, subprocess
def dur(f): return float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",f]))
LEAD=0.5
GAP={3:0.5,8:0.8,9:0.4,14:0.6,15:0.4,16:0.6}
# shots per line: (image, crop-variant, motion)
SH={0:[("s02","in"),("s03","right")],1:[("s04","in"),("s05","out")],2:[("s01","in"),("s31","in")],3:[("s06","left"),("s32","in")],
4:[("s28","in"),("s07","in")],5:[("s08","right"),("s09","in")],6:[("s10","left"),("s11","in")],
7:[("s12","right"),("s30","in")],8:[("s13","in"),("s29","in")],9:[("s14","in")],10:[("s07b","out")],
11:[("s15","in")],12:[("s16","in"),("s17","right")],13:[("s18","in"),("s19","in")],14:[("s20","in"),("s21","in")],
15:[("s27","left"),("s23","in")],16:[("s22","in"),("s22b","in")],17:[("s24","in")],18:[("s25","in"),("s25b","in")],19:[("s26","in")]}
t=LEAD; lines=[]; shots=[]
for i in range(20):
    d=dur(f"vo/l{i:02d}.mp3"); g=GAP.get(i,0.25)
    lines.append({"i":i,"start":round(t,3),"dur":d})
    end=t+d+g if i<19 else t+d+0.3
    sl=SH[i]; seg=(end-t)/len(sl)
    for k,(img,mv) in enumerate(sl): shots.append({"img":img,"mv":mv,"start":round(t+k*seg,3),"end":round(t+(k+1)*seg,3),"line":i})
    t=end
card={"start":round(t,3),"end":round(t+2.6,3)}
shots[0]["start"]=0.0
shots.append({"img":"s26","mv":"card","start":card["start"],"end":card["end"],"line":20})
T=card["end"]
json.dump({"lines":lines,"shots":shots,"total":T},open("timeline.json","w"),indent=1)
print("total",T,"shots",len(shots)); [print(s["img"],s["start"],round(s["end"]-s["start"],2)) for s in shots]
