#!/bin/bash
# usage: renderall.sh TAG
cd "$(dirname "$0")"; TAG=$1; NF=$(python3 -c "import json;print(int(json.load(open('timeline.json'))['total']*30))"); H=$((NF/2))
rm -f chunk_a.mp4 chunk_b.mp4 render_$TAG.done
python3 render.py chunk 0 $H chunk_a.mp4 > log_a.txt 2>&1 &
python3 render.py chunk $H $NF chunk_b.mp4 > log_b.txt 2>&1 &
wait
printf "file 'chunk_a.mp4'\nfile 'chunk_b.mp4'\n" > concat.txt
ffmpeg -y -v error -f concat -safe 0 -i concat.txt -i mix.wav -map 0:v -map 1:a -c:v copy -c:a aac -b:a 192k -ar 48000 -shortest -movflags +faststart out_$TAG.mp4
echo done > render_$TAG.done
