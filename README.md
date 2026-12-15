# StreamCut V8.4 — local release candidate

StreamCut converts authorized YouTube replays into selected, reviewed short-form videos. It runs locally in Windows and uses the connected ChatGPT plan for editorial analysis only. No paid API fallback or automatic publishing.

## Start and use

1. Install the V8.4 Windows test kit into the existing Git-enabled installation with the server stopped. Use `Start_StreamCut.bat` to launch. Confirm the sidebar says V8.4 TEST.
2. Workspace: paste an authorized replay URL, confirm permission and start analysis. Normal pilot settings: 24 requests/run, 32/job, 480 initial footage seconds + 360 adaptive seconds, chat replay off for the pilot. Keep additional purchased credits disabled. Use the existing connected account and saved model settings.
3. Clip review: watch a clip, choose one of its five headlines in the dropdown, and adjust the start/end only if needed. Regenerate captions is optional, explicitly confirmed, and uses one request from the job's saved cap. Original options remain available. Use the ratings to report actual feedback; regeneration does not prove quality.
4. Approve & export: 1080p by default, selected HD source interval only. Approve multiple clips using Select clips. Completed files are verified, then saved as short lowercase underscore-separated names in Downloads/StreamCut (or your configured folder). Older copies stay unchanged. If a copy fails, the verified job archive stays available; retry from Exports or Resume unfinished exports. Unchanged exports are reused. Progress is visible during the operation.
5. Exports shows the completed archive, Save to folder and Open download folder. Settings contains connection, destination, permission, troubleshooting and explicit cache controls. Advanced controls are hidden by default.

## Release scope

- Preserve the 23 individually approved headlines (original 13 primary examples), rejected examples, V7.9 discovery/ranking policy, 20–100 second fresh-cut duration and approved V3 presentation.
- New automatic cuts remain continuous in V8.4: sampled evidence is not adequate to establish sufficiently safe internal edits. Existing approved cuts are untouched; Restore continuous clip is available for earlier internal cuts.
- New duplicate proposals are combined only for matching event anchors, nearly identical payoffs and substantial overlap within one review page. Cross-page semantic duplicate and missed-moment quality still require fresh validation; existing adaptive duplicate checks remain in place.
- Minor subtitle spelling corrections require matching creator-caption corroboration, same language/timing and a tiny allowlist of unambiguous typo corrections. No manual subtitle editor, speaker-separation rebuild or guessed dialogue.
- Installer archives recognised untracked pre-web collector leftovers and omits development-only tests/benchmark tools from the runtime checkout. Active modules, saved Jobs, settings, dependencies, feedback, reusable media, Git history and exports are preserved. Startup cleanup removes only recognised stale temporary renderer files in idle jobs. No automatic job/archive eviction.
- Windows test branch is not a production merge. Rollback kit returns to production source, with data retained. Do not resume incompatible new jobs using old code. For help, send the precise error and logs; do not reset/clean the repository.

Read `StreamCut-editorial-specification.md` and `StreamCut-development-checkpoint.md` for exact preferences, validation and the remaining roadmap. The development archive retains all tests and historical tools. Native Windows and fresh live editorial validation are required before V9.0.
