"""Procedural score (pads, drone, ostinato, hits, risers) + ambience SFX, voice warmth/reverb, ducking -> mix_raw.wav + stems."""
import json, subprocess, numpy as np, soundfile as sf
from scipy.signal import butter, sosfilt, fftconvolve
SR=48000; tl=json.load(open("timeline.json")); T=tl["total"]; N=int(T*SR)+SR
L=tl["lines"]; st=lambda i:L[i]["start"]
rng=np.random.default_rng(3); t=np.arange(N)/SR
def load(fn):
    w=subprocess.run(["ffmpeg","-v","error","-i",fn,"-ac","1","-ar",str(SR),"-f","f32le","-"],capture_output=True).stdout
    return np.frombuffer(w,np.float32).copy()
def bp(x,lo,hi,o=2): return sosfilt(butter(o,[lo,hi],"band",fs=SR,output="sos"),x)
def lp(x,f,o=2): return sosfilt(butter(o,f,"low",fs=SR,output="sos"),x)
def hp(x,f,o=2): return sosfilt(butter(o,f,"high",fs=SR,output="sos"),x)
def env(a,b,fi=1.0,fo=1.0):
    e=np.zeros(N); i0,i1=int(a*SR),min(N,int(b*SR)); seg=np.ones(i1-i0)
    k=int(fi*SR); seg[:k]=np.linspace(0,1,k)[:len(seg[:k])]; k=int(fo*SR); seg[-k:]*=np.linspace(1,0,k)[-len(seg[-k:]):]
    e[i0:i1]=seg; return e
# ---------- VOICE ----------
voice=np.zeros(N)
for l in L:
    v=load(f"vo/l{l['i']:02d}.mp3"); i0=int(l["start"]*SR); voice[i0:i0+len(v)]+=v[:N-i0]
# warmth: low shelf-ish boost + gentle presence, tiny room reverb
voice=voice+0.25*lp(voice,180)+0.10*bp(voice,2500,5000)
ir=rng.normal(0,1,int(0.35*SR))*np.exp(-np.arange(int(0.35*SR))/SR/0.07); ir=lp(ir,4000); ir/=np.abs(ir).sum()
voice=voice+0.9*fftconvolve(voice,ir)[:N]*6
voice/=np.max(np.abs(voice))+1e-9; voice*=0.8
# ducking envelope
ve=np.sqrt(np.clip(lp(voice**2,4),0,None)); ve=np.clip(ve/ (np.percentile(ve[ve>1e-4],90)+1e-9),0,1)
ve=lp(ve,1.5); duck=1-0.55*np.clip(ve,0,1)
# ---------- MUSIC ----------
def saw(f,ph=0): return 2*((t*f+ph)%1)-1
def note(n): return 440*2**((n-69)/12)
chords=[ # (start, [midi notes]) D minor world
 (0,[38,50,57,62]),(8,[34,50,58,62]),(16,[41,53,57,60]),(24,[36,52,55,60]),
 (33,[38,50,57,65]),(41,[43,50,58,62]),(49,[45,52,57,61]),(57,[38,50,57,62]),
 (66,[34,53,58,62]),(74,[41,53,57,65]),(82,[36,55,60,64]),(91,[38,50,57,62]),
 (99,[43,55,58,62]),(107,[38,50,53,57]),(117,[34,46,53,58]),(124,[38,45,50,57])]
pad=np.zeros(N)
for k,(s,ns) in enumerate(chords):
    e=chords[k+1][0] if k+1<len(chords) else T+1
    sig=np.zeros(N); a,b=int(s*SR),min(N,int((e+1.5)*SR))
    tt=t[a:b]
    for n in ns:
        f=note(n)
        for d in (-0.08,0,0.07): sig[a:b]+=(2*((tt*f*(1+d/100)+rng.random())%1)-1)
    pad+=sig*env(s,e+1.5,1.8,1.8)
pad=lp(pad,900,2)*0.05
drone=(np.sin(2*np.pi*note(26)*t)+0.5*np.sin(2*np.pi*note(38)*t+1))*0.18
drone*=0.7+0.3*np.sin(2*np.pi*t/9)
# intensity curve
inten=np.interp(t,[0,4,40,57,62,70,90,94,107,117,124,127.5,T+1],[0.55,0.7,0.7,0.8,0.9,1.0,1.15,1.25,0.6,0.85,1.1,1.25,1.0])
# ostinato pulse (low string staccato) in the escalation section
puls=np.zeros(N)
for bt in np.arange(61.5,99,0.5):
    i0=int(bt*SR); n=int(0.22*SR); f=note(38 if int(bt*2)%4 else 45)
    seg=(2*((np.arange(n)/SR*f)%1)-1)*np.exp(-np.arange(n)/SR/0.06)
    puls[i0:i0+n]+=seg
