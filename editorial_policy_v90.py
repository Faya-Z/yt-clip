"""Release-candidate caption calibration. V8.6 remains immutable for saved jobs."""
from difflib import SequenceMatcher
from editorial_policy_v86 import headline_checks as old_checks, improve_options as old_improve
from editorial_policy_v86 import STYLE_SAMPLE
from editorial_policy_v79 import censor
from caption_workflow_v49 import normal, has_emoji

# Only unequivocally usable options from the user's latest review.
POSITIVE=(
 ('Penalty shootout against Cole Palmer', 'Cole Palmer lost a penalty shootout to Speed 😭'),
 ('10–0 down before halftime', 'Speed’s opponent suggested ending the stream instead of the match 💀'),
 ('Missed chance followed by conceding', 'Speed went from almost scoring to losing 3–0 😭'),
 ('Missed chance followed by conceding', 'Speed went from screaming GO to screaming NO in one counterattack 😭'),
 ('Missed chance followed by conceding', "Speed's best chance turned into his opponent's third goal 💀"),
)
# User explicitly described these as merely alright, not strong references.
MARGINAL=("Speed lost 9–3 and took it out on his controller 💀", 'Speed is down 3–0 and wants witnesses 💀')
NEGATIVE=(
 'Speed celebrated beating Cole Palmer like he won the World Cup 😂',
 'The moment Speed realized he actually beat Cole Palmer 😭',
 'Cole Palmer really let Speed have bragging rights for life 💀',
 'A penalty shootout against Cole Palmer came down to THIS 😳',
 'Speed’s down 10–0 but apparently people from Ohio don’t quit 💀',
 'Speed is losing 10–0 and it’s only HALFTIME 😭',
 'Speed is defending his last win while losing 10–0 😂',
 'Speed was ready to quit until he remembered where he’s from 😭',
 'Speed went missing from his own facecam after conceding 😭',
 'Speed got humbled so badly he begged chat not to laugh 😭',
 "Speed warned him he hadn't done this in YEARS 😭",
 'The controller disconnected before Speed could calm down 💀',
 "Speed's opponent scored NINE and the controller paid for it 💀",
 "Speed just revealed he's producing a film with the Obamas 😭",
 'They thought Speed was making beats until the Obamas showed up 😭',
 "Barack and Michelle Obama are executive producers on Speed's film 🤯",
 'Speed really paused the trailer to flex the Obamas 😭',
 "Speed's friend was NOT ready for those executive producers 😭",
)
HEADLINES='''
V9 HEADLINE EDITORIAL DESK — applied only after a clip qualifies.
Write on-screen headlines for a broad TikTok entertainment audience, not viewer
comments, dry summaries or elaborate comedy writing. Find the real hook and
what makes it funny, outrageous, impressive or surprising. Choose the best
angle for THIS moment. Sarcastic praise, ironic understatement, playful roast,
reversal, absurd implication or a blunt sensational headline are useful tools,
not compulsory slots. When the situation invites sarcasm, make the irony clear
and specific: overconfidence versus the actual outcome, misplaced priorities,
or a surprising contrast. Do not force irony onto a sincere or sensitive beat.
For surprising news, look for the entertaining contrast or unexpected change
in status; five restatements of the announcement are not five angles. For a
funny loss, the score or immediate reversal may itself be the best headline.
If a direct headline already lands, don't bury it under a joke. If an angle is
weak, discard it and think differently; no forced puns, generic gaming metaphors,
random famous references, recycled punchlines, or tedious explanatory clauses.
Use the creator's actual actions and personality, never invented speech, facts,
plausible allegations or outcomes. Obviously comic exaggeration is fine when
clearly grounded. Do not mock vulnerable disclosures or protected traits.
Brainstorm 20–30 actual headline ideas in the existing pool; mentally group by
premise, vary the hook rather than swapping words. Shortlist exactly five strong
options from distinct angles or genuinely different framings. If the hook has
limited natural angles, prefer clean, truthful sensational framing over filler.
Use fitting emojis in at least three; censor strong profanity with an asterisk;
no hashtags. Nominate up to three competitive emoji-bearing reserves. Each
selection reason should identify the specific hook and why the headline works,
not merely say it is funny. Compare the five as a set, remove stale or forced
ideas, and rank by relevance, naturalness and immediate impact. The first
option should be the one you would actually post. Existing JSON contract; one
request. Samples below teach taste, not phrases or jokes to reuse.
'''+ '\nStyle samples (do not copy):\n'+'\n'.join('- '+x for x in (STYLE_SAMPLE[1],STYLE_SAMPLE[3],STYLE_SAMPLE[5],POSITIVE[0][1],POSITIVE[1][1],POSITIVE[3][1]))+'''
Calibration: direct Cole Palmer loss headline was approved; opponent suggesting
ending the stream instead of the match and the immediate scoring reversal were
approved. Generic controller jokes were merely alright. All five film-producer
announcement captions were too weak: use a more naturally sarcastic or
unexpected angle if supported, rather than restating the same credit. Do not
reuse any of those headlines or assume sarcasm is mandatory for other events.
'''

def headline_checks(options):
    flags=old_checks(options)
    refs={normal(censor(x)) for _,x in POSITIVE}|{normal(censor(x)) for x in NEGATIVE+MARGINAL}
    for i,x in enumerate(options):
        n=normal(censor(x))
        flag='copied_benchmark' if n in refs else 'near_benchmark' if len(n.split())>=6 and any(SequenceMatcher(None,n,r,autojunk=False).ratio()>=.9 for r in refs) else None
        if flag and dict(flag=flag,index=i) not in flags:flags.append(dict(flag=flag,index=i))
    return flags

def improve_options(pool,checked):
    # Retain V8.6 checks, then cover the new labelled examples. Only model-vetted
    # reserves may replace options; never silently invent a joke or alter old jobs.
    base=old_improve(pool,checked); options=list(base['captions'])
    reserves=pool.get('emoji_reserves',[])
    if not isinstance(reserves,list):reserves=[]
    for i in range(len(options)):
        if not any(f.get('index')==i and f['flag'] in ('copied_benchmark','near_benchmark') for f in headline_checks(options)):continue
        for row in reserves[:3]:
            if not isinstance(row,dict) or type(row.get('index')) is not int or not 0<=row['index']<len(pool['pool']) or not isinstance(row.get('reason'),str) or not row['reason'].strip():continue
            x=censor(pool['pool'][row['index']]);other=[v for j,v in enumerate(options) if i!=j]
            if not has_emoji(x) or normal(x) in {normal(v) for v in other} or headline_checks([x]):continue
            if any(f['flag']=='near_paraphrase' and f['pair'][-1]==len(other) for f in headline_checks(other+[x])):continue
            options[i]=x;break
    flags=headline_checks(options)
    if any(f['flag']=='copied_benchmark' for f in flags):raise ValueError('Copied benchmark headline')
    return dict(base,captions=options,flags=checked['flags']+flags)
