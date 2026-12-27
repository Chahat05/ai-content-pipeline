"""Grid of images: python sheet.py out.jpg a.png b.png ..."""
import sys; from PIL import Image
fs=sys.argv[2:]; W=640
ims=[Image.open(f).convert('RGB') for f in fs]; ims=[i.resize((W,int(i.height*W/i.width))) for i in ims]
H=max(i.height for i in ims); cols=3; rows=(len(ims)+2)//3
s=Image.new('RGB',(W*cols,H*rows))
for k,i in enumerate(ims): s.paste(i,((k%cols)*W,(k//cols)*H))
s.save(sys.argv[1],quality=85)
