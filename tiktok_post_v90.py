"""Local TikTok post text and relevance-first hashtag selection.
No account access, posting, additional AI requests, or clip data sent to a provider.
The optional live ranking is a public third-party chart, not TikTok analytics.
"""
from __future__ import annotations
import json, re, threading, time, urllib.request, urllib.error, urllib.parse, urllib.robotparser
from pathlib import Path
from streamcut_styles import PROFILES
from html.parser import HTMLParser

ORIGIN='https://www.gettktrends.com'
CHART=ORIGIN+'/tiktok-hashtags'
AGENT='StreamCutTrendReader/1.0'
INTERVAL=24*3600
MAX_AGE=14*86400
TAG=re.compile(r'[a-z0-9_]{1,48}\Z')
# Observed on public clip listings and the cross-country chart, 2026-12-16.
# These are usage signals, not verified causal performance or an exhaustive chart.
SEED={'gta6':19,'gta':43,'gameplay':58,'ronaldo':60,'humor':92,'funnyvideos':26,
      'clips':230,'gta6clips':237,'gamingvideos':249,'gta5':250,'fortnite':284,
      'gamingcommunity':312,'sports':324,'entertainment':331,'reaction':470}
CREATORS=(('ishowspeed',r'\bishowspeed\b|\bi\s*show\s*speed\b'),
          ('nickeh30',r'\bnick\s*eh\s*30\b'),('kaicenat',r'\bkai\s*cenat\b'),
          ('jynxzi',r'\bjynxzi\b'),('fanum',r'\bfanum\b(?!\s+tax\b)'),('xqc',r'\bxqc(?:ow)?\b'),
          ('caseoh',r'\bcaseoh\b'),('adinross',r'\badin\s+ross\b'),
          ('colepalmer',r'\bcole\s+palmer\b'),('ronaldo',r'\b(?:cristiano\s+)?ronaldo\b'),
          ('mrbeast',r'\bmr\s*beast\b'))
TOPICS=(('gta6',r'\b(?:gta|grand theft auto)\s*(?:6|vi)\b'),
        ('gta5',r'\b(?:gta|grand theft auto)\s*(?:5|v)\b'),
        ('gta',r'\b(?:gta|grand theft auto)\b'),('fortnite',r'\bfortnite\b'),
        ('roblox',r'\broblox\b'),('minecraft',r'\bminecraft\b'),
        ('eafc',r'\b(?:ea sports fc|ea fc|eafc|fc\s*2[0-9]|fifa)\b'),
        ('football',r'\b(?:football|soccer|penalty shootout|cole palmer|ronaldo|halftime|counterattack|goal replay|match facts)\b'),
        ('basketball',r'\bbasketball\b'),('boxing',r'\bboxing\b'),
        ('spiderman',r'\bspider[- ]?man\b|\bmiles morales\b'),('halloween',r'\bhalloween\b'),('reaction',r'\b(?:reacts?|reaction)\b'),
        ('china',r'\bchina\b'),('japan',r'\bjapan\b'),('rainbowsixsiege',r'\b(?:rainbow six siege|r6siege|r6s)\b'),
        ('backflip',r'\bbackflips?\b'),('challenge',r'\bchallenge\b'))
GAMING=re.compile(r'\b(?:gaming|gameplay|video game|controller|playstation|xbox|gta\d*|fortnite|roblox|minecraft|eafc|fifa|ea sports fc|fc\s*2[0-9])\b',re.I)
SENSITIVE=re.compile(r'\b(?:self[- ]harm|suicid\w*|death|died|grief|bereavement|heartbreaking|trauma|serious injury|abuse|cancer)\b',re.I)
FUN=re.compile(r'\b(?:funny|hilarious|joke|laugh\w*|fails?|failed|embarrass\w*|ridiculous|prank|absurd)\b',re.I)

class ChartParser(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.tag=None;self.text=[];self.ranks={}
    def handle_starttag(self,tag,attrs):
        if tag!='a':return
        href=dict(attrs).get('href') or '';u=urllib.parse.urlsplit(href)
        m=re.fullmatch(r'/tiktok-hashtag/([a-zA-Z0-9_]{1,48})/?',u.path)
        self.tag=m.group(1).lower() if m and (not u.netloc or u.netloc in ('www.gettktrends.com','gettktrends.com')) else None
        self.text=[]
    def handle_data(self,data):
        if self.tag:self.text.append(data)
    def handle_endtag(self,tag):
        if tag=='a' and self.tag:
            if re.search(r'#'+re.escape(self.tag)+r'(?![a-z0-9_])',''.join(self.text),re.I):
                self.ranks.setdefault(self.tag,len(self.ranks)+1)
            self.tag=None;self.text=[]

def parse_chart(html):
    p=ChartParser();p.feed(html)
    if len(p.ranks)<20:raise ValueError('Public chart unavailable or layout changed')
    return p.ranks

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def public_read(url,limit):
    # No cookies, auth headers, private endpoints, or challenge bypass. Refuse redirects.
    req=urllib.request.Request(url,headers={'User-Agent':AGENT,'Accept':'text/html,text/plain'})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=5) as response:
        body=response.read(limit+1)
    if len(body)>limit:raise ValueError('Public chart response too large')
    return body.decode('utf-8','replace')

