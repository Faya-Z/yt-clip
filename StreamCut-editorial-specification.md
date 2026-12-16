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


---

## V7.9 live test addendum — Halloween replay IkhjzYsvCmw

User-reviewed 15 December 2026. Evidence: uploaded job archive `IkhjzYsvCmw.zip`, saved preview manifests and Review.html, and explicit user feedback. This supplements, does not replace, the 13 original positive and 18 negative calibration examples. No application changes in this addendum.

**Results:** 9 Excellent, 1 Mid, 0 Bad; 7/10 clips had a usable caption; 11/50 captions reported usable; 6/10 timings good, four slightly early endings; no opening complaints. 21 cloud attempts; allowance 32% after run, starting value unknown. Different replay from V7.8; improvement cannot be attributed entirely to build.

**Editorial implications:** Preserve discovery/selection policy. Prioritise headline refinement: one natural comedic premise, specific anchor, minimal explanatory wording, favour punchy wording without rigid word count, avoid forcing movie/lore references and generic exaggeration. The ten explicitly chosen captions average 9.6 words versus 9.22 for the 36 known non-usable options (emoji excluded, hyphenated words counted as one). Length is not a reliable classifier. Five first-pass alternatives still required. Default option ranking deserves attention: no option 1 explicitly named (one unknown choice). Do not simply hardcode option 2 or copy Spider-Man jokes onto unrelated clips.

**Editing:** Slight early endings, not severe errors; check 2–5 seconds of aftermath where worthwhile, not a blanket extension. Preserve openings. Existing saved evidence covers at least 12.32 seconds after all four flagged endings. Exact preferred end times remain unknown. Clips 3 and 9 are below the planned 20-second minimum, with clip 9 rated Excellent. Enforce the existing 20–100s contract in the editing phase by extending with worthwhile context where possible; do not pad. No change to approved visual baseline or optimisation limits.

**Caption labels:** + means explicitly usable, − means not selected in a clip whose usable count and named choices agree, ? means unknown. Clip 1 has one additional usable caption among its four unknown options; do not label them all negative. These are preferences for these specific clips, not general bans on phrasing.

### Clip 1 — Speed's Spider-Man street confrontation with a Biggie Smalls impersonator

Excellent; 38.51s; timing: good; 2/5 usable.

- 1. [?] Speed took the friendly out of friendly neighborhood Spider-Man 😭
- 2. [+] Biggie Smalls picked the worst possible day to beef with Spider-Man 💀
- 3. [?] Speed spent five minutes as Spider-Man and forgot the whole responsibility part 💀
- 4. [?] Miles Morales apparently has a problem with 90s hip-hop 😭
- 5. [?] Speed really stopped to talk trash in the superhero pose 😭

### Clip 2 — Speed climbs a pedestrian signal and hesitates at the top

Excellent; 46.90s; timing: slightly_early_end; 1/5 usable.

- 1. [−] Speed really climbed a traffic light just to say never mind 💀
- 2. [+] Speed went from Spider-Man to a stranded house cat 😭
- 3. [−] New York just installed its first traffic light with anxiety 💀
- 4. [−] Speed really thought the costume came with web shooters 😭
- 5. [−] Speed's confidence disappeared approximately one traffic light above ground 💀

### Clip 3 — Stranger demonstrates a train-like whistle beside Speed

Mid; 14.72s; timing: good; 0/5 usable.

- 1. [−] Speed just got honked at by a pedestrian 💀
- 2. [−] This guy has a whole subway system in his mouth 💀
- 3. [−] Speed nearly lost his hearing to a man with two fingers 😭
- 4. [−] Speed met the only human louder than himself 😭
- 5. [−] Speed's Spider-Sense forgot to warn his ears 😭

### Clip 4 — Speed stops a costumed monster and returns a woman's purse

Excellent; 31.15s; timing: slightly_early_end; 0/5 usable.

- 1. [−] Speed forgot Spider-Man is supposed to use webs 💀
- 2. [−] Speed turned a purse snatching into the Avengers finale 💀
- 3. [−] Speed is taking this Spider-Man sh*t way too seriously 😭
- 4. [−] Brooklyn accidentally ordered Spider-Man from Twitch 😭
- 5. [−] Speed's Spider-Man fights crime like it's the WWE 💀

