"""Local styling for already selected clips. Never included in analysis prompts.

A review stores a resolved style ID. It never refers back to mutable preferences.
'classic' is the unmodified V3 renderer and keeps the original cache identity.
"""
from __future__ import annotations

from functools import lru_cache
import json
import os
from pathlib import Path
import re

from PIL import ImageFont
from Collector_V4 import framing_v65 as framing
import streamcut_styles as context

CLASSIC = 'classic'
WHITE = 'clean.tahoma.white'
GOLD = 'speech.calibri.gold'

# File names and ASS family names are fixed here, never taken from source text,
# browser values or user notes. Only fonts present on the PC are used.
FONTS = {
    'tahoma': ('Tahoma', 'tahomabd.ttf'),
    'calibri': ('Calibri', 'calibrib.ttf'),
    'arial': ('Arial', 'arialbd.ttf'),
    'arialblack': ('Arial Black', 'ariblk.ttf'),
    'impact': ('Impact', 'impact.ttf'),
    'segoe': ('Segoe UI', 'segoeuib.ttf'),
    'verdana': ('Verdana', 'verdanab.ttf'),
    'trebuchet': ('Trebuchet MS', 'trebucbd.ttf'),
    'georgia': ('Georgia', 'georgiab.ttf'),
    'cambria': ('Cambria', 'cambriab.ttf'),
    'consolas': ('Consolas', 'consolab.ttf'),
    'corbel': ('Corbel', 'corbelb.ttf'),
    'candara': ('Candara', 'candarab.ttf'),
    'century': ('Century Gothic', 'gothicb.ttf'),
    'aptos': ('Aptos', 'aptos-bold.ttf'),
    'bahnschrift': ('Bahnschrift', 'bahnschrift.ttf'),
}
COLOURS = {
    'white': 'FFFFFF', 'gold': 'FFD450', 'yellow': 'FFDF00', 'sky': '62C6FF',
    'green': '79F04F', 'red': 'FF6262', 'mint': '69F5CC', 'pink': 'FF98C8',
}
# Phrase length and minimum display time. A short cue stays intact when
# splitting it would make a word group flash by too quickly.
MODES = {
    'clean': ('Clean', 4, 330, False),
    'speech': ('Speech-led', 3, 270, False),
    'punch': ('Emphasis', 3, 290, True),
}
BRANCHES = {
    'Physical challenges': (CLASSIC, 'Keep the takeoff, landing and immediate response together.'),
    'Character comedy': (GOLD, 'Keep the character break and its setup in the same beat.'),
    'Game stakes': (CLASSIC, 'Keep the score or decisive play readable before the reaction.'),
    'Comic reversal': (CLASSIC, 'Keep the expectation before the reversal. Avoid spoiling the payoff.'),
    'Dialogue and reactions': (GOLD, 'Keep the line that caused the response.'),
    'Group exchanges': (WHITE, 'Keep the speaker handoff and group response visible.'),
    'Sincere moments': (WHITE, 'Leave room for the pause after the reveal.'),
    'General': (CLASSIC, 'Keep the complete action and its response.'),
}


def split(look):
    if not isinstance(look, str) or len(look) > 64:
        raise ValueError('Invalid editing style')
    parts = look.split('.')
    if (len(parts) != 3 or parts[0] not in MODES or parts[1] not in FONTS
            or parts[2] not in COLOURS):
        raise ValueError('Invalid editing style')
    return tuple(parts)


def validate(look):
    if look != CLASSIC:
        split(look)
    return look


@lru_cache(maxsize=32)
def font(key):
    family, filename = FONTS[key]
    search = [Path(os.environ.get('WINDIR', 'C:/Windows'))/'Fonts']
    if os.environ.get('LOCALAPPDATA'):
        search.append(Path(os.environ['LOCALAPPDATA'])/'Microsoft/Windows/Fonts')
    for folder in search:
        path = folder/filename
        if path.is_file():
            try:
                ImageFont.truetype(str(path), 36)
                return str(path), family, False
            except OSError:
                continue
    fallback = framing.font_path()
    # Only fixed platform fallbacks enter the ASS file.
    family = {'arialbd.ttf':'Arial', 'segoeuib.ttf':'Segoe UI',
              'LiberationSans-Bold.ttf':'Liberation Sans'}.get(Path(fallback).name, 'DejaVu Sans')
    return fallback, family, True


