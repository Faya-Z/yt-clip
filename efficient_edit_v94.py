"""Compact only the model-facing editing request. Keep original validation and receipts."""
import base64,hashlib,io,json
from PIL import Image,ImageDraw
import edit_job as edit

RULES="""
Judge the moment before the headline. Require a specific, surprising payoff that a stranger would enjoy without following the streamer. Infer what is unusual for this creator and activity from local evidence. Prioritise outrageous statements, real confrontations, feats, fails, physical comedy, chaotic crowds or memorable reactions. Awkward, emotional and milestone moments need a real turn. Ordinary encounters, generic arguments, routine hype and shouting are weak. Exceptional dialogue can stand alone. Gameplay skill needs an entertaining creator reaction. Prefer understandable betrayals, reversals and consequences over routine crashes or progress. For IRL stunts an exceptional action can stand alone. Explain the observable beat and why it clears that bar. No quota.
Calibration by context only. Good: Ronaldo statue hug, painful failed landing and reaction, box jump and backflip, Halloween IRL pacing, GTA family-friendly promise contradicted by montage, absurd Jupiter story, actual celebratory backflip. Mid (reject): heavy water mug, ordinary table tennis, fan employment request. Bad: fake merch replacement, house invitation conversation, predictable hot food recoil, airborne red car or SUV crash with no entertaining consequence. Judge new evidence independently.
Keep the shortest complete continuous cut. Inspect 2–5 seconds of aftermath if the reaction continues. Leave internal_skips empty. Preserve comedic pauses and meaningful stillness. Never use an automatic suggestion to override evidence.
Make 20 distinct single-line on-screen headline ideas (5–140 characters each). Rank exactly five genuinely different angles, best first, zero-based indices. At least three with fitting emojis. Up to three extra emoji reserves. Briefly explain each specific hook. Prefer instant, natural TikTok phrasing with clear context. Use the direct score, surprising reversal, ironic praise, playful roast or obviously absurd exaggeration when supported. Avoid viewer comments, recaps, stock gaming jokes, forced references, word swaps and five versions of one announcement. No invented speech, plausible false allegations, invented outcomes, mockery of sensitive disclosures or protected traits. Mask strong profanity with an asterisk. No hashtags.
Taste examples only, never copy: Speed just set the world record for the worst landing in human history 💀 / Speed went from Spider-Man to a stranded house cat 😭 / NickEh30 plays GTA like his parents left the house 😭 / Cole Palmer lost a penalty shootout to Speed 😭 / Speed’s opponent suggested ending the stream instead of the match 💀 / Speed went from screaming GO to screaming NO in one counterattack 😭. Generic controller jokes and bland film producer announcements underperformed.
Frames are [id,absolute seconds] in sheet order. Line arrays are [id,start,end,exact text] on independent tracks. Use the same IDs for evidence and translation. Keep explanations brief and concrete.
"""

def instructions(prompt):
    base=edit.V90_TRANSLATION_PROMPT
    if not prompt.startswith(base):return prompt
    # Retain the original schema, translation, post, grouping and frozen vault suffix.
    return base[:base.index('USER CALIBRATION')]+RULES+base[base.index('OPTIONAL POST DESCRIPTION:'):]+prompt[len(base):]

def text_part(doc):
    return dict(type='input_text',text=json.dumps(doc,ensure_ascii=False,separators=(',',':')))