### Clip 5 — Speed fights the Prowler on a rooftop

Excellent; 52.78s; timing: slightly_early_end; 1/5 usable.

- 1. [−] Speed decided to avenge his dad with absolutely zero superpowers 😭
- 2. [+] Speed's version of Spider-Man is rated R for getting folded 😭
- 3. [−] Speed got folded by the Prowler and came back for seconds 😭
- 4. [−] Speed really put the entire Spider-Verse budget into one rooftop fight 💀
- 5. [−] Speed really challenged the Prowler without a single web 💀

### Clip 6 — Speed unmasks the Prowler and reacts to a green apple

Excellent; 50.82s; timing: good; 2/5 usable.

- 1. [−] Speed's uncle is dying and this man brought groceries 💀
- 2. [−] Speed's uncle got prescribed a Granny Smith 💀
- 3. [+] Spider-Man finally found out what keeps the doctor away 💀
- 4. [+] Speed called for backup and got the produce department 😭
- 5. [−] The entire Spider-Verse depends on one green apple 💀

### Clip 7 — Speed unmasks as Miles Morales and acts out his father's death

Excellent; 67.40s; timing: slightly_early_end; 2/5 usable.

- 1. [−] Speed got the Spider-Man trauma before the superpowers 💀
- 2. [+] Speed's Miles Morales movie has a budget of one chain 💀
- 3. [−] Speed deserves an Oscar for screaming DAD 47 times 💀
- 4. [−] Speed found out being Spider-Man comes with a canon event 😭
- 5. [+] Speed got his chain back at the worst possible price 😭

### Clip 8 — Costumed performer jumps from pedestrian signal in front of Speed

Excellent; 25.95s; timing: good; 1/5 usable.

- 1. [−] Spider-Man took the DON'T WALK sign personally 💀
- 2. [−] Spider-Man ran out of webs in front of Speed 💀
- 3. [−] Speed witnessed the most athletic pedestrian in human history 😭
- 4. [−] Spider-Man really looked at a traffic light and saw a diving board 💀
- 5. [+] Speed found a Spider-Man with absolutely zero fall damage 😭

### Clip 9 — Speed has a barking face-off with a tiny dog

Excellent; 18.65s; timing: good; 2/5 usable.

- 1. [−] Speed just lost an argument to a dog that weighs 3 pounds 😭
- 2. [+] Speed finally found someone who speaks his first language 💀
- 3. [−] Speed really put on a Spider-Man suit to beef with a puppy 😭
- 4. [+] Speed's been barking for years just to lose to this 😭
- 5. [−] Speed picked a fight with the travel-size version of himself 😭

### Clip 10 — Kid tells Speed he saw Johnny Appleseed farting in the sky

Excellent; 22.02s; timing: good; 0/5 usable.

- 1. [−] Speed just investigated the world's first unidentified farting object 💀
- 2. [−] Speed's cameraman actually went looking for the airborne fart 💀
- 3. [−] Speed just received the worst suspect description in human history 💀
- 4. [−] Johnny Appleseed is officially wanted for air pollution 😭
- 5. [−] Michael Jackson and Johnny Appleseed are apparently the same person 😭

Next development: refine captions and first-option ranking using this benchmark; preserve V7.9 selection; make small context-dependent ending improvements during agreed editing work; implement approved V3 presentation according to roadmap. Fresh blind validation still required. Do not use more live allowance just to analyse this saved job.

## V8.1 user-confirmed workflow additions (15 December 2026)
- Too many settings/buttons; approved production defaults should be automatic and technical overrides hidden. Preserve good start/end nudge controls; defer cosmetic UI polish until core work is complete.
- Use genuine 1080p selected HD export as normal default; one initial explicit authorization for future approved intervals, keep 192 MiB ceiling unchanged. No full replay download or extra AI request. Do not silently degrade quality.
- One-click approve, retrieve, render, verify and save; show live progress beneath the clip, not only Activity. Show real received bytes/rate, actual FFmpeg timestamps/percent/speed, stage ETA where meaningful, verification/saving/completion and errors. Avoid fake progress and repeated buttons. Auto-save to job Exports folder; preserve approvals/source on cancellation or failure.
- User's 41.51-second 1080p60 export succeeded (31.95 MB), but took >10 min. Export speed is a justified bottleneck, not an invitation to spend another cycle on marginal credit savings. Maintain approved V3 visuals and source FPS; investigate software threading and hardware encoding only with actual verification. Preserve the 23 approved caption examples (the original 13 primary) and exact matched negative examples above; fresh V8 creative validation remains pending.

