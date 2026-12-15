# StreamCut — editorial specification and development agreement

**Calibration date:** 15 December 2026  
**Status:** User-approved preferences recorded; proposed engineering targets are distinguished below. This document is a reference for future development, not a claim that the application has already implemented or validated every requirement.

## 1. Product goal and operating constraints

- Automatically turn authorised YouTube stream footage into genuinely entertaining TikTok-ready clips, initially calibrated for IShowSpeed-style content.
- Target approximately 90–95% automation with the user acting as final editor, not rescuing weak AI output. No normal manual intervention before review.
- Use existing ChatGPT access and local processing; £0 additional spending. Retain selective footage downloads, caching where practical, adaptive evidence collection and progress reporting. Do not download whole streams unnecessarily. Windows laptop is the target environment.
- Number of clips is adaptive: some streams yield many, some few, and zero is valid. Never fill a quota with weak clips. Test on shorter streams before costly long-stream tests.
- Quality takes precedence over marginal resource savings. Preserve working functionality and approved design.

## 2. Editorial selection

**Acceptance threshold: only strong clips.** Prioritise events and payoffs rather than mere interactions. Speed actually doing something, a major development, a striking reaction, or noteworthy dialogue can be entertaining; mundane fan conversations and routine activities are not enough. Do not use a funny headline to rescue uninteresting footage. A clip should be worth watching on its own.

| Content | User priority |
|---|---|
| Controversial or outrageous statements | High |
| Heated arguments and confrontations | High |
| Impressive sporting achievements | High |
| Fails and painful reactions | High |
| Chaotic crowds and public reactions | High |
| Awkward or embarrassing situations | Selective |
| Unexpected encounters with unusual people | Selective |
| Wholesome or emotional big moments | Selective |
| Major stream milestones | Selective |
| Funny dialogue without much physical action | Avoid |
| Ordinary fan interactions, routine conversations, uneventful sightseeing | Reject unless a genuinely noteworthy development changes the case |

Categories guide judgement, not automatic acceptance. A heated argument or outrageous statement can qualify without physical action.

### Actual clip ratings (FWJVFJXMqPU calibration)

