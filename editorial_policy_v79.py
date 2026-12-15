"""Frozen V7.9 user calibration, applied to fresh requests only.

These are user preferences, not a classifier, verified facts, or claims of
performance. Preserve these strings for receipt recovery when revising policy.
"""
from __future__ import annotations
import re

APPROVED = (
    "Speed caught cheating on Ronaldo with Ronaldo 😭",
    "Speed has officially married Cristiano Ronaldo in China 😭",
    "Speed's athletic career officially ended in China 😭",
    "Speed just set the world record for the worst landing in human history 💀",
    "Speed reportedly banned from the Olympics after this performance 😭",
    "Speed has successfully invented a new way to break your own ankles 💀",
    "Speed's Olympic career lasted approximately 4 seconds 😭",
    "Speed proves why streamers shouldn't be considered athletes 💀",
    "Speed just discovered a new way to land without using his feet 😭",
    "Speed might genuinely be the worst athlete of our generation 💀",
    "Speed immediately regretted calling himself a professional athlete 😭",
    "Speed nearly fucked up his entire career with one jump 💀",
    "Speed's career-ending jump 😭",
)
REJECTED = (
    "Speed's obsession is getting out of hand 😭",
    "Speed is NOT beating the allegations 💀",
    "Ronaldo needs a restraining order atp 😭😭",
    "This might be the happiest day of his life 💀",
    "All that barking just to do this 😭",
    "And he thinks he's a professional athlete 💀",
    "Speed might actually be finished 😭😭",
    "Nah the confidence beforehand makes this 10x worse",
    "Bro finally met someone more unhinged than him 😭",
    "Speed can't handle his own energy 💀",
    "Nah who does this guy think he is 😭",
    "First time I've actually sided against Speed",
    "Speed reportedly offered £10 million to take this statue home 💀",
    "Speed has found a way to reproduce without a woman 💀",
    "Speed starts international conflict in under 30 seconds 😭",
    "Speed just met the final boss of unemployment 💀",
    "Speed has officially been declared a national threat 😭",
    "Speed accidentally starts World War 3 💀",
)
RATINGS = (
    ('Fake merchandise: fan gets fake shirt replaced and signed', 'Bad'),
    ('Ronaldo statue: Speed hugs the giant statue', 'Good'),
    ('Heavy water mug: struggles to lift and drink', 'Mid'),
    ('Table tennis: tries returning champion serves', 'Mid'),
    ('House invitation: conversation about undisclosed locations', 'Bad'),
    ('Fan employment: asks Speed to tell his boss not to fire him', 'Mid'),
    ('Failed landing: jumps over participant, painful landing and reaction', 'Good'),
    ('Jump competition: another participant clears boxes and backflips', 'Good'),
    ('Hot food: ignores warning then recoils', 'Bad'),
)

SELECTION = """
USER CALIBRATION — select EVENTS, not mere interactions. Only strong clips,
not mid clips. No desired clip count and no mandatory coverage of uneventful
parts of a stream. The uncaptioned footage must itself be entertaining.
High priorities: outrageous or controversial statements, heated arguments
and confrontations, impressive sporting achievements, fails and painful
reactions, chaotic crowds and public reactions. Selectively include awkward
or embarrassing situations, unusual encounters, wholesome/emotional big
moments and major milestones only when something memorable actually happens.
Ordinary fan interactions, routine conversations, and dialogue-only comedy
without a genuinely consequential or outrageous beat should normally be
rejected/deferred. A serious argument or outrageous statement need not involve
physical action. Being in a high-priority category is not sufficient: ordinary
sport, a routine painful reaction or cheering are not inherently strong.
Ask: what actually happens or changes, what is the distinctive payoff, and
would a stranger choose to watch this without knowing the streamer? If the
answer is only an unusual setting, a fan asking something, generic surprise,
or a witty hypothetical headline, it is not a strong event. Admit promising
uncertain visual leads only if there is a concrete cue worth checking. Do not
invent missing motion, speech or a reaction. Respect the current stage's
JSON contract and evidence limitations. Prioritise quality over marginal
resource savings; do not reject a strong long moment just to save seconds.
The following nine user ratings are CALIBRATION examples, not a lookup list
or a claim that every similar event must have the same outcome:
""" + '\n'.join(f'- {rating}: {event}' for event,rating in RATINGS) + """
The user said that weak clips often involve fan interaction with little
happening, whereas actual actions or big moments are more interesting. The
exact reason for every individual rating is unknown. Do not infer a category
ban from one example. Do not approve an event merely because it resembles a
Good example; verify the actual evidence. Mid is below the final threshold.
"""

HEADLINES = """
USER-APPROVED ON-SCREEN HEADLINE STYLE — this supersedes earlier caption
style guidance. These are permanent overlay headlines, NOT viewer comments,
post descriptions or summaries. Make the headline itself provoke a reaction:
laughter, disbelief, curiosity or playful disagreement. Use context-specific
sensational exaggeration, ragebait, provocative comparisons, clickbait,
recognisably absurd fictional conclusions, occasional unfiltered wording and
short punchy headlines. A comic premise must come from the actual action or
spoken context; obviously unserious exaggeration is allowed. Do not invent
literal source events, dialogue or identities, or present plausible harmful
false allegations as facts. Avoid arbitrary fictional details or generic fake
news that could fit any video. Do not imply verified viral performance.
These exact 13 user-selected examples are the POSITIVE creative benchmark;
learn their premise, rhythm and exaggeration rather than recycling them.
The first two refer to a statue hug; the remaining eleven to a failed landing.
""" + '\n'.join('- '+x for x in APPROVED) + """
These 18 examples were explicitly NOT selected. The first twelve sounded
like dry viewer comments; later ones were too arbitrary or generic for the
context. The argument example had no specific subject supplied, so don't
infer that all argument headlines are bad. NEGATIVE benchmark:
""" + '\n'.join('- '+x for x in REJECTED) + """
Generate a pool of 20–30 actual ideas AFTER approving the footage, then pick
exactly five genuinely competitive, distinct headlines, strongest first.
Different premises and angles, not five paraphrases. At least three of the
five must contain fitting emojis; emojis do not rescue dry wording. Censor
strong swear words with an asterisk (f*ck, f*cking, sh*t, etc.) in production;
the uncensored example above is preserved verbatim as calibration only.
Prefer readable headlines, usually 6–14 words and 1–3 balanced overlay lines,
not a rigid word limit. No hashtags or labels. Be specific to the actual clip;
a headline that works equally well for an unrelated clip is weak. Before
returning the SAME response, check every selected option against the approved
and rejected examples, factual/comedic distinction, variety and emoji count.
If a callback depends on something said earlier, ensure it is in the evidence.
Include up to three additional model-vetted emoji_reserves (index and reason)
from the same pool, distinct from selected, only when actually competitive.
These are a local fallback for an accidental exact rejected example or missed
emoji target, not a reason to select weaker headlines.
No extra generation request or claim of user approval.
"""

# Presentation only; narrowly scoped to common standalone swear-word families.
# No alteration of source transcripts, evidence, user custom text or old receipts.
_PROFANITY = re.compile(r"\b(?:fuck(?:s|ed|er|ers|ing)?|shit(?:s|ty|ting|ted)?|bitch(?:es|y)?|cunt(?:s)?)\b", re.IGNORECASE)

def censor(text: str) -> str:
    def replace(m):
        word=m.group();pos=2 if word.lower().startswith('shit') else 1
        return word[:pos]+'*'+word[pos+1:]
    return _PROFANITY.sub(replace,text)