## V8.2 workflow agreement (15 December 2026)
- V8.1 native test completed HD export successfully. First retrieval 28.9 MiB; long indeterminate source-preparation delay; final render/verify/save reported progress through completion. Repeated click unexpectedly initiated another retrieval (40.2 MiB). The logs establish duplicate processing, not the exact cause of the cache mismatch. User wants the finished-export button to be state-aware, with no repeat render/download when unchanged.
- Keep the existing caption dropdown and approved timing nudges. Hide raw timestamps, technical boundary warnings, duplicate caption editor, diagnostic text, older manual export controls and advanced settings by default. Keep them discoverable for exceptions. Simplify other pages too; show relevant stage on Workspace and clip; hide unnecessary metrics. Explicit clip selection for bulk approval/export; no implicit approval of unselected clips.
- An unchanged canonical approved variant should open the verified completed video (and provide a download link), not launch an export worker. Changed caption should reuse the same verified HD source; shorter/contained interval may reuse a verified enclosing source with exact source-clock alignment. If no containing source exists, a new bounded selected interval may be retrieved; stitching only missing fragments is a future enhancement, not required to compromise audio/timing. Preserve original output copies, permissions, 192 MiB cap and selected-only scope. Block concurrent/duplicate requests; batch sequentially; record success/failure per clip. Report actual source preparation progress, not just network bytes. Optimise only this demonstrated bottleneck; preserve editorial rules and approved V3 render. No automatic hardware encoding without native verification.


## V8.3 agreed delivery and cleanup (2026-12-15)
User confirmed V8.2 on Windows: existing exports reopened, changed-caption exports worked relatively quickly, and actual progress percentages appeared. No need for a further dedicated encoder optimization cycle. First priority: single and selected serial bulk export automatically deliver individual finished MP4s into Downloads/StreamCut (Windows known Downloads path), with a persistent optional custom folder, overall delivered count and Open download folder. Keep verified job copies, avoid duplicate identical bytes and never overwrite a user-edited file. If copying fails, allow retry from verified archive without re-render. Second: remove duplicate legacy review UI (manual HD/local render, separate approval, old caption list, separate preview range, experimental tracking panel, SRT/opening-frame preview actions); preserve compatible saved decisions and historical output links, backend recovery and previous test branches. Keep caption dropdown and fast timing tools. Main navigation: Workspace, Clip review, Exports, Settings; diagnostics and storage accessible in Settings. No prompt, discovery, editing or V3 rendering change. User-facing folder/native delivery requires Windows validation; fresh V8 headline calibration remains next priority after brief native smoke test.

# V8.4 frozen completion requirements (supersedes conflicting earlier proposals)

