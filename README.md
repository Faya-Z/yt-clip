# StreamCut V7.2 development — adaptive continuation

**Development branch only; do not install for a live acceptance test until reviewed.** The stable update branch remains V7.1.

## Adaptive continuation (opt-in during development)

The existing initial footage limit and immutable `media_pages.json` remain unchanged. A separate additional footage ceiling (0 disables, or 60–3600 seconds) is cumulative across adaptive resumes and includes verification handles. `Continue candidates` is available for completed jobs with deferred hypotheses. Screening uses the saved global ranking in groups of at most 20, requires an explicit outcome for each candidate, and preserves individually valid decisions if a response is incomplete. Only review-worthy leads are scheduled; the model may tighten windows inside the original hypothesis. Each new page is journaled before media collection, so increasing the ceiling extends rather than replaces prior work. Budget exhaustion pauses; candidates screened for now, duplicate hypotheses and candidates over budget are distinct categories, not proven rejections. No fixed number of clips; no automatic increase in media or request limits.

The initial implementation retains the legacy initial plan and adds screened continuation. Fully adaptive initial planning, feedback-driven re-ranking after actual footage review, editorial compression and final quality checking, caption/overlay research and the integrated approval/trim workflow remain follow-up work. No new live model or media requests were made in development. The completed-job regression fixture preserves the two existing previews, adds four reference previews from previously saved media with simulated editorial decisions, and checks no repeated requests or media processing on reopening. User data and fixtures remain local.

## V7.1 — end-to-end acceptance release

Launch with `Start_StreamCut.bat` in the existing installation. The dedicated `streamcut-web` branch is updated automatically, with tracked local source changes backed up in a local-only Git stash. Do not rerun the source-seed setup on an existing installation.

## Current workflow

- Reuse the saved discovery queue and all validated editorial decisions. Incomplete discovery responses retain individually valid blocks; only missing or invalid blocks need another review. Compatible older pending receipts can be recovered without a new AI request.
- Once discovery is complete, make one text-only global ranking request for multiple candidate hypotheses before planning footage. Ranking is not proof of clip quality. The footage cap includes context padding; deferred hypotheses are not final rejections.
- Download only selected authorized source ranges. Stop on media refusal or incomplete collection; never silently switch transport or retry provider access failures.
- Refine cuts using sampled source frames and timed caption evidence; require five distinct captions from a larger pool. Validate the actual cut bounds, evidence and caption options before rendering.
- Retain request receipts before final journal updates; local file-sharing retries do not repeat provider requests. Never increase request caps automatically.
- The Workspace shows V7.1, live discovery progress and request counts. Activity shows selection totals, planned footage seconds, and validated editing section counts; use Copy activity log to share diagnostics. Local status may pause safely between stages.

## Acceptance evidence and remaining limits

The V7.0 combined offline regression suite ran 121 tests (119 passed, 2 skipped: native Windows DPAPI and desktop display). A separate end-to-end test used real Shenzhen evidence and saved footage with simulated editorial decisions, rendered six reference previews with audio and five captions each, and verified reopening without duplicate AI or media calls. The fixture deliberately uses a 540-second footage cap, not the 240-second live job cap. V7.1 adds two migration cases reproducing a 33/34-batch job with 14 recorded requests: recovery with a compatible V6.8 receipt, and a missing receipt requiring a final seven-block review. Both respect the explicit budget and retain all previously validated batches. These are offline software tests, not independently generated editorial results or proof of live Windows reliability.

Default settings remain conservative (1 request/run, 16/job, 240 footage seconds, GPT-6.3 Astra automatic selection, chat off). For the existing Shenzhen job only, an explicitly approved 8-request run and 24-request lifetime cap allow a bounded end-to-end acceptance attempt. Retain its saved model and 240-second footage limit. There is no guarantee of completing within that budget, and no automatic paid fallback. Check the available ChatGPT allowance before starting. The user may pause at any safe checkpoint. Live ranking, footage retrieval, editorial quality and real allowance consumption still require the acceptance run.

## Earlier V6.6 editing documentation


Install over V6.5 after stopping the local server. Keep `.venv`, `Jobs`, `Web_Imports`, existing media caches and the encrypted account grant. Launch `Start_StreamCut.bat`. Authentication code and cloud editorial prompts are unchanged. No cloud generation is needed for these editing tools.

## Clip editing