def section(e,images):
    frames=e['frames']
    if not frames or len(images)!=(len(frames)+19)//20 or len(images)!=len(e['images']):return None
    if any(set(f)!={'id','file','time','tile'} or f['id']!=i or f['tile']!=i%20 or f['file']!=e['images'][i//20] for i,f in enumerate(frames)):return None
    # Keep a larger thumbnail within each proposed interval and its immediate handles.
    def important(t):
        return any(c.get('start',t)-3<=t<=c.get('end',t)+5 for c in e['items'])
    compact=dict(e,frames=[[f['id'],f['time']] for f in frames])
    del compact['images']
    if 'tracks' in e:
        compact['tracks']={}
        for name,track in e['tracks'].items():
            if any(set(r)!={'id','start','end','text'} for r in track['lines']):return None
            compact['tracks'][name]=dict(track,lines=[[r['id'],r['start'],r['end'],r['text']] for r in track['lines']])
    result=[text_part(compact)]
    before=after=0
    for n,part in enumerate(images):
        refs=frames[n*20:n*20+20]
        cols=min(4,len(refs));rows=(len(refs)+cols-1)//cols
        if part['type']!='input_image' or not part['image_url'].startswith('data:image/jpeg;base64,'):return None
        data=base64.b64decode(part['image_url'].split(',',1)[1],validate=True)
        with Image.open(io.BytesIO(data)) as src:
            if src.size!=(320*cols,204*rows):return None
            before+=src.width*src.height
            # Preserve every 1 Hz sample, including quiet setup and trailing reaction.
            heights=[135 if any(important(r['time']) for r in refs[i:i+cols]) else 108 for i in range(0,len(refs),cols)]
            width=240 if max(heights)==135 else 192
            out=Image.new('RGB',(width*cols,sum(heights)+22*rows),(22,22,22))
            draw=ImageDraw.Draw(out)
            for j,f in enumerate(refs):
                col,row=j%cols,j//cols
                x,y=col*320,row*204
                tile=src.crop((x,y,x+320,y+180))
                h=heights[row];w=h*16//9
                left=col*width+(width-w)//2
                top=sum(heights[:row])+22*row
                out.paste(tile.resize((w,h),Image.Resampling.LANCZOS),(left,top))
                draw.text((left+3,top+h+3),f"frame {f['id']:03} | ~{f['time']:.2f}s",fill='white')
            after+=out.width*out.height
            buf=io.BytesIO();out.save(buf,format='JPEG',quality=90)
            result.append(dict(type='input_image',image_url='data:image/jpeg;base64,'+base64.b64encode(buf.getvalue()).decode()))
    return result,before,after

def pack(parts,prompt):
    shorter=instructions(prompt)
    if shorter==prompt:return parts,prompt,None
    identity=json.loads(parts[0]['text'])
    # Tie compact receipts to full source evidence even if two resizes look identical.
    identity['source_sha256']=hashlib.sha256(json.dumps(parts,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    output=[text_part(identity)]
    start=1;before=after=count=0
    while start<len(parts):
        if parts[start]['type']!='input_text':return parts,prompt,None
        e=json.loads(parts[start]['text'])
        end=start+1+len(e['images'])
        packed=section(e,parts[start+1:end])
        if packed is None:return parts,prompt,None
        block,old,new=packed
        before+=old;after+=new;count+=len(e['frames'])
        output.extend(block);start=end
    def size(rows,rules):
        return len(rules.encode())+sum(len(r['text'].encode()) for r in rows if r['type']=='input_text')
    if not count or sum(len(r.get('image_url','')) for r in output)>sum(len(r.get('image_url','')) for r in parts):return parts,prompt,None
    return output,shorter,(count,size(parts,prompt),size(output,shorter),before,after)

class EditingRequest:
    def __init__(self,budget):self.budget=budget
    @property
    def recoverable(self):return self.budget.recoverable
    def has_pending(self,model,parts,prompt):
        if not self.recoverable:return False
        if self.budget.has_pending(model,parts,prompt):return True
        compact,rules,stats=pack(parts,prompt)
        return bool(stats and self.budget.has_pending(model,compact,rules))
    def editorial(self,session,model,parts,prompt,commit):
        if self.recoverable and self.budget.has_pending(model,parts,prompt):
            return self.budget.editorial(session,model,parts,prompt,commit)
        compact,rules,stats=pack(parts,prompt)
        if stats and not self.recoverable:
            n,a,b,x,y=stats
            print(f'Editing input · kept {n}/{n} frames · text {a:,} -> {b:,} bytes · sheets {x:,} -> {y:,} pixels',flush=True)
        return self.budget.editorial(session,model,compact,rules,commit)