- Caption regeneration is optional and explicitly requested; one bounded request, five distinct new ranked options, no automatic retries, original five and prior regenerated sets remain available. First-pass quality remains the priority. Preserve the original 13 primary examples and ten additional individually confirmed examples, plus the known negative calibration examples; no generic redefinition of humour. Do not claim improvement until fresh user ratings.
- Continuous footage is the default. Silence, stillness, facial expressions, pauses during action and comedic or dramatic reaction holds are not reasons to cut. Only remove a segment when clearly necessary and a natural transition and preserved payoff can be established. V8.4 intentionally disables new automatic internal cuts because sampled evidence cannot support that confidence. Historical approved cuts remain unchanged. No artificial padding/shortening; fresh clips remain 20–100 seconds, slight ending refinements, established opening preference.
- Only the strongest version of an identical moment should be shown. V8.4 adds narrow same-anchor, near-payoff, overlapping fresh-edit deduplication within a review page while preserving the prior adaptive duplicate checks. Do not merge distinct events or silently modify saved jobs. Broader cross-page semantic duplicates require evidence and testing.
- Spoken subtitles remain automatic. Correct only well-supported errors; tiny spelling repairs require corroborating creator-caption evidence. Avoid guessing missing speech or attributing background dialogue. No manual subtitle editing. Preserve Style B/V3, contextual colours, spacing, automatic framing and 1080p delivery. Colour emoji support remains font-dependent.
- Use short recognisable event descriptions for new download filenames, not full sensational headlines: `speed_spiderman_climb.mp4`, lowercase, underscores, ideally 3–6 words, no emoji or internal IDs, numeric collision suffix. Existing archived filenames and identical earlier Downloads copies remain unchanged.
- Final file delivery must be atomic/non-overwriting, integrity-checked after write handles close, readable and retried for temporary Windows sharing errors. Retain verified job copy on delivery failure; distinguish delivery pending from success. Resume only explicitly approved unfinished bulk choices, reusing verified archives and sources, without reprocessing successful items. Keep automatic download folder and existing one-click workflow.
- Only remove safe temporary files automatically. Retain completed jobs, original/reusable footage, reviews, request receipts, feedback and finished exports. Archiving completed jobs is undecided. Installation cleanup archives known untracked historical collector leftovers; separate test/benchmark tools into the development bundle and preserve Git recovery. Do not delete active version-numbered modules or user files merely because they look old.
- Final checks: existing media verification (duration, dimensions, audio, decode/integrity) and measured headline/subtitle layout constraints, not an additional AI review. No guarantee of speaker attribution, perfect audio, or every frame being free of obstruction. Fresh editorial validation, missed-moment evaluation and broader long-stream recovery remain release gates. Limit resource optimization to demonstrated bottlenecks; no purchased credits or extra automatic AI requests.

## V8.5 additions (2026-12-15)
- First-pass captions: if a joke is weak, abandon the angle and choose a simpler natural one, not extra ornamentation. Preserve original 13 primary and 10 additional approved examples and all existing formatting rules.
- Gameplay: actual game outcomes and reactions to specific noteworthy events, not ordinary commentary; preserve the IRL standard. No clip quota.
- Missing storyboard evidence: report usable frames, fix narrow rounding mismatch, bounded alternative metadata layout where allowed, stop new replay analysis before spending AI allowance if no images; historical and explicit local/text-only workflows preserved.
- Automatic duration- and batch-based initial analysis settings, expand adaptive footage for admitted leads within existing hard safety limits; historical usage informs defaults, not plan-percentage guarantees. Manual overrides remain available.
- Restore Activity tab. Explicit rejection hides the clip, removes its generated preview and verified exclusive derived context where safe, retains shared/raw archives and exports, and keeps rejection record. Confirm before removal; no automatic archive deletion.

## V8.5.1 — storyboard geometry hotfix
Live retry diagnostics for replay 91c96JtcIFg confirmed advertised widths of 159/79 px versus actual 800 px sheets with 5/10 columns. The validator now recovers exactly one-pixel downward width discrepancies only when the actual sheet divides exactly into the full advertised column count. Existing row, pixel, frame-count, access and byte-budget checks remain intact. Synthetic tests for both reported layouts, exact grids, final cropped sheets, tile boundaries and malformed images passed. Actual live storyboard retrieval is still unverified. No changes to captions, selection, rendering or settings.


# V8.6 confirmed context-adaptive editorial contract (supersedes conflicting older editorial rules)