def presentation(look):
    mode, face, colour = split(look)
    label, words, minimum, upper = MODES[mode]
    path, family, fallback = font(face)
    return dict(label=label, words=words, minimum=minimum, upper=upper, path=path,
                family=family, requested=FONTS[face][0], fallback=fallback, rgb=COLOURS[colour])


def route(clip):
    """Use existing proposal evidence. A named creator alone never forces a look."""
    branch, _ = context.select(clip)
    evidence = ' '.join(str(clip.get(k) or '')[:500] for k in ('title','event_anchor'))
    if branch is None and re.search(r'\b(?:deadpan|comeback|punchline|retort|shouts?|dialogue)\b',evidence,re.I):
        branch = 'Dialogue and reactions'
    branch = branch or 'General'
    preferred, reason = BRANCHES[branch]
    if branch in ('General','Dialogue and reactions') and re.search(r'\bstatue\b',evidence,re.I):
        preferred, reason = WHITE, 'Keep the full reveal visible and let the reaction land.'
    cues = [hint for name,hint in context.PROFILES.values()
            if re.search(r'(?<!\w)'+re.escape(name)+r'(?!\w)',evidence,re.I)]
    if len(cues) == 1:
        reason += ' Check ' + cues[0] + '.'
    elif len(cues) > 1:
        reason += ' Keep both sides of the exchange.'
    return dict(branch=branch, suggested=preferred, reason=reason)


def preferences_path(root):
    base = Path(root).resolve()
    path = base/'Web_Runtime'/'EditingStyles.json'
    if path.resolve() != path or (path.exists() and not path.is_file()):
        raise ValueError('Invalid local style preferences path')
    return path


def read_preferences(root):
    path = preferences_path(root)
    if not path.exists():
        return dict(schema=1, revision=0, ratings={}, defaults={})
    if path.stat().st_size > 256*1024:
        raise ValueError('Invalid style library size')
    obj = json.loads(path.read_text('utf-8-sig'))
    if (not isinstance(obj,dict) or obj.get('schema') != 1 or
            type(obj.get('revision')) is not int or obj['revision'] < 0 or
            not isinstance(obj.get('ratings'),dict) or not isinstance(obj.get('defaults'),dict)):
        raise ValueError('Invalid local style preferences')
    for key,value in obj['ratings'].items():
        split(key)
        if value not in ('like','hide'):
            raise ValueError('Invalid style rating')
    for branch,key in obj['defaults'].items():
        if branch not in BRANCHES:
            raise ValueError('Unknown editing category')
        validate(key)
    return dict(schema=1,revision=obj['revision'],ratings=obj['ratings'],defaults=obj['defaults'])


def update_preferences(root, data, write):
    """One controller lock per update. Reject edits based on stale browser state."""
    old = read_preferences(root)
    if type(data.get('revision')) is not int or data['revision'] != old['revision']:
        raise ValueError('Editing preferences changed. Reload before trying again.')
    action, branch, key = data.get('action'),data.get('branch'),data.get('look')
    if action in ('like','hide','clear'):
        split(key)
        if action == 'clear':
            old['ratings'].pop(key,None)
        else:
            old['ratings'][key] = action
        if action == 'hide':
            old['defaults'] = {k:v for k,v in old['defaults'].items() if v!=key}
    elif action in ('use','reset') and isinstance(branch,str) and branch in BRANCHES:
        if action=='reset':
            old['defaults'].pop(branch,None)
        else:
            validate(key)
            if old['ratings'].get(key)=='hide':
                raise ValueError('Unhide this style before using it as a default.')
            old['defaults'][branch]=key
    else:
        raise ValueError('Invalid style preference')
    old['revision']+=1
    write(preferences_path(root),old)
    return old


def library(root):
    result = dict(fonts=[dict(id=key,label=name,available=not font(key)[2])
                         for key,(name,_) in FONTS.items()],
                  colours=COLOURS, modes={k:v[0] for k,v in MODES.items()},
                  white=WHITE, gold=GOLD)
    try:
        result['prefs']=read_preferences(root)
    except (ValueError, OSError, TypeError):
        result.update(prefs=dict(schema=1,revision=0,ratings={},defaults={}),
                      warning='Local style preferences could not be read. Saved clips remain unchanged.')
    return result
