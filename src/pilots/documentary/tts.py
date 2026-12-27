"""Per-line narration with word boundaries (edge-tts backend; see src/tts/backends.py for Chatterbox)."""
import os, sys, json, asyncio
for k in list(os.environ):
    if k.lower() in ("http_proxy","https_proxy","all_proxy"): os.environ.pop(k)
import edge_tts
V=os.environ.get("VOICE","en-US-AndrewMultilingualNeural"); R=os.environ.get("RATE","+0%"); P=os.environ.get("PITCH","-3Hz")
lines=[l.strip() for l in open("lines.txt") if l.strip()]
async def one(i,t):
    fn=f"vo/l{i:02d}"
    c=edge_tts.Communicate(t,V,rate=R,pitch=P,boundary="WordBoundary"); words=[]
    with open(fn+".mp3","wb") as f:
        async for ch in c.stream():
            if ch["type"]=="audio": f.write(ch["data"])
            elif ch["type"]=="WordBoundary":
                s=ch["offset"]/1e7; words.append({"w":ch["text"],"s":s,"e":s+ch["duration"]/1e7})
    json.dump(words,open(fn+".json","w"))
async def go():
    force=set(int(x) for x in sys.argv[1:])
    for i,t in enumerate(lines):
        if os.path.exists(f"vo/l{i:02d}.json") and i not in force: continue
        for k in range(5):
            try: await asyncio.wait_for(one(i,t),40); break
            except Exception as e: print("retry",i,e); await asyncio.sleep(2)
asyncio.run(go())
