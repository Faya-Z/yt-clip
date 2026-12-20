# StreamCut V9.1.6 preview

Extract this branch to a separate Windows folder. Leave RC10 intact. With Python 3.14, Git (for updates only), FFmpeg and FFprobe available, run Start_Vault_Preview.bat. The default vault is Documents/AI-Vault-v1. Drag a different vault folder onto the launcher if necessary. Allow the local dependency installation if needed. The sidebar should show V9.1.6 PREVIEW. This source ZIP has no Git update channel or saved jobs.

The launcher names the included notes and asks before sharing up to 4,000 characters from Editorial Rules.md and Feedback.md under Projects/StreamCut. New editorial snapshots can also include creator and timing guidance and up to four explicitly rated example pairs or groups, including archived ratings. Resuming a job uses its frozen snapshot, even without the vault. Launch_StreamCut_Local.bat without the sharing variable skips vault input for new snapshots.

- Review the **Reaction first** checkbox for eligible cuts. A suggested opening repeats 1.5 seconds just after the estimated payoff, then plays the entire continuous cut. It is automatically enabled only for selected new proposals with reaction cues. Disable it for spoilers, internal skips or source cuts over 98.5 seconds.
- **Mark posted** on an approved clip records the saved interval locally. Do this before Delete if you want duplicate warnings. Delete alone does not mark a post. Publication history keeps replay IDs, clip keys, dates and times in Job_Feedback/Published. Remove record forgets the local entry. Nothing is published automatically.
- Overlap warnings use the same replay ID and at least 80% overlap of the longer interval. Posted matches are excluded from bulk export. Individual export can override. Different uploads of the same footage are not matched.
- Offline tests from the installed environment: python -m unittest test_vault_context test_vault_pipeline test_streamcut_styles test_release_v91. The last suite renders synthetic media with FFmpeg. No cloud analysis required.

## 9.1.6 preview

Open **Clip review → Edit & approve → Editing style**. Existing jobs can use these controls immediately. **Auto** uses the clip title and event description to suggest one of three looks. It leaves the cut, crop, timing, reaction opener and wording alone. The suggestion can be wrong, so you can always choose another look.

| Style | Spoken subtitles | Suggested for |
| --- | --- | --- |
| White Tahoma | White, original case, typically up to four words | Sincere moments, group exchanges and statue reveals |
| Gold Calibri | Gold, original case, typically up to three words | Dialogue, reactions and character comedy |
| V3 | Bold capitals with contextual colours | Physical challenges, games, reversals and uncertain matches |

- Under **Customise & save styles**, combine a typeface, colour and pacing. Emphasis uses capitals. Very short intervals can keep longer phrases together to avoid flashing. Missing installed fonts use a local substitute. **Check export frame** renders the 1080 × 1920 layout on retained footage with the export engine, using the nearest timed line in speech gaps. This checks placement and lettering. Final source detail depends on the HD footage.
- Use **Favourite** to add a combination to the menu or **Hide** to keep it out of future suggestions. **Set category default** affects newly opened, unsaved clips in that category. Already open cards keep the displayed selection. Drafts, approved clips and the export queue keep the resolved style. Existing V3 approvals stay V3.
- **Advanced settings** has headline visibility, sizes, subtitle source and timing. A clip without timed subtitles keeps the video and headline. Use **Play selected cut** to check timing. **Reaction first** stays optional on eligible clips.
- The app saves preferences under `Web_Runtime/EditingStyles.json`. **Save Obsidian note** downloads a Markdown summary of favourites, hidden looks and defaults. Move it to `Projects/StreamCut` if wanted. The vault and frozen job inputs stay untouched.
- Style selection, frame checks, saving and approval use zero AI requests. HD export can retrieve authorised video if no reusable source exists. Analysis and **Regenerate captions** still use the connected plan. The request budgets, usage reporting, prompts and billing settings are unchanged from 9.1.5.
- Run `python -m unittest test_editing_styles_v96` for local routing, settings, frame, cache and mixed-job MP4 tests. FFmpeg and FFprobe are required for video tests.

## 9.1.5 preview

**Run details** shows the current run and whole-job usage by stage. A missing provider report is marked as pending or unreported. Approvals and exports use saved edits without calling the model. Regenerating captions uses a model request.

The optional **Pair short follow-up reviews** control is under Advanced analysis settings. It starts off. Eligible new jobs can submit two separate sections together. Sharing a request can influence model decisions. Saved strategies and queues stay in place on resume.

### Maintenance

- `analysis_journal.py` owns request receipts, attempt limits, token accounting and interruption recovery. Keep request identities compatible when changing prompts or image layouts.
- `discovery_schedule.py` compares fresh queues using the encoder and limits in `discovery_v69.py`. Keep the original queue whenever any measured cost would increase. Test coverage and incomplete replies with `test_schedule_v95.py`.
- `adaptive_planner.py` builds append-only pages. `adaptive_rounds.py` maps results back to ranked leads by clip ID. Preserve the schema 1 reader when extending page types.
- `Collector_V4/review_session_v91.py` owns short-lived review metadata and parsed VOD indexes. Keep budgets, transport failure state and media reads scoped to their individual page.