Choose a saved job and open Clip review. Enter start/end seconds relative to the displayed clip and use **Play range** to check it. Within HD export, enable **Use preview range for export** to shorten the result to that interval (minimum one second). The existing source interval is retained and reused when cached. The range cannot extend outside the original preview; original editorial decisions and other exports are unchanged. A trim re-encodes audio and video, with output duration and full decoding validated. Preview playback range stopping is approximate; export is timestamp based. The output variant identity includes trim, subtitles and title settings. No extra AI call is made.

## Timed subtitles (optional)

Select a timed source caption track (primary/alternative when available), choose **Preview subtitles**, adjust the timing offset (-2000 to +2000 ms), and optionally download an SRT. Positive offset delays subtitles. HD export can burn subtitles near the bottom, with size control; when using a title, choose top or middle placement rather than bottom. An FFmpeg build with the ASS/libass filter is needed for burned subtitles; preview and SRT do not require it. No subtitle generation call and no new local speech model are needed. Tracks are loaded from the existing checksum-bound editing evidence; separate clocks are not merged. Cues are clipped to the original preview, split into readable groups using estimated sub-times, and overlap is resolved. When shortening an export, the subtitle filter still operates on the original clip clock before output trimming. The downloaded SRT applies to the original preview, not the shortened export. These are source captions, not independently verified speech recognition: missing words, wrong words or timing errors can remain. If timed evidence is absent, no subtitles are invented. This is not word-by-word animated transcription or automatic correction of speech. Text and subtitles remain off by default.

## Usage and recovery

A previous completed, request-bound editorial response can now be committed even when the request cap is exhausted, without spending another generation request. A new request is still forbidden when the cap is zero. A job with no saved response and no remaining request budget pauses. The main job runner regression simulates disk failure at the last allowed response, then resumes, validates and renders without another model call. The status dashboard avoids reading subtitle evidence during routine library polling. No new cloud calls were made for this development round. The actual subscription allowance and editorial performance of a full live job still need measurement.

## Tracking research

Tested an alternative optical-flow approach with forward/backward feature checks, RANSAC affine estimates and reference appearance checks on the same five Shanghai previews. All five failed to retain a reliable feature track. The new approach is saved as `tracking_research_v66.py` and `v66_tracking_research.json` for future work, but is **not deployed**. V6.5 experimental tracker and its safe fit fallback are unchanged. Full-scene fit remains the recommended default for action involving multiple people. No new language model or dependency installation is required.

## Verification

85 combined regression tests: 79 passed, 6 skipped (native Windows DPAPI, unavailable display, optional saved-data fixtures). The local synthetic end-to-end job test now exercises cap-exhausted response recovery. Four new subtitle/trim tests cover independent clocks, timing offsets, escaping subtitle control syntax, evidence tampering, web access, export parameters, real subtitle pixels, and a shortened vertical export. Separate saved-data tests derived and rendered 65 timed cues from all five Shanghai clips, and decoded all rendered videos. Those five actual previews were 360p; synthetic export tests used 720p input and vertical 720x1280 output. No live cloud, YouTube HD or interactive browser test was run in this round. The previous browser smoke was blocked in this environment; the user already verified V6.5 launch, persistent login and storage on Windows. Main GitHub repository unchanged.

## Suggested first bounded live test

After updating, use a short authorized replay (roughly 20–40 minutes rather than five hours) and defaults for model, with a 12-request cap per run, 12–16 per job, 240 seconds of footage allowance. Caps are request counts, not a promise about Plus usage. Keep extra-credit spending disabled. The application may pause before finishing; don't raise caps automatically. Use full-scene fit and test a single HD export after reviewing resulting proposals. This is a first live quality/usage test, not a claim that automatic clip selection is already validated. No further dedicated manual research or ratings are required at this point.

## Git-based updates (V6.6 source seed)

The one-time setup publishes the bundled source snapshot to the public `Faya-Z/yt-clip` repository, separate `streamcut-web` branch (original `main` remains unchanged). Run `Setup_Git_Updates.bat` only if you agree to publish this code. Git for Windows and write access are required. The installer pushes the prebuilt Git commit, not your local files: no job archives, footage, benchmark recordings, logs, account grant or virtual environment are included. Existing benchmark fixtures from earlier ZIPs may remain available locally; the optional editorial benchmark needs them. The normal launcher checks for updates before starting; it uses fast-forward-only updates, skips offline/dirty/diverged cases, and refuses updates containing non-source paths. No destructive reset, force push or clean. GitHub credential handling is separate from ChatGPT authentication. If you do not want to publish the code, do not run setup; the launcher still starts the existing local version. On subsequent updates only tested source commits should be published to this branch. The launcher itself is intentionally stable and cannot replace itself while running.