puls=lp(puls,700)*0.12*env(61.5,99.5,4,2)
def hit(at,g=1.0,low=55):
    n=int(2.5*SR); x=np.arange(n)/SR; f=low*np.exp(-x*1.6)+28
    s=np.sin(2*np.pi*np.cumsum(f)/SR)*np.exp(-x/0.55)
    s+=lp(rng.normal(0,1,n),600)*np.exp(-x/0.08)*0.8
    o=np.zeros(N); i0=int(at*SR); o[i0:i0+n]=s[:N-i0]; return o*g
def riser(end,dur=2.2,g=0.25):
    n=int(dur*SR); x=np.arange(n)/SR; s=lp(hp(rng.normal(0,1,n),500),6000)*(x/dur)**2.5*0.5
    s+=np.sin(2*np.pi*np.cumsum(200+600*(x/dur)**2)/SR)*(x/dur)**3*0.3
    o=np.zeros(N); i0=int((end-dur)*SR); o[i0:i0+n]=s; return o*g
hits=hit(0.3,0.9)+hit(st(9),1.0)+hit(st(10)+3.4,0.7)+hit(st(15),1.2,60)+hit(tl["shots"][-1]["start"],1.3,50)+hit(st(19)+0.1,0.6)
for i in (12,13,14): hits+=hit(st(i),0.55,70)
rise=riser(st(15),2.4)+riser(tl["shots"][-1]["start"],2.6,0.3)+riser(st(9),1.6,0.15)
music=(pad+drone+puls)*inten*duck+hits*0.55+rise
# ---------- SFX ----------
pink=lp(rng.normal(0,1,N),1200,1)
wind=bp(rng.normal(0,1,N),250,1400,2)*(0.6+0.4*np.sin(2*np.pi*t/5.3)*np.sin(2*np.pi*t/2.1+1))
wind*=env(0,44,0.5,2)*0.9+env(90,99.5,1,1)*0.6
def crackle(a,b,g):
    o=np.zeros(N); i0,i1=int(a*SR),int(b*SR); cnt=int((b-a)*35)
    for p in rng.integers(i0,i1,cnt):
        n=int(SR*0.004); o[p:p+n]+=rng.normal(0,1,n)*np.exp(-np.arange(n)/(n/4))*rng.random()
    roar=lp(rng.normal(0,1,N),300)*0.6
    return (hp(o,1200)+roar)*env(a,b,0.6,0.8)*g
fire=crackle(41.2,44.2,0.35)+crackle(st(18)+3.0,T,0.45)+crackle(25.2,27.9,0.15)
crowd=np.zeros(N)
for k in range(10):
    am=np.clip(lp(rng.normal(0,1,N),3),0,None)*4
    crowd+=bp(rng.normal(0,1,N),300+rng.random()*300,900+rng.random()*900)*am
crowd=crowd/10*(env(44,57.2,1,1)*0.9+env(76.2,81,0.6,0.8)*1.2)
waves=lp(rng.normal(0,1,N),700)*(0.5+0.5*np.sin(2*np.pi*(t-86)/4.5))**2*env(85.8,91,0.8,1.0)*1.2
steam=hp(rng.normal(0,1,N),2500)*env(73.4,76.3,0.6,0.8)*0.035
sfx=(wind*0.55+fire+crowd*0.5+waves*0.7+steam)*(1-0.35*np.clip(ve,0,1))
mix=voice*1.0+music*0.33+sfx*0.30
st2=np.stack([mix+0.004*np.roll(music,240),mix+0.004*np.roll(music,-240)],1)
st2/=np.max(np.abs(st2))*1.12
sf.write("mix_raw.wav",st2[:int(T*SR)].astype(np.float32),SR)
print("nan",np.isnan(st2).sum()); sf.write("stem_voice.wav",(voice*1.0/np.max(np.abs(st2))/1.12)[:int(T*SR)].astype(np.float32),SR); sf.write("stem_bed.wav",((music*0.33+sfx*0.30)/np.max(np.abs(st2))/1.12)[:int(T*SR)].astype(np.float32),SR)
