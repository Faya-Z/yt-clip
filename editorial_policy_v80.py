"""Fresh V8 editorial calibration; do not mutate V7.9 receipt contracts."""
from editorial_policy_v79 import APPROVED, REJECTED

LIVE_POSITIVE = (("Speed's Spider-Man street confrontation with a Biggie Smalls impersonator", 'Biggie Smalls picked the worst possible day to beef with Spider-Man 💀'), ('Speed climbs a pedestrian signal and hesitates at the top', 'Speed went from Spider-Man to a stranded house cat 😭'), ('Speed fights the Prowler on a rooftop', "Speed's version of Spider-Man is rated R for getting folded 😭"), ('Speed unmasks the Prowler and reacts to a green apple', 'Spider-Man finally found out what keeps the doctor away 💀'), ('Speed unmasks the Prowler and reacts to a green apple', 'Speed called for backup and got the produce department 😭'), ("Speed unmasks as Miles Morales and acts out his father's death", "Speed's Miles Morales movie has a budget of one chain 💀"), ("Speed unmasks as Miles Morales and acts out his father's death", 'Speed got his chain back at the worst possible price 😭'), ('Costumed performer jumps from pedestrian signal in front of Speed', 'Speed found a Spider-Man with absolutely zero fall damage 😭'), ('Speed has a barking face-off with a tiny dog', 'Speed finally found someone who speaks his first language 💀'), ('Speed has a barking face-off with a tiny dog', "Speed's been barking for years just to lose to this 😭"))
LIVE_NEGATIVE = (('Speed climbs a pedestrian signal and hesitates at the top', 'Speed really climbed a traffic light just to say never mind 💀'), ('Speed climbs a pedestrian signal and hesitates at the top', 'New York just installed its first traffic light with anxiety 💀'), ('Speed climbs a pedestrian signal and hesitates at the top', 'Speed really thought the costume came with web shooters 😭'), ('Speed climbs a pedestrian signal and hesitates at the top', "Speed's confidence disappeared approximately one traffic light above ground 💀"), ('Stranger demonstrates a train-like whistle beside Speed', 'Speed just got honked at by a pedestrian 💀'), ('Stranger demonstrates a train-like whistle beside Speed', 'This guy has a whole subway system in his mouth 💀'), ('Stranger demonstrates a train-like whistle beside Speed', 'Speed nearly lost his hearing to a man with two fingers 😭'), ('Stranger demonstrates a train-like whistle beside Speed', 'Speed met the only human louder than himself 😭'), ('Stranger demonstrates a train-like whistle beside Speed', "Speed's Spider-Sense forgot to warn his ears 😭"), ("Speed stops a costumed monster and returns a woman's purse", 'Speed forgot Spider-Man is supposed to use webs 💀'), ("Speed stops a costumed monster and returns a woman's purse", 'Speed turned a purse snatching into the Avengers finale 💀'), ("Speed stops a costumed monster and returns a woman's purse", 'Speed is taking this Spider-Man sh*t way too seriously 😭'), ("Speed stops a costumed monster and returns a woman's purse", 'Brooklyn accidentally ordered Spider-Man from Twitch 😭'), ("Speed stops a costumed monster and returns a woman's purse", "Speed's Spider-Man fights crime like it's the WWE 💀"), ('Speed fights the Prowler on a rooftop', 'Speed decided to avenge his dad with absolutely zero superpowers 😭'), ('Speed fights the Prowler on a rooftop', 'Speed got folded by the Prowler and came back for seconds 😭'), ('Speed fights the Prowler on a rooftop', 'Speed really put the entire Spider-Verse budget into one rooftop fight 💀'), ('Speed fights the Prowler on a rooftop', 'Speed really challenged the Prowler without a single web 💀'), ('Speed unmasks the Prowler and reacts to a green apple', "Speed's uncle is dying and this man brought groceries 💀"), ('Speed unmasks the Prowler and reacts to a green apple', "Speed's uncle got prescribed a Granny Smith 💀"), ('Speed unmasks the Prowler and reacts to a green apple', 'The entire Spider-Verse depends on one green apple 💀'), ("Speed unmasks as Miles Morales and acts out his father's death", 'Speed got the Spider-Man trauma before the superpowers 💀'), ("Speed unmasks as Miles Morales and acts out his father's death", 'Speed deserves an Oscar for screaming DAD 47 times 💀'), ("Speed unmasks as Miles Morales and acts out his father's death", 'Speed found out being Spider-Man comes with a canon event 😭'), ('Costumed performer jumps from pedestrian signal in front of Speed', "Spider-Man took the DON'T WALK sign personally 💀"), ('Costumed performer jumps from pedestrian signal in front of Speed', 'Spider-Man ran out of webs in front of Speed 💀'), ('Costumed performer jumps from pedestrian signal in front of Speed', 'Speed witnessed the most athletic pedestrian in human history 😭'), ('Costumed performer jumps from pedestrian signal in front of Speed', 'Spider-Man really looked at a traffic light and saw a diving board 💀'), ('Speed has a barking face-off with a tiny dog', 'Speed just lost an argument to a dog that weighs 3 pounds 😭'), ('Speed has a barking face-off with a tiny dog', 'Speed really put on a Spider-Man suit to beef with a puppy 😭'), ('Speed has a barking face-off with a tiny dog', 'Speed picked a fight with the travel-size version of himself 😭'), ('Kid tells Speed he saw Johnny Appleseed farting in the sky', "Speed just investigated the world's first unidentified farting object 💀"), ('Kid tells Speed he saw Johnny Appleseed farting in the sky', "Speed's cameraman actually went looking for the airborne fart 💀"), ('Kid tells Speed he saw Johnny Appleseed farting in the sky', 'Speed just received the worst suspect description in human history 💀'), ('Kid tells Speed he saw Johnny Appleseed farting in the sky', 'Johnny Appleseed is officially wanted for air pollution 😭'), ('Kid tells Speed he saw Johnny Appleseed farting in the sky', 'Michael Jackson and Johnny Appleseed are apparently the same person 😭'))

