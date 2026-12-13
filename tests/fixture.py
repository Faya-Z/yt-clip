"""Reproducible signal test. Three moving passages and one unrelated loud tone."""

import subprocess as sp
import sys
from pathlib import Path


def generate(dest, duration=640, short=False):
    events = [18, 51, 90] if short else [86, 324, 590]
    noise = 35 if short else 190
    motion = "+".join(f"between(t,{t - 3},{t + 3})" for t in events)
    sound = f"if(between(t,{noise},{noise + 2}),0.90,if(between(t,{events[0] - 1},{events[0] + 2})+between(t,{events[2] - 1},{events[2] + 2}),0.20,0))"
    args = [
        "ffmpeg",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=0x162138:s=192x108:r=4:d={duration}[bg];testsrc2=s=192x108:r=4:d={duration}[pattern];[bg][pattern]overlay=enable='{motion}'",
        "-f",
        "lavfi",
        "-i",
        f"aevalsrc='{sound}*sin(2*PI*300*t)':s=16000:d={duration}",
        "-c:v",
        "libx264",
        "-threads",
        "2",
        "-g",
        "40",
        "-crf",
        "22",
        "-preset",
        "ultrafast",
        "-c:a",
        "aac",
        str(dest),
    ]
    sp.run(args, check=True)


if __name__ == "__main__":
    generate(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 640)
