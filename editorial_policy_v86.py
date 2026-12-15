"""Context-sensitive editorial rules for fresh requests; legacy contracts stay frozen.
No fixed content mode, clip quota, or extra classification call. The evidence
must establish entertainment; the model's explanations are not user ratings.
"""
from editorial_policy_v79 import APPROVED, REJECTED, censor
from editorial_policy_v80 import LIVE_POSITIVE, LIVE_NEGATIVE

# Explicitly labelled in the user's V8.5.1 review. Never label captions for
# the two bad clips: the user did not rate them.
GAMING_POSITIVE = (
    ('Family-friendly GTA promise contradicted by a robbery montage', 'NickEh30 plays GTA like his parents left the house 😭'),
    ('Speed refuses to discuss Jupiter, then tells an absurd alien story', "Speed lasted 20 seconds keeping NASA's biggest secret 😭"),
)
GAMING_NEGATIVE = (
    'NickEh30 kept the language clean and absolutely nothing else 💀',
    'NickEh30 would rather rob a store than say a bad word 💀',
    'NickEh30 found a family friendly way to rob a store 💀',
    'NickEh30 forgot the NPCs have families too 💀',
    "Speed just explained why we haven't found aliens yet 💀",
    'First contact lasted exactly one bite 💀',
    "Speed just confirmed we're the villains in alien movies 💀",
    'Speed found extraterrestrial life and someone ate the evidence 💀',
    'Speed forgot the backflip button so he did it himself 😭',
    "Speed's most athletic play happened during the pause menu 💀",
    'Speed risked his neck before checking how much he won 😭',
    'Speed might be the only gamer who needs a spotter 😭',
    "Speed's victory emote comes with real fall damage 💀",
)
CONTEXT = """
V8.6 CONTEXT-AWARE ENTERTAINMENT (overrides any older content criteria):
Infer the activity locally for each event, not a fixed stream mode. A stream
can move between gameplay, IRL physical action, reactions, conversation,
collaboration and challenges. Judge significance relative to what is ordinary
in that activity and the intended broad entertainment audience. Distinguish
creator personality, the content type and the universal entertainment bar.
Infer personality and audience context only from supplied evidence; do not assume
every creator behaves like Speed. Apply local user-labelled examples to the
matching event/context, not as universal event bans or stock jokes.
* Gameplay: impressive skill or a game achievement requires an entertaining
  creator/player reaction. Routine crashes, gunfights, failures, progress,
  menus, shouting and rules talk are not entertaining by themselves. Prefer
  a surprising outcome paired with exceptional reaction, a genuinely funny
  interaction, betrayal, consequential failure or memorable escalation.
  The cause and payoff should be understandable without niche game knowledge.
* Funny/controversial dialogue: prefer accompanying visual entertainment;
  exceptionally funny, outrageous or surprising dialogue can stand alone.
  Ordinary commentary and generic arguments are not enough.
* IRL: retain the existing high bar for surprising physical action, genuine
  comedy, unusual interactions, striking milestones and meaningful reactions.
  A strong physical gag can work without speech; no gaming reaction rule for
  a real-world stunt just because it happens during a gaming stream.
* Reactions, challenges, collaborations and other formats: infer their normal
  baseline; require a distinctive, comprehensible payoff, not routine hype.
User-labelled calibration, limited to its own context: Halloween IRL 9/10
Excellent; preserve the successful selection and pacing. GTA: family-friendly
promise contradicted by a montage (Good), absurd Jupiter story (Good), actual
celebratory backflip (Good); red sports car airborne after collision (Bad),
SUV crash after a driving boast (Bad): nothing interesting happened in either
according to the user. Do not ban all game crashes or verbal stories; require
an exceptional entertainment beat in the actual evidence. No clip quota.
"""
DISCOVERY = """
In existing premise fields describe the segment activity, the unusual beat and
why it matters to a general viewer. In payoff_to_check distinguish supported
facts from what detailed footage must confirm. Do not add schema keys. Sparse
storyboards may miss the actual action; keep a lead only if a specific cue
(e.g. supported reaction, escalating exchange, salient before/after change or
corroborating replay spike) points to a distinct worthwhile payoff. Mere
uncertainty, loudness, or a routine action is not a lead. Never invent events.
"""
SCREENING = """
For footage admission use three editorial states within the existing schema:
- review, reason beginning 'Strong:': a specific supported entertainment beat.
- review, reason beginning 'Investigate:': a specific potentially strong beat
  with strong supporting cues but missing detail. State the cue, missing
  evidence and exact payoff to verify. Select these selectively, below stronger
  leads; a short evidence window with handles is sufficient when possible.
- defer, reason beginning 'Weak:': routine, unsupported or insufficiently
  promising; explain why. Do not equate a missing sampled frame with proof that
  a supported event is weak. No arbitrary admission quota or budget filling.
In adaptive screening reassess overlooked evidence, including promising leads
missed by sparse sampling, not just novel information from previous footage.
Keep the final entertainment bar unchanged. Return only the existing schema.
"""
FINAL = """
Before generating ANY headlines, test the event without a headline: would a
viewer unfamiliar with the stream actually want to watch the complete beat?
Confirm what happened, why it is unusual in its local context, the actual
payoff and (for gameplay achievements) the entertaining reaction. An event
can be visually clear but still boring; reject routine collisions even if
spectacular-looking, routine boasts, shouting and weak conversations. Use
insufficient_evidence when the important payoff cannot be established; do not
approve based on a hypothetical outcome or the headline's joke. A supported
exceptional dialogue beat can qualify despite limited visual action. Explain
these distinctions specifically in reason and event_anchor using the existing
contract. No invented continuous viewing/listening. Do not change the proven
opening and ending policy: keep the immediate meaningful reaction, continuous
20–100 seconds, no padding and no internal skips. Inspect 2–5 seconds of
worthwhile aftermath if the reaction is still ongoing. Preserve framing and
boundary_review requirements. No target count or forced rejection rate.
"""
# Show a deliberately small representative sample; the complete benchmark
# remains stored and is used by deterministic imitation checks, not repeated
# verbatim as generation instructions on every request.
STYLE_SAMPLE=(APPROVED[1],APPROVED[3],APPROVED[11],LIVE_POSITIVE[1][1],LIVE_POSITIVE[6][1],GAMING_POSITIVE[0][1],GAMING_POSITIVE[1][1])
HEADLINES = """
ON-SCREEN HEADLINES, not viewer comments or summaries. Write like a clipping
account: instantly understandable, natural, punchy, contextual clickbait or
playful ragebait; absurd exaggeration only when obviously comic. No invented
plausible allegations, fake quotes or outcomes. Use a sensational truthful
headline when no natural joke fits. Do not force a pun, gaming metaphor,
elaborate lore, random fake news or exaggerated comparison on every event.
First identify the real hook. Explore different angles on that hook (e.g.
reversal, surprising contrast, absurd implication, direct headline) only when
natural. Brainstorm 20–30 distinct actual ideas in the existing pool; if an
angle feels weak, abandon it, not five rewrites of it. Choose exactly five
competitive, genuinely different premises or framings, strongest first. A
simple headline is better than trying too hard. At least three fitting emoji
options; censor strong profanity with an asterisk; no hashtags. Nominate up to
three genuinely competitive additional emoji_reserves for local fallback.
Before returning, compare all five to the footage and to one another. Reject
irrelevant references, copied punchlines and name-swapped templates; a joke
must fit THIS event. Do not reuse benchmark wording, even for similar events.
The samples below illustrate rhythm and taste only; do not adapt their jokes
mechanically. Rank by naturalness, relevance and immediate entertainment, not
novelty or cleverness. One request, existing JSON contract.
"""+'\nStyle samples (never reuse):\n'+'\n'.join('- '+x for x in STYLE_SAMPLE)+"""
The user rejected all five backflip headlines: forcing button, pause-menu,
spotter, victory-emote and real fall-damage jokes onto a physical celebration
was not useful. Change the premise, or use a direct sensational headline.
"""


