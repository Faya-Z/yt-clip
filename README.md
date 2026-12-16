# StreamCut V9.0 RC3 — release candidate

StreamCut converts authorized YouTube replays into selected, reviewed short-form videos. It runs locally in Windows and uses the connected ChatGPT plan for editorial analysis only. No paid API fallback or automatic publishing.

## Start and use

1. Install the V9.0 RC3 Windows release kit into the existing Git-enabled installation with the server stopped. Use `Start_StreamCut.bat` to launch. Confirm the sidebar says V9.0 RC3.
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

## V9.0 RC3 — consolidated review and cleanup
- Clip review defaults to all replay jobs, with every remaining clip visible and direct source-replay links. Individual review/export works across jobs; select one replay for the existing recoverable bulk export workflow.
- Empty completed replay jobs are automatically removed on the first idle workspace refresh and after rejection or a finished run, with a periodic idle retry. No confirmation or manual cleanup button is necessary. The eligibility checks protect unfinished jobs, surviving proposals (even with missing previews), queued exports, all export artifacts, invalid metadata, linked files, and external ZIPs. Rejection/feedback summaries remain in Job_Feedback. Locked files may remain isolated in Job_Cleanup. Deletion of eligible job data is permanent; rolling back source does not restore deleted jobs.