REFINEMENT = """
V8 REFINEMENT (takes precedence over earlier caption and timing advice):
The user rated 9/10 Halloween clips Excellent, 1 Mid; preserve the existing
selection bar, opening judgement, and evidence-first decisions. Do not relax
selection or alter openings just to add duration. Four endings were only a
BIT early. Inspect the next 2–5 seconds for ongoing entertaining reaction,
completed speech or worthwhile context; extend only when it earns the time.
The completed edited clip must be 20–100 seconds. No padding: if a shorter
moment cannot meet this with interesting context, do not propose it.
Optional internal_skips: [{"start":absolute seconds,"end":absolute seconds,
"reason":"specific boring pause or redundant dialogue","frame_refs":[IDs]}].
Omit or use [] when uncertain. At most three short skips (0.7–6 seconds each),
never cross hook, payoff, essential_start or reaction_end, never remove the
setup or entertaining reaction. Require sampled frame evidence at the skip;
caption timestamps are approximate. Do not invent precise dialogue edits.
Preserve source interval start/end; skips are separately editable.

CAPTIONS: the original 13 checked examples are still primary templates.
The following live examples are additional user-approved benchmarks, NOT
stock captions. All 10 are explicitly selected; one additional positive is
unknown and must not be guessed. The user wants shorter-feeling, more natural
jokes: context is the springboard, not the entire explanation. One instantly
understandable comedic premise; avoid elaborate lore, forced metaphors,
arbitrary references, filler, redundant setup and generic 'Speed really...'
reactions. Usually 5–12 words, flexible; the approved live examples averaged
9.6 words, so brevity alone is NOT quality. Use familiar internet humour,
absurd but clearly comic exaggeration, playful ragebait and punchy headlines.
Do not make every option a pun or copy the same sentence template.
Generate distinct possibilities and internally discard forced ones. Rank
all five against the real user examples before returning: would a clipping
account actually put this on screen? Is it instantly funny without needing
to explain the reference? Does it add something to the footage? Avoid ranking
the most elaborate idea first. None of the 10 identified usable live options
was the first recommendation. Select the strongest, not the most clever-
sounding. Do this in the same request; no extra AI pass. Retain the 3/5 emoji
minimum and partial profanity censorship. Use the existing JSON contract.
POSITIVE live examples (event => caption):
""" + "\n".join('- '+e+' => '+c for e,c in LIVE_POSITIVE) + """
NEGATIVE live examples (same events, genuinely not selected):
""" + "\n".join('- '+e+' => '+c for e,c in LIVE_NEGATIVE) + """
Do not treat the four unknown clip-1 alternatives as negatives. Do not infer
a universal rule from one joke. No claims of user approval for new outputs.
"""