def headline_checks(options):
    """Conservative lexical diagnostics; not semantic/humour verification."""
    from caption_workflow_v49 import normal
    from difflib import SequenceMatcher
    examples=tuple(APPROVED)+tuple(x for _,x in LIVE_POSITIVE)+tuple(x for _,x in GAMING_POSITIVE)+tuple(REJECTED)+tuple(x for _,x in LIVE_NEGATIVE)+GAMING_NEGATIVE
    norms={normal(censor(x)) for x in examples}
    flags=[]
    for i,x in enumerate(options):
        n=normal(censor(x))
        if n in norms:flags.append(dict(flag='copied_benchmark',index=i));continue
        if len(n.split())>=6 and any(SequenceMatcher(None,n,k,autojunk=False).ratio()>=.9 for k in norms):flags.append(dict(flag='near_benchmark',index=i))
    for i,x in enumerate(options):
        n=normal(x)
        for j,y in enumerate(options[:i]):
            if SequenceMatcher(None,n,normal(y),autojunk=False).ratio()>=.85:flags.append(dict(flag='near_paraphrase',pair=[j,i]))
    return flags


def improve_options(pool,checked):
    """Prefer vetted reserves for exact copies and high lexical similarity.
    Unresolved exact copies are validation failures; near matches are advisory.
    """
    from caption_workflow_v49 import normal, has_emoji
    options=list(checked['captions'])
    seen={normal(x) for x in options}
    # Exact or high-confidence lexical echoes get first chance at a vetted
    # replacement. Near matches are never treated as proof of a bad joke.
    reserves=pool.get('emoji_reserves',[])
    if not isinstance(reserves,list):reserves=[]
    for flag in headline_checks(options):
        i=flag.get('index',flag.get('pair',[0,0])[-1])
        if flag not in headline_checks(options):continue
        for row in reserves[:3]:
            if not isinstance(row,dict) or type(row.get('index')) is not int or not 0<=row['index']<len(pool['pool']) or not isinstance(row.get('reason'),str) or not row['reason'].strip():continue
            x=censor(pool['pool'][row['index']]);n=normal(x)
            if n in seen or not has_emoji(x) or any(f['flag'] in ('copied_benchmark','near_benchmark') for f in headline_checks([x])):continue
            if any(f['flag']=='near_paraphrase' and f['pair'][-1]==4 for f in headline_checks([v for j,v in enumerate(options) if j!=i]+[x])):continue
            options[i]=x;seen.add(n);break
    flags=headline_checks(options)
    if any(f['flag']=='copied_benchmark' for f in flags):raise ValueError('Copied benchmark headline')
    return dict(checked,captions=options,flags=checked['flags']+flags)
