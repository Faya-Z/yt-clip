"""Local editorial hints. No creator identity or clipping rights inferred."""
import re

PROFILES = {
    'ishowspeed': ('IShowSpeed', 'physical commitment and the immediate reaction'),
    'kaicenat': ('Kai Cenat', 'the guest exchange and room reaction'),
    'caseoh': ('CaseOh', 'the trigger and deadpan comeback'),
    'jynxzi': ('Jynxzi', 'the decisive play and vocal reaction'),
    'fanum': ('Fanum', 'who initiated the joke and who answered'),
    'xqc': ('xQc', 'the key line before the rapid response'),
}
# Prefer a specific emotional or narrative cue over a generic activity.
STYLES = (
    ('Sincere moments', r'tearful|heartfelt|reunion|surprises? (?:a |his |her )?fan|grief|tribute|wholesome', 'keep the pause after the reveal', 'steady'),
    ('Comic reversal', r'backfires?|instantly regrets?|fails?|failed|falls?|trips|misses|slips|celebrates too soon', 'show the expectation before the failure', 'impact'),
    ('Game stakes', r'clutch|ranked|overtime|match point|final round|fortnite|rainbow six|gta[56]?|minecraft|roblox', 'establish stakes before the result', 'context'),
    ('Physical challenges', r'sprint(?:s|ing)?|jumps?|landing|race|push[- ]?ups?|dunks?|backflip|penalty kick', 'keep takeoff, landing and response', 'impact'),
    ('Group exchanges', r'crowd|group|guests|everyone|teammates|chant(?:s|ing)?', 'preserve the handoff between speakers', 'context'),
    ('Character comedy', r'impersonat(?:es|ion|ing)|impression|skit|roleplay|pretends?', 'let the character break land', 'context'),
    ('Dialogue and reactions', r'asks?|answers?|replies|reacts?|argues?|responds?', 'retain the line that caused the reaction', 'context'),
)
PALETTES = {'steady': {'FFDF00'}, 'impact': {'FFDF00','FF6262','79F04F'},
            'context': {'FFDF00','FF6262','79F04F','62C6FF'}}


def select(clip):
    text = ' '.join(str(clip.get(k) or '')[:500] for k in ('title', 'event_anchor'))
    for name, pattern, _, palette in STYLES:
        if re.search(r'\b(?:' + pattern + r')\b', text, re.I):
            return name, palette
    return None, 'context'


def guide():
    return ('\nFor each moment independently, only when supported by evidence. '
            'Never assume identity or eligibility. Keep continuous cuts and existing constraints. '
            'For mixed creators use the exchange itself. Possible focal points: '
            + '; '.join(name + ': ' + hint for name, hint in PROFILES.values())
            + '. Anchor payoff to the actual reveal, never an estimated future reaction. '
            'If a visible reaction follows, describe it in the event anchor and keep enough of it to land. '
            'Do not extend weak footage or force an opener. Timing by event: ' + '; '.join(name + ': ' + hint for name, _, hint, _ in STYLES)
            + '.\n')


def apply_palette(data, palette):
    if not data or not palette or palette == 'context':
        return data
    allowed = PALETTES[palette]
    return dict(data, cues=[dict(c, colour=c['colour'] if c.get('colour') in allowed else 'FFDF00')
                            for c in data['cues']])
