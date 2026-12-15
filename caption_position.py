"""Conservative static caption placement for full-scene fit.
Sample actual selected footage, never claim face tracking or guaranteed avoidance.
The chosen placement is persisted so preview and HD use the same geometry.
"""
import subprocess,tempfile
from pathlib import Path
from PIL import Image,ImageFilter,ImageStat
from Collector_V4.framing_v65 import overlay_image

FIT='scale=360:640:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=360:640:(ow-iw)/2:(oh-ih)/2:black,setsar=1'

def choose(source,start,duration,text,size,boxed,*,subtitles=False):
    if not text or subtitles:return 'top'
    with tempfile.TemporaryDirectory(prefix='streamcut-position-') as d:
        root=Path(d);boxes={}
        for place in ('top','bottom'):
            f=root/(place+'.png');overlay_image(f,text,place,size,360,640,review_style=True,boxed=boxed)
            with Image.open(f) as im:boxes[place]=im.getbbox()
        scores={p:[] for p in boxes}
        # Five evenly distributed interior frames, avoiding the EOF boundary.
        for i,frac in enumerate((.06,.25,.5,.75,.94)):
            frame=root/f'{i}.png'
            subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-threads','2','-ss',f'{start+frac*duration:.3f}','-i',str(Path(source).resolve()),'-frames:v','1','-vf',FIT,'-filter_threads','2','-threads','1',str(frame)],check=True,timeout=20)
            with Image.open(frame) as im:
                gray=im.convert('L')
                for p,box in boxes.items():
                    region=gray.crop(box);stats=ImageStat.Stat(region)
                    # Texture + brightness discourage covering occupied picture areas.
                    edges=region.filter(ImageFilter.FIND_EDGES)
                    scores[p].append(stats.stddev[0]+.25*stats.mean[0]+ImageStat.Stat(edges).mean[0])
        def score(p):return .65*max(scores[p])+.35*sum(scores[p])/len(scores[p])
        return 'bottom' if score('bottom')+8<score('top') else 'top'