| Clip | User rating |
|---|---|
| Fake merchandise (fan's fake shirt replaced and signed) | Bad |
| Ronaldo statue (Speed hugs giant statue) | Good |
| Heavy water mug | Mid |
| Table tennis | Mid |
| House invitation / location conversation | Bad |
| Fan's employment | Mid |
| Failed landing | Good |
| Jump competition | Good |
| Hot food | Bad |

3 Good, 3 Mid, 3 Bad; no Excellent rating supplied. User specifically explained that some weak examples are fan interactions where not much happens; actual actions or big moments are more interesting. Do not infer that all sports, pain reactions, or fan interactions are automatically good or bad. The reason for each individual rating was not separately established.

## 3. On-screen headline generation — critical

Generate **five genuinely competitive headlines on the first attempt**, with at least three of five using emojis where appropriate. The choices should differ in premise, angle, wording, and length; do not produce five near-duplicates. Do not make regeneration the normal workflow. User chooses the final headline during review. Headlines are visible throughout the clip; separate from post descriptions and spoken subtitles.

The intended style is sensationalised, context-specific TikTok headlines, not viewer comments, plot summaries or generic AI jokes. Aim to provoke laughter, curiosity, disbelief, or playful disagreement. Use exaggerated headlines, ragebait, clickbait, provocative comparisons, recognisably absurd fictional premises, unfiltered humour and short punchy headlines. The comedic premise must derive from what actually happens in the footage. Obviously unserious exaggeration is acceptable; avoid plausible false allegations or presenting invented serious events as facts. Main swear words should be partially censored (e.g. `f*ck`, `sh*t`, `f*cking`), as a presentation preference; this does not guarantee platform moderation outcomes. Emojis are encouraged, not a substitute for humour.

### User-approved caption examples — exact wording from calibration

**Ronaldo statue:**
- Speed caught cheating on Ronaldo with Ronaldo 😭
- Speed has officially married Cristiano Ronaldo in China 😭

**Failed physical challenge / landing:**
- Speed's athletic career officially ended in China 😭
- Speed just set the world record for the worst landing in human history 💀
- Speed reportedly banned from the Olympics after this performance 😭
- Speed has successfully invented a new way to break your own ankles 💀

**All seven subsequent style examples were preferred:**
- Exaggerated headline — Speed's Olympic career lasted approximately 4 seconds 😭
- Deliberate ragebait — Speed proves why streamers shouldn't be considered athletes 💀
- Absurd fictional claim — Speed just discovered a new way to land without using his feet 😭
- Provocative comparison — Speed might genuinely be the worst athlete of our generation 💀
- Curiosity bait — Speed immediately regretted calling himself a professional athlete 😭
- Unfiltered headline — Speed nearly fucked up his entire career with one jump 💀 (apply the later censorship rule in production: `f*cked`)
- Short punchy headline — Speed's career-ending jump 😭

Examples are style calibration, not reusable templates to paste onto unrelated clips or verified factual claims. Even approved styles should be grounded in the actual footage; e.g. a callback to calling himself an athlete requires relevant context. User said the more sensational examples were better, but some needed to be closer to the video's context; technically false but funny is acceptable when clearly a joke.

### Explicitly rejected caption examples — preserve as negative training examples

All of the first-round options were rejected because they were too dry and sounded like comments:

Ronaldo statue:
- Speed's obsession is getting out of hand 😭
- Speed is NOT beating the allegations 💀
- Ronaldo needs a restraining order atp 😭😭
- This might be the happiest day of his life 💀

Failed physical challenge:
- All that barking just to do this 😭
- And he thinks he's a professional athlete 💀
- Speed might actually be finished 😭😭
- Nah the confidence beforehand makes this 10x worse

Heated argument:
- Bro finally met someone more unhinged than him 😭
- Speed can't handle his own energy 💀
- Nah who does this guy think he is 😭
- First time I've actually sided against Speed

Second-round rejected examples (more sensational, but still not preferred):
- Speed reportedly offered £10 million to take this statue home 💀
- Speed has found a way to reproduce without a woman 💀
- Speed starts international conflict in under 30 seconds 😭
- Speed just met the final boss of unemployment 💀
- Speed has officially been declared a national threat 😭
- Speed accidentally starts World War 3 💀

Interpretation: generic dramatic wording, arbitrary invented details, stock meme reactions and unrelated premises are insufficient. The exact context of the argument was not supplied, so do not treat all possible argument headlines as inherently bad.

## 4. Timing and editing

- Final duration 20–100 seconds; actual length determined by content, not a target duration. Do not artificially pad weak footage.
- Allow roughly 2–5 seconds of necessary buildup; avoid cutting in mid-question or unnecessary introductions.
- Include the entertaining reaction and surrounding context if it is interesting; end naturally, not abruptly or with dead air.
- Remove boring pauses and unnecessary dialogue with internal cuts while preserving continuity, meaning and payoff. Resynchronise subtitles after cuts.
- User may nudge start/end and adjust unwanted sections during review.

## 5. Visual design and subtitles

User approved the V3 preview direction (Ronaldo statue, failed landing, jump competition) as much better. Previous Style A (white text with selected highlights) was inconsistent; Style B (bold condensed uppercase with thick black outline) preferred. Plain clean white subtitles were too basic. Use existing TikTok clipping conventions as reference; do not reinvent the look unnecessarily.

- Automatic framing based on footage. Preserve important action, faces and multiple participants; use full-scene fit when needed. Place permanent headline above landscape footage and automatic spoken subtitles directly below footage when empty space exists. When no space exists, choose a safe unobtrusive position over the footage. Avoid covering action or interface areas. Align and balance spaces carefully, not merely centre text mechanically.
- Headline box must fit actual rendered text and emoji bounds, including sufficient top/bottom and side padding; no clipping or cramped top edge. Proposed initial 1080×1920 values: headline 54–62 px, maximum width 75–80%, horizontal padding 30–36 px, vertical padding 20–24 px, 2–3 balanced lines, typically 6–14 words. Adapt to content and verify on phone; these are not official platform limits.
- Spoken subtitles always enabled when available, using automatic transcription (existing YouTube captions), not fabricated dialogue. Style B: condensed black-weight font, uppercase, thick dark outline, minimal animation, typically 2–4 words per group, roughly 90–98 px at 1080p as a starting point. The prior preview used Noto Sans Display Condensed Black as a substitute; exact production font not locked. Montserrat Black, Poppins ExtraBold, Anton and TikTok Sans were discussed; don't claim they were tested if not.
- Slight context-dependent colour changes: yellow default, red for pain/anger/alarm, green for success/celebration, blue for confusion/disbelief as proposed examples, not rigid mappings. Keep colour stable within a phrase; avoid gratuitous changes. V3 previews used manually assigned colours and solid dark background. User approved the overall V3 direction, but did not independently specify solid versus blurred background as a universal rule. Choose appropriate framing/background automatically, retaining V3 aesthetic as baseline.
- Existing automatic subtitles are mostly accurate according to user. Occasionally miss relevant words or pick up background voices too much. Minor targeted adjustments only: reduce irrelevant background speech, keep relevant other speakers, address missed dialogue where practical, synchronise after cuts, remove stale subtitles during silence. No wholesale speaker diarisation/transcription rewrite unless a demonstrated problem warrants it. Do not suppress useful dialogue just because it is not Speed.
- Previously supplied reference videos: `syvexmm_2025-09-11_210041.mp4`, `itsnicktheplug_2026-12-11_073957.mp4`. Approved preview references: `StreamCut-subtitles-layout-v3.png`, `StreamCut-statue-v3.mp4`, `StreamCut-landing-v3.mp4`, `StreamCut-jump-v3.mp4`. These names identify prior artifacts; this document does not embed or guarantee access to them.

## 6. Human review and export

Normal workflow: paste authorised YouTube URL → automatic signal extraction/discovery/ranking → selective footage collection → automatic editing and five headlines per clip → user reviews rendered previews → choose headline, optionally adjust start/end or internal sections → approve individually or in bulk → export finished videos with permanent headline and automatic subtitles. Preserve preview/export consistency. User should not have to identify moments or repair poor captions routinely. No automatic publishing requirement in this specification.

## 7. Ordered roadmap and scope control

User said roadmap seems alright and specifically requested limiting resource/credit optimisation because previous work overfocused on it. The detailed order below and numeric targets are the assistant's most recent proposals, not independently confirmed numerical guarantees.

| Phase | Objective | Completion evidence |
|---|---|---|
| 1 | Editorial judgement | Strong moments selected, mundane interactions rejected; compare against actual ratings |
| 2 | Headlines | Five competitive context-specific first-pass options; use positive/negative examples above |
| 3 | Editing | Natural hooks, reactions/endings, removal of boring sections, correct 20–100s range |
| 4 | Visual design | Match approved V3 direction with balanced layout, context colours, no clipping |
| 5 | Minor subtitle refinements | Reduce missed speech/background errors without regression or heavy rewrite |
| 6 | Review and export | Reliable previews, adjustment, choice, approval, and matching export |
| 7 | Blind tests | Consistent results on previously unseen authorised streams; start short |
| 8 | Final optimisation | Only measurable bottlenecks that interfere with ordinary usage |

Proposed development effort guide: 35% discovery/judgement, 25% headlines, 20% editing/visuals, 15% reliability/review, **5% resource optimisation**. Not runtime allowance limits. Additional optimisation only if a substantial demonstrated bottleneck blocks normal operation. Retain selective downloading and practical caching; avoid elaborate new screening/optimisation systems simply to save marginal credits.

Proposed initial acceptance metrics (not yet achieved or formally agreed): ≥80% proposed clips rated Good or better; ≤10% Bad; ≥90% clips have at least one headline user would happily use; ≥80% need no timing adjustment; zero normal pre-review interventions; 100% successful exports of approved clips in test suite. Also measure missed exceptional moments to avoid gaming precision through underproduction. Report sample sizes, first-pass results, failures and resource use; don't claim success without evidence.

## 8. Meaning of “continue”

Resume the first incomplete agreed objective. Check actual repository state and test evidence before deciding what remains. Work against the acceptance criteria, run relevant tests, compare to baseline, preserve approved behaviour, and report what changed, what passed, what failed and what remains. Do not silently redesign a working system, introduce unrelated features, or spend multiple cycles optimising credits while editorial quality is poor. Any material scope change should be explicitly justified and agreed before proceeding. Do not claim background work or implementation not actually performed.

Known project context for handoff: `Faya-Z/yt-clip`; production branch `streamcut-web`, development branch `streamcut-dev` were discussed. V7.8 was the earlier test kit; current code state must be verified. The calibration discussion and preview experiments did not themselves establish that the changes are implemented in the application.