Run `python -m unittest discover` from the application root for offline checks. With the vault path set, `python vault_preflight.py` verifies the editorial note snapshot in temporary jobs. Live service behaviour and subjective clip quality require a separate authorised run.

## RC10 baseline and release history

StreamCut converts authorized YouTube replays into selected, reviewed short-form videos. It runs locally in Windows and uses the connected ChatGPT plan for editorial analysis only. No paid API fallback or automatic publishing.

## Start and use

1. For an existing RC10 release checkout use Start_StreamCut.bat. For this preview use the instructions above.
2. Workspace: paste an authorized replay URL, confirm permission and start analysis. Automatic analysis settings are enabled by default; the duration and discovery batch count determine initial limits, with additional footage expanded only for admitted leads. Chat replay is off. Keep additional purchased credits disabled. Use the existing connected account and saved model settings.
3. Clip review: watch a clip, choose one of its five headlines in the dropdown, and adjust the start/end only if needed. Regenerate captions is optional, explicitly confirmed, and uses one request from the job's saved cap. Original options remain available. Use the ratings to report actual feedback; regeneration does not prove quality.
4. Approve & export: 1080p by default, selected HD source interval only. Approve multiple clips using Select clips. Completed files are verified, then saved as short lowercase underscore-separated names in Downloads/StreamCut (or your configured folder). Older copies stay unchanged. If a copy fails, the verified job archive stays available; retry from Exports or Resume unfinished exports. Unchanged exports are reused. Progress is visible during the operation.
5. Exports shows the completed archive, Save to folder and Open download folder. Settings contains connection, destination, permission, troubleshooting and explicit cache controls. Advanced controls are hidden by default.

## Release scope

- Preserve the original 23 individually approved headlines and two newly approved GTA headlines. Fresh discovery, ranking, screening and final review share a context-aware editorial policy; 20–100 second fresh-cut duration and approved V3 presentation remain unchanged.
- New automatic cuts remain continuous: sampled evidence is not adequate to establish sufficiently safe internal edits. Existing approved cuts are untouched; Restore continuous clip is available for earlier internal cuts.
- New duplicate proposals are combined only for matching event anchors, nearly identical payoffs and substantial overlap within one review page. Cross-page semantic duplicate and missed-moment quality still require fresh validation; existing adaptive duplicate checks remain in place.
- Minor subtitle spelling corrections require matching creator-caption corroboration, same language/timing and a tiny allowlist of unambiguous typo corrections. No manual subtitle editor, speaker-separation rebuild or guessed dialogue.
- Installer archives recognised untracked pre-web collector leftovers and omits development-only tests/benchmark tools from the runtime checkout. Active modules, saved Jobs, settings, dependencies, feedback, reusable media, Git history and exports are preserved. Startup cleanup removes only recognised stale temporary renderer files in idle jobs. Automatic removal of verified empty completed jobs only; no general cache/archive eviction.
- Windows release-candidate branch is not a production merge. Rollback kit returns to production source, with data retained. Do not resume incompatible new jobs using old code. For help, send the precise error and logs; do not reset/clean the repository.

Read `StreamCut-editorial-specification.md` and `StreamCut-development-checkpoint.md` for exact preferences, validation and the remaining roadmap. The development archive retains all tests and historical tools. Native Windows and fresh live caption-quality validation are required before declaring the stable release.

## V8.5 missing storyboard recovery
For the GTA replay, with the application idle, run from the installation root: `py -3 .\Collector_V4\replay_collect.py "https://www.youtube.com/watch?v=91c96JtcIFg" --output ".\Jobs\91c96JtcIFg\collection" --retry-visuals-only --skip-chat`. This uses existing signals, no AI requests. Check actual usable frame count. If successful, paste the new replay ZIP absolute path into Workspace; a separate visual-retry job preserves the original. Do not retry provider refusals.

## V8.6 editorial and reliability changes
Fresh analysis infers activity per moment within existing requests: gameplay achievement requires an entertaining reaction, exceptional commentary may stand alone but visual entertainment is preferred, and the intended audience is broad. Screening distinguishes supported strong leads, selectively investigated uncertain leads with concrete evidence, and weak leads; no target count. Final judgement must establish entertainment before captions. New headline instructions emphasize natural independent angles and truthful sensational fallback. Local lexical checks can substitute explicitly model-vetted reserves for copies and near matches; an unresolved exact benchmark copy is rejected, not silently presented. Near matches are only advisory when no suitable reserve exists.
Malformed discovery responses automatically retry unfinished decisions once per consecutive failure, at most three repairs per run and within the existing request caps. Other invalid editorial responses, provider errors, permission/access failures and identity conflicts retain safe-stop behavior. Prior saved prompts remain recoverable; completed jobs do not change. No additional classification call.
Test on a fresh short authorized replay in a different format (prefer 30–60 minutes), then compare original captions, selection and timing against user-labelled GTA and IRL benchmarks. Live editorial quality is not validated by mock tests.