- Infer local activity per event, not a fixed gaming/IRL mode. Distinguish universal entertainment, content significance, and creator context; learn from varied streams without treating all creators as Speed.
- Gameplay achievements need an entertaining reaction. Prefer visually entertaining commentary, but exceptional independently engaging dialogue can qualify. Ordinary game crashes, shouting, progress and routine gameplay are not highlights. Prefer general-audience comprehension over niche game knowledge. IRL physical gags remain eligible on their own merits.
- Strong: supported, distinctive entertainment. Investigate: specific plausible payoff and strong supporting cues with missing detail; investigate selectively if resources permit. Weak: routine or unsupported. Distinguish missing evidence from actual lack of entertainment. No quotas and no dilution of final quality. Existing outcome/reason fields carry this distinction; no new classifier call.
- Final verification before captions: establish actual payoff, significance in local context, reaction where required and broad accessibility; reject routine activity. Preserve continuous 20–100 s, natural complete reaction and boundaries. No speculative internal cuts.
- Headline generation: consolidate instructions; change weak premises, not just wording; distinct natural frames, simplest compelling headline first, truthful sensational fallback rather than forced jokes. 20–30 brainstorm pool remains compatible with current contract; five options and model-vetted reserves. At least three appropriate emojis; censor strong profanity. Exact benchmark copies blocked unless replaced by a vetted reserve. Near lexical echoes are warnings if no suitable reserve; not a semantic comedy score. Original 23 positives retained. Two additional explicitly approved examples: NickEh30 plays GTA like his parents left the house 😭; Speed lasted 20 seconds keeping NASA's biggest secret 😭. Thirteen non-usable options for three good gaming clips retained as event-local negative calibration; captions for two bad clips unlabelled.
- Bounded automatic discovery repairs: one consecutive retry, maximum three per run, obey pause and request caps, preserve validated blocks; no bypass of provider failures, evidence/identity guards or user control. Other stage validation failures still pause safely.
- Existing rendering, subtitle, approval, rejection, automatic budgets, activity, export, and storyboard recovery are preserved. No extra classification request. New policies apply to future requests; saved valid decisions and receipt hashes remain intact.

## V9.0 RC1 — release caption and UI polish
V8.6 live gaming benchmark L6S9Vb3RLy4: 7 previews, 32 candidates, 10 footage reviews, 20 requests, 306706 reported tokens; all discovery completed and malformed response repaired automatically. Excluding clip 1 at user request and unrated clip 4, four Excellent, one Good, all five timing Good. 6/25 options usable by stated counts; five unequivocal examples and two marginal examples kept separately (clip 5 option 5 only alright, clip 6 option 1 merely alright). Unrated clips are not negatives. The accepted examples are stored in editorial_policy_v90.py. Sarcastic praise, ironic understatement, reversal and direct sensational headlines are context-dependent, not mandatory slots. Preserve V8.6 content-adaptive selection and timing. All new editorial caption prompts use V9, with old prompts and validations retained for receipts. No added AI calls or unvetted local caption rewriting. Exact benchmark copies are blocked, near matches advisory unless a model-vetted reserve is available. No claim of humour verification by lexical checks.
UI: stage-labelled progress (indeterminate for unmeasured active phases), stable job list, search by ID/status, numbered clips with source time, bounded select-all/clear, stale bulk selections removed, responsive account indicator, contrast and focus polish. Existing caption dropdown, regeneration, continuous editing, V3, HD export and explicit rejection remain. No auto-publishing or destructive job deletion.

## V9.0 RC2
All-job review default, optional needs-review filter and per-job bulk export; explicit confirmed cleanup of genuinely empty completed jobs, preserving lightweight calibration records and all exports. No editorial, caption, rendering or timing changes.

## V9.0 RC3
Automatic permanent cleanup of completed empty jobs when idle, without further confirmation; last explicit rejection triggers next idle sweep. Preserve all clips needing review, approved clips, unfinished analyses and pending or completed exports. Retain lightweight feedback and protect external source ZIPs. All remaining clips visible by default; no status filter. No change to editorial or rendering behavior.

## RC6 posting text (separate from on-screen captions)
For a qualifying clip, optionally generate one short TikTok post line (ideally 5–15 words, at most 140 characters) in the existing editorial response. Natural contextual humor or direct description; avoid forced jokes, unsupported claims, hashtags, links, mentions and calls to action. Sincere events get respectful wording. Optional output must never cause a valid clip to fail or a retry. The selected headline or factual title is the fallback for existing clips or malformed/missing post text. Local hashtag selection prioritizes creator and actual event/game; at most five tags, no generic FYP/viral stuffing. Refresh public ranking at most daily when opened and permitted, rank only already relevant tags; never imply rankings guarantee reach. Cache and expire stale rankings; preserve offline usability. No additional AI requests and no change to clip selection, timing, headline quality contract or export behavior.

## RC7 subtitles
Translate only intelligible non-English speech present in timed source lines. Preserve English, mixed-language English portions, meaning, tone, profanity and source clocks. Do not invent missing speech or translate uncertain text. No new audio processing. Optional translation entries are bound to exact source line IDs, tracks and text; invalid entries fall back to original lines. No automatic changes to existing saved jobs. Translation quality is not independently verified.
