# StreamCut V7.9 — agreed roadmap checkpoint

This is a local acceptance candidate, not a production deployment. The accompanying `StreamCut-editorial-specification.md` is the user-approved creative and editorial reference. The exact 13 checked examples and 18 not-selected examples are embedded in the runtime policy, not merely in this document. The user specified only strong clips, first-pass headline quality and a limit on development time spent optimising resources.

## Current work: phases 1–2

- Removed contradictory viewer-comment instructions for fresh final editing requests. Both single and grouped editorial paths use contextual sensationalised headlines, varied comic exaggeration, ragebait, curiosity, emojis and partial censorship of strong profanity. Exact user-approved/rejected examples guide the model; they are not stock captions to repeat.
- Carry event-first priorities through discovery, ranking, screening, continuation and final editorial judgement. A witty headline does not make an ordinary interaction worth clipping. No target clip count. Reject Mid or ordinary events at final review; insufficient evidence is distinct from a poor event.
- Large-pool screening now sees existing cited storyboards and nearby timed captions. No new footage download or additional model request for that enrichment. Large global ranking is still text-only; frames are sampled, not continuous motion/audio evidence.
- Audits on fresh five-option sets flag rejected-example reuse, near-duplicate wording and insufficient emoji options. Only model-vetted reserves from the same response may replace exact rejected or insufficient emoji options. No new generation call or automatic humour score. A warning does not mean a caption is funny or bad. Strong profanity is partially censored in fresh selected headlines, not source subtitles or custom human text.
- Preserved exact prior prompt fingerprints and prior saved decisions. Pending old requests can recover under their original contracts. No silent migration or regeneration of saved captions. Test new jobs to see the new policy end to end.

## Baseline: saved FWJVFJXMqPU job

The labels are supplied by the user, not a model. Old final captions are not individually rated; the user generally said they sounded like comments rather than on-screen headlines.

| Saved page / clip | Event | User rating | Duration (s) | Emoji options / 5 |
|---|---|---|---:|---:|
| 001 / c0005 | Fake merchandise | Bad | 47.08 | 4 |
| 001 / c0002 | Ronaldo statue | Good | 22.58 | 4 |
| 001 / c0000 | Heavy water mug | Mid | 39.55 | 5 |
| 001 / c0003 | Table tennis | Mid | 29.70 | 4 |
| 001 / c0004 | House invitation | Bad | 28.80 | 4 |
| 002 / c0006 | Fan employment | Mid | 12.90 | 5 |
| 003 / c0000 | Failed landing | Good | 23.28 | 5 |
| 004 / c0000 | Jump competition | Good | 30.46 | 5 |
| 005 / c0000 | Hot food | Bad | 32.75 | 5 |

3/9 Good, 3/9 Mid, 3/9 Bad, no Excellent ratings. All nine sets had at least three emoji options (41/45 overall), so emoji compliance by itself was not the problem. Old first screening admitted 118/161 hypotheses. Enriched screening fixture has 139/161 candidates with cited frames and 161/161 with nearby timed caption context, nine existing batches. No live model decisions were generated for this replay; these observations cannot establish improvement in actual selection or caption quality.

## Next acceptance and ordered work

1. Test the V7.9 policy on a new authorized 20–60 minute replay. Use automatic processing; rate every proposed clip Bad/Mid/Good/Excellent and record usable headline options (0–5), timing, and any important missing moments you know of. A single replay is a pilot, not a conclusive benchmark. Proposed targets are >=80% Good+, <=10% Bad, >=90% of sets with one happily usable headline, >=80% needing no manual timing adjustment. Avoid reducing clip count to game the acceptance rate. Record beginning/end allowance for context, not as the primary success measure.
2. Use those results to complete phases 1–2; preserve these approved examples even when tuning prompts.
3. Implement automatic editing: 20–100 second completed cuts, natural 2–5 second buildup, reaction/interesting context, internal removal of boring pauses/unnecessary dialogue. The existing cut/collector currently supports 8–90 seconds; new editorial instructions aim for at least 20 seconds when supported but the complete duration contract and internal cuts are **not implemented in V7.9**.
4. Implement the approved V3 presentation: Style B condensed bold uppercase subtitles with a thick dark outline, contextual colours, automatic below-footage placement when space permits, rendered headline bounding-box padding, automatic framing, permanent headline, always automatic spoken subtitles when available. V7.9 keeps the existing renderer; the approved V3 files were standalone design previews.
5. Make only minor subtitle refinements for missing relevant speech, excessive background voices and synchronisation; retain the existing automatic source captions unless evidence justifies more.
6. Validate preview, five-option headline choice, optional timing/section changes, individual/bulk approval and export. Existing review/export facilities are preserved; complete new workflow still requires verification.
7. Blind testing across previously unseen replays; include missed strong events and reliability, not just proposal precision.
8. Only address measurable efficiency bottlenecks. No paid fallback, extra spend, automatic publishing or production merge. Optimisation is a secondary constraint, not a substitute for creative quality.

No new live model calls, media downloads or Windows execution were made in this development turn. Automated tests exercise contracts, fixture evidence and recovery, not actual humour or live provider behaviour. Native Windows/Brave and independent review remain unverified. Continue from the first unfinished roadmap objective, not a new feature list.