def fetch_chart():
    robots=urllib.robotparser.RobotFileParser();robots.set_url(ORIGIN+'/robots.txt')
    try:robots.parse(public_read(ORIGIN+'/robots.txt',128*1024).splitlines())
    except urllib.error.HTTPError as exc:
        if exc.code!=404:raise
        robots.parse(['User-agent: *','Disallow:'])
    if not robots.can_fetch(AGENT,CHART):raise ValueError('Trend chart does not allow automated access')
    return parse_chart(public_read(CHART,2*1024*1024))

class Trends:
    def __init__(self,root,enabled=False):
        self.path=Path(root)/'Web_Runtime/tiktok_trends.json';self.enabled=enabled;self.lock=threading.Lock();self.busy=False
        self.data={}
        try:
            if self.path.stat().st_size<=128*1024:
                data=json.loads(self.path.read_text('utf-8'));r=data.get('ranks',{})
                if isinstance(data,dict) and isinstance(r,dict) and all(isinstance(k,str) and TAG.fullmatch(k) and type(v) is int and 0<v<=10000 for k,v in r.items()) and all(type(data.get(k,0)) in (int,float) and 0<=data.get(k,0)<=time.time()+3600 for k in ('checked','attempted')):self.data=data
        except (OSError,ValueError,TypeError,AttributeError):pass
    def snapshot(self):
        with self.lock:
            checked=self.data.get('checked',0);ranks=self.data.get('ranks',{})
            if ranks and 0<=time.time()-checked<=MAX_AGE:return dict(ranks), 'Public chart · '+time.strftime('%d %b %Y',time.gmtime(checked))
            return (dict(SEED) if time.time()<1797379200+MAX_AGE else {}), 'Researched baseline · 16 Dec 2026'
    def kick(self):
        if not self.enabled:return
        with self.lock:
            if self.busy or time.time()-self.data.get('attempted',0)<INTERVAL:return
            self.busy=True;self.data['attempted']=time.time()
        threading.Thread(target=self._refresh,name='streamcut-public-trends',daemon=True).start()
    def _refresh(self):
        try:
            ranks=fetch_chart()
            with self.lock:self.data.update(ranks=ranks,checked=time.time())
        except (OSError,ValueError,TimeoutError):pass
        finally:
            with self.lock:
                try:
                    self.path.parent.mkdir(parents=True,exist_ok=True)
                    temp=self.path.with_suffix('.tmp');temp.write_text(json.dumps(self.data),encoding='utf-8');temp.replace(self.path)
                except OSError:pass
                self.busy=False

def post_tags(clip,ranks):
    title=str(clip.get('title') or '')[:500]
    context=' '.join([title]+[str(clip.get(k) or '')[:500] for k in ('event_anchor',)]);low=context.lower()
    captions=clip.get('captions') or []
    head=' '.join(str(x)[:240] for x in captions[:5]) if isinstance(captions,list) else ''
    tags=[]
    def add(tag):
        if tag not in tags and len(tags)<5:tags.append(tag)
    # "Speed" alone can be a noun. Require name-like usage in the factual title
    # plus an independent headline reference, or an explicit creator name.
    speed=bool(re.search(CREATORS[0][1],context,re.I) or (re.search(r'\bSpeed\b',title) and (re.search(r'\bSpeed\b',head) or re.search(r"\bSpeed(?:[’']s| (?:reacts?|says|asks?|repeatedly|tells?|declares|covers|shows|clarifies|announces|plays|attempts?|claims|reads|misses|beats|discovers|considers|addresses|breaks|unmasks))\b",context)) and not re.search(r'\b(?:speed test|speed limit|internet speed|wind speed)\b',low)))
    if speed:add('ishowspeed')
    variants=['ishowspeedclips','ishowspeedclipz','speedclips','ishowspeedlive']
    for tag,pattern in CREATORS[1:]:
        if re.search(pattern,context,re.I):add(tag)
    specific=[]
    for tag,pattern in TOPICS:
        if re.search(pattern,context,re.I):specific.append(tag)
    if 'gta6' in specific or 'gta5' in specific:specific=[t for t in specific if t!='gta']
    specific.sort(key=lambda tag:ranks.get(tag,10001))
    for tag in specific[:2]:add(tag)
    if speed and not any(t in PROFILES and t!='ishowspeed' for t in tags):
        add(min(variants,key=lambda x:ranks.get(x,10001+variants.index(x))))
    gaming=bool(GAMING.search(context) or 'rainbowsixsiege' in specific)
    if gaming:
        pool=['gaming','gamingclips','gameplay','gamingvideos']
        add(min(pool,key=lambda x:ranks.get(x,10001+pool.index(x))))
    if not SENSITIVE.search(context) and FUN.search(context):
        pool=['funny','funnyvideos','humor'];add(min(pool,key=lambda x:ranks.get(x,10001+pool.index(x))))
    add('clips')
    if len(tags)<3:add('streamer') if speed or any(t in tags for t in PROFILES or t in ('nickeh30','adinross')) else None
    return ['#'+t for t in tags]


def clean_description(value):
    """Optional output: a bad description must never invalidate a good clip."""
    if not isinstance(value,str) or not 5<=len(value.strip())<=140 or any(ord(c)<32 for c in value) or re.search(r'[#@]|https?://|www\.',value,re.I):return None
    from editorial_policy_v79 import censor
    return censor(' '.join(value.split()))