## V9.0 RC1
Caption generation now uses the latest five unequivocally usable captions as additional calibration, separates marginal feedback, and favors specific natural sarcasm or direct sensational framing when supported. Existing selection and timing are preserved. The dashboard has clearer stage progress, searchable saved jobs, numbered clips, bounded bulk select-all and responsive polish. The candidate is source-only, requires the existing local installation, and does not include credentials or media. No automatic production updates or extra purchases.

## V9.0 RC4 — consolidated review and cleanup
- Clip review defaults to all replay jobs, with every remaining clip visible and direct source-replay links. Individual review/export works across jobs; select one replay for the existing recoverable bulk export workflow.
- Empty completed replay jobs are automatically removed on the first idle workspace refresh and after rejection or a finished run, with a periodic idle retry. No confirmation or manual cleanup button is necessary. The eligibility checks protect unfinished jobs, surviving proposals (even with missing previews), queued exports, all export artifacts, invalid metadata, linked files, and external ZIPs. Rejection/feedback summaries remain in Job_Feedback. Locked files may remain isolated in Job_Cleanup. Deletion of eligible job data is permanent; rolling back source does not restore deleted jobs.

RC4: legacy terminal jobs with completed discovery and zero proposals are eligible even when optional deferred leads remain or no manifest was written. Orphan preview media is protected.

## V9.0 RC5 — responsive review and one-time release updates
- All-replay review displays a loading state and progressively renders the first group of jobs, with bounded concurrent requests. Polling does not restart an in-flight review load. Unchanged cards are kept in place, videos request metadata only near the viewport, and hidden V3 editor videos do not acquire a source until opened. Lightweight status polling skips export inventory and reuses request-journal parsing when files have not changed.
- After installing RC5, stop StreamCut and run `Enable_Release_Updates.bat` in your existing installation. The script explicitly asks before publishing the committed source to the **public** Faya-Z/yt-clip repository on a new `streamcut-release` branch. It does not stage local jobs, footage, credentials, or settings. The original `streamcut-web` branch remains unchanged. GitHub write access is required. Once enabled, `Start_StreamCut.bat` fetches the dedicated branch and applies only validated fast-forward source changes while idle. If the network is unavailable, the installed build launches as before. Do not force-push or reset.
- Native Windows timing and live GitHub bootstrap are not yet verified; local Git remote and mocked browser checks pass. No editorial or rendering changes.

### RC5.1 maintenance
A failed replay request no longer blocks other clips. Previously loaded cards are retained on a transient failure; the UI retries and reports the affected count. Status labels and changed preview metadata refresh correctly. Idle polling reuses unchanged metadata and avoids scanning the request directory twice. Editorial and export rules are unchanged.

## RC6 — TikTok post descriptions
Each review card has **Copy TikTok description** and an expandable preview. New clips get an optional short post line in the existing editorial response. Existing clips fall back to your selected headline or a factual title. Up to five relevant hashtags are added locally, with no extra AI request. Existing clips work too. The app attempts one public chart refresh per day while open, without sending clip content, using the independent Tk Trends public chart at https://www.gettktrends.com/tiktok-hashtags only where robots permits. Public rankings are not reach guarantees. The cached chart expires after 14 days; relevant researched defaults remain available offline. See TikTok guidance: https://newsroom.tiktok.com/5-tips-for-tiktok-creators?lang=en. No account connection or automatic posting.

## RC7 — English subtitle translation and Windows loopback transport

New editorial proposals can include English translations of clearly intelligible non-English timed transcript lines in the existing request. Original English and uncertain source lines remain; no new audio analysis or cloud request. Exact track, line ID and original text are validated; translation accuracy is not independently verified. Older jobs remain unchanged. Windows local HTTP uses a selector event loop to avoid the Proactor socket shutdown reset traceback; actual network errors are not suppressed.

## RC8
Review filters exclude jobs without reviewable clips. Rejected preview deletion retries while idle. Completed discovery with every proposal explicitly rejected can be reclaimed even when optional leads remain; surviving exports remain protected.

## RC9 — published clip deletion

The red Delete button on a reviewable clip permanently retires it in one click, without an editorial rejection. It deletes its preview, clip-owned derived exports and matching verified copies in known export folders. Shared evidence and other clips are protected. A completed empty job is removed by the existing idle cleanup when safe. Locked files retry automatically; explicit ratings and immutable editorial evidence remain until job cleanup (ratings may be archived). The button cannot delete files on the iPhone or TikTok, manually moved files, or unknown historical destination folders. Reject still preserves finished exports. No transfer feature or publishing automation was added.

## RC9.1 — release activation

Preserves RC9 one-click published clip deletion. The release kit can install over a verified existing release checkout, and activation can advance an already-published ancestor by a normal fast-forward push. Unrelated release histories are refused; no force push.

## RC10 — Faster export workflow

Approve additional individual clips while an export runs. Their validated approvals are stored locally; one export runs at a time. Failed exports pause the remaining queue for explicit resumption. The next approved clip from the same source can reuse in-memory HLS playlists for up to five minutes, with fresh per-clip byte and request accounting. No extra media requests, retries or full replay downloads. Existing encoding, validation and one-click Delete remain unchanged. Live network speed varies.
