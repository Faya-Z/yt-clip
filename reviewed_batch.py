"""StreamCut reviewed-batch bridge, offline. Never downloads or publishes.

Input: collector footage ZIP + editorial decisions. Output: verified previews,
caption choices, absolute source times, and a separate plan for future source retrieval.
A positive moment rating is NOT approval of the revised edit or final captions.
"""
from __future__ import annotations
import argparse, hashlib, json, math, os, re, shutil, subprocess, tempfile, zipfile
from pathlib import Path
import edit_ranges_v80 as ranges80

MAX_ARCHIVE = 512 * 1024**2
ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
CLIP = re.compile(r"^c[0-9]{3,6}$")
SECTION = re.compile(r"^section_[0-9]{2,6}$")

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()

def finite(x):
    if type(x) not in (int,float) or not math.isfinite(x): raise ValueError("Invalid time")
    return float(x)

def write(path,obj):
    path.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+"\n",encoding="utf8")

def inspect(z, decisions):
    infos=z.infolist()
    if len(infos)>256 or sum(i.file_size for i in infos)>MAX_ARCHIVE: raise ValueError("Archive exceeds limits")
    if len({i.filename for i in infos})!=len(infos): raise ValueError("Duplicate archive names")
    names=set(z.namelist())
    if "footage.json" not in names or z.getinfo("footage.json").file_size>2*1024**2: raise ValueError("Missing or oversized footage report")
    report=json.loads(z.read("footage.json"))
    vid=report.get("video_id","")
    if not ID.fullmatch(vid) or decisions.get("video_id")!=vid: raise ValueError("Replay mismatch")
    if decisions.get("schema")!=1 or report.get("schema")!=1: raise ValueError("Unsupported schema")
    plan=report.get("plan_sha256")
    if not isinstance(plan,str) or not re.fullmatch(r"[a-f0-9]{64}",plan) or decisions.get("plan_sha256")!=plan: raise ValueError("Plan mismatch")
    duration=finite(report["duration"])
    known={}
    used_sections=set()
    for s in report["sections"]:
        name=s["name"]
        if not SECTION.fullmatch(name) or name in used_sections or name+".mp4" not in names: raise ValueError("Invalid section")
        used_sections.add(name)
        a,b=finite(s["source_start"]),finite(s["source_end"])
        if not 0<=a<b<=duration or abs((b-a)-finite(s["duration"]))>0.15: raise ValueError("Invalid section coverage")
        if type(s.get("bytes")) is not int or s["bytes"]!=z.getinfo(name+".mp4").file_size or not re.fullmatch(r"[a-f0-9]{64}",s.get("sha256","")): raise ValueError("Invalid section integrity record")
        for c in s["clips"]:
            cid=c["clip_id"]
            if not CLIP.fullmatch(cid) or cid in known: raise ValueError("Duplicate or invalid clip")
            if not a<=finite(c["start"])<finite(c["end"])<=b: raise ValueError("Clip outside section")
            known[cid]=s
    chosen=[]
    seen=set()
    for c in decisions["cuts"]:
        cid=c["clip_id"]
        if cid not in known or cid in seen: raise ValueError("Unknown or duplicate decision")
        seen.add(cid)
        s=known[cid]
        a,b=finite(c["start"]),finite(c["end"])
        if not s["source_start"]<=a<b<=s["source_end"] or not 1<=b-a<=100: raise ValueError("Cut outside source or duration limits")
        if c.get('editorial_version') in ('v80','v84','v86','v90'):
            ranges80.valid_ms([dict(start_ms=round(finite(x['start'])*1000),end_ms=round(finite(x['end'])*1000)) for x in c.get('internal_skips',[])],round(a*1000),round(b*1000),minimum=20000)
        if c.get("moment_rating") not in ("good","very good","approved"): raise ValueError("Positive moment decision required")
        if c.get("edit_approval") not in ("pending","approved") or c.get("caption_approval") not in ("pending","approved"): raise ValueError("Invalid approval status")
        captions=c["captions"]
        if not isinstance(captions,list) or len(captions)!=5 or any(not isinstance(t,str) or not t.strip() or len(t)>140 or "\n" in t for t in captions) or len({t.casefold().strip() for t in captions})!=5: raise ValueError("Five unique captions required")
        chosen.append((c,s))
    for r in decisions.get("rejected",[]):
        cid=r["clip_id"]
        if cid not in known or cid in seen: raise ValueError("Unknown or conflicting rejected decision")
        seen.add(cid)
    return report,chosen

def probe(path):
    result=subprocess.run(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(path)],capture_output=True,check=True,timeout=30)
    data=json.loads(result.stdout)
    video=next(s for s in data["streams"] if s["codec_type"]=="video")
    return dict(duration=float(data["format"]["duration"]),width=video["width"],height=video["height"],audio=any(s["codec_type"]=="audio" for s in data["streams"]))

def prepare(archive, decisions, dest):
    archive, dest=Path(archive),Path(dest)
    if dest.exists(): raise FileExistsError("Choose a new output folder; existing results are preserved.")
    dest.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        report,chosen=inspect(z,decisions)
        with tempfile.TemporaryDirectory(prefix=".streamcut-",dir=dest.parent) as tmp:
            work=Path(tmp); stage=work/"batch"; stage.mkdir()
            sources={}
            clips=[]
            for c,s in chosen:
                name=s["name"]
                if name not in sources:
                    src=work/(name+".mp4")
                    with z.open(name+".mp4") as f,src.open("wb") as g: shutil.copyfileobj(f,g)
                    if sha(src)!=s["sha256"]: raise ValueError("Source checksum mismatch")
                    pr=probe(src)
                    if abs(pr["duration"]-s["duration"])>.25 or pr["audio"]!=s["audio"] or (pr["width"],pr["height"])!=(s["width"],s["height"]): raise ValueError("Source media mismatch")
                    sources[name]=src
                src=sources[name]
                a,b=c["start"],c["end"]
                path=stage/(c["clip_id"]+".mp4")
                subprocess.run(["ffmpeg","-nostdin","-v","error","-ss",f"{a-s['source_start']:.3f}","-i",str(src),"-t",f"{b-a:.3f}","-map","0:v:0","-map","0:a:0?","-c:v","libx264","-threads","2","-preset","veryfast","-crf","19","-pix_fmt","yuv420p","-c:a","aac","-b:a","128k","-movflags","+faststart",str(path)],check=True,timeout=180)
                pr=probe(path)
                if abs(pr["duration"]-(b-a))>.2 or pr["audio"]!=s["audio"]: raise ValueError("Rendered media mismatch")
                clips.append(dict(**c,file=path.name,sha256=sha(path),bytes=path.stat().st_size,media=pr,source_section=name,source_sha256=s["sha256"],local_start=round(a-s["source_start"],3),local_end=round(b-s["source_start"],3),quality="research_preview"))
            write(stage/"manifest.json",dict(schema=1,video_id=report["video_id"],plan_sha256=report["plan_sha256"],source_duration=report["duration"],clips=clips,rejected=decisions.get("rejected",[]),publication_ready=False))
            write(stage/"Future_Source_Plan.json",dict(schema=1,video_id=report["video_id"],duration=report["duration"],language="",items=[dict(clip_id=c["clip_id"],start=c["start"],end=c["end"]) for c,s in chosen]))
            # Staging and destination are on the same filesystem.
            os.rename(stage,dest)
    return dest/"manifest.json"

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("footage",type=Path);p.add_argument("decisions",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args()
    print(prepare(a.footage,json.loads(a.decisions.read_text("utf-8-sig")),a.output))
