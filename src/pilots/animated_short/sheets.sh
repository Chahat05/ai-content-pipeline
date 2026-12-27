#!/bin/bash
# usage: sheets.sh video.mp4 tag  -> qa/sheet_TAG.jpg (every 1 s), qa/first3a_TAG.jpg, qa/first3b_TAG.jpg (frame by frame 0-3 s)
V=$1; TAG=$2; mkdir -p qa
ffmpeg -y -v error -i $V -vf "fps=1,scale=216:384,tile=10x8" -frames:v 1 qa/sheet_$TAG.jpg
ffmpeg -y -v error -i $V -t 1.5 -vf "scale=180:320,tile=9x5" -frames:v 1 qa/first3a_$TAG.jpg
ffmpeg -y -v error -ss 1.5 -i $V -t 1.5 -vf "scale=180:320,tile=9x5" -frames:v 1 qa/first3b_$TAG.jpg
