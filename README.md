# yt-clip

**StreamCut 1.1** is a standalone Windows app for finding and captioning highlights from a YouTube replay or local recording. It opens in Brave or your default browser. No API key is needed.

[Download the project ZIP](https://github.com/Faya-Z/yt-clip/archive/refs/heads/main.zip)

## Quick start

1. Extract the entire ZIP into a writable folder. Windows users need 64-bit Python 3.12 or 3.13 with Tk, plus FFmpeg and ffprobe on PATH. A standard FFmpeg build with libx264, AAC, signalstats and astats is suitable.
2. Double-click `Start_StreamCut.bat`. Leave its window open while you work. If the browser does not open, use the local address printed in that window.
3. Paste a single YouTube video or finished stream URL you have permission to clip. If you have the matching full recording, select it too. You can also scan a local file alone.
4. Click **Find highlights**. A URL installs yt-dlp and Deno in a private environment on first use. The scanner checks for the replay heatmap, chat replay, chapters and original-language captions. It attempts to save the recording locally unless paired with your own file. If captions are missing, the default Full transcript uses the Small model on your CPU. Allow 1.7 GB for speech setup plus space for the source video and temporary files.
5. Pick a highlight. Review the start and end, uncertain words, names, context and any required credit. Choose **Export clip** or use **Include in batch** and **Export batch**. StreamCut writes files to `Exports` under the app folder. Nothing is posted.

For a Git checkout, run these commands in PowerShell from the folder where you keep projects.

```powershell
git clone https://github.com/Faya-Z/yt-clip.git
Set-Location yt-clip
.\Start_StreamCut.bat
```

## How the shortlist works

The scanner samples picture changes and audio levels four times a second, in ten-minute windows with 15 seconds of overlap. It compares each section with nearby activity. Brief flashes and loud sounds alone are weak evidence. A burst of motion can still qualify when the recording is silent.

| Mode | Speech coverage | When to use it |
| --- | --- | --- |
| Smart scan | Promising regions, a sample of quiet sections and the final picks | Long streams, gameplay and varied content |
| Full transcript | All speech in the selected range | Podcasts, conversations or quiet punchlines |
| Picture and sound | No model download or speech recognition | Quick searches, silent footage or a supplied transcript |

Adding SRT or WebVTT replaces speech recognition in every mode. Base is the faster CPU option. Small uses more processing time and can help with difficult dialogue. Speech recognition uses faster-whisper with INT8 CPU inference and word timestamps. Speech processing is offline once setup finishes.

The scanner requires corroboration from distinct signals. A replay peak, a loud noise, a bookmark, a single question or a burst of messages alone is insufficient. A replay bar can cover several minutes. It provides context while speech, audio and motion help locate the event. Chat scoring compares distinct contributors and the share of reactions against surrounding activity.

There is no clip quota or fixed target length. The scanner looks for the setup, completed replies, pauses and settled motion within an 8–65 second window. It rejects weak or unresolved moments and removes repeats. A scan can return zero highlights. You can still make a manual selection when media is available.

## Optional evidence

YouTube signals are retrieved automatically when available. These optional files override individual signals. Times are relative to the original stream clock.

| Input | Formats | Timing |
| --- | --- | --- |
| Chat | CSV with `time,user,message`, JSON comments, or YouTube replay chat lines in `.jsonl` or `.live_chat.json` | Seconds or `hh:mm:ss`. The default 3-second delay shifts reactions earlier. |
| Replay activity | CSV with `time,value`, an array of pairs, or JSON with `heatmap` rows containing `start_time`, `end_time` and `value` | Seconds, with larger values indicating more replays. |
| Subtitles | UTF-8 `.srt` or `.vtt` | Line timing comes from the file. Individual word times are estimated. |
| Markers | Comma-separated times in the scan form | For example `8:23, 22:41, 1:01:15`. |

A chat burst gets more weight when different people react. The scanner caps repeated contributions from a single viewer in each three-second bucket. It stores counts in the scan result, without chat messages or viewer names.

## Editing and export

- **Captions** reveals words as they are spoken. Adjust text colour and placement. Edit any line and its start or end in seconds relative to the clip. Mark one word with `*stars*` to emphasise it. For purely visual events, add a short factual line at the playhead.
- **Headline** holds a single black-on-white title over the full clip. Choose a transcript excerpt or write a clearer setup. The app does not infer motives or identify speakers.
- **Clean** keeps the full picture and original sound without added text. The app selects this if there is no speech or the transcript looks very unreliable. You can still review draft words under Captions.
- Use the time fields or the bracket buttons to trim to 1–90 seconds. Space toggles playback. The arrow keys scrub a quarter second, or three seconds with Shift, when the player area has focus. Use **Build compatibility preview** for formats the browser cannot directly play.
- Each output is a 720 × 1280 H.264 MP4 at 30 fps. The whole picture stays visible, with blurred fill where needed. The first audio track is encoded as AAC if present. Timed caption edits also produce an SRT. Each export gets a local JSON edit record. Repeating the same edit reuses the existing complete export.

## Storage and limitations
YouTube support uses [yt-dlp](https://github.com/yt-dlp/yt-dlp) with a private Deno runtime. A URL-only import can require several GB. Cached videos and reduced audience data are kept in workspace/youtube. Signals can be reused for 24 hours. A first large chat import can take many minutes. YouTube may withhold individual signals or restrict access. If only audience signals are available, the app can show unverified review timestamps without producing clips. Pair the matching full recording to complete the scan. No browser cookies or account login are used. Private YouTube Studio data is outside this workflow.
The recording is read from its original location. Completed scan windows, word times and the last scan are cached in `workspace`. A new scan replaces the previous scan in the editor. Reloading the same browser tab can restore in-progress edits. Export before closing the tab or starting another scan. The app checks file path, size and modification time before reusing the source. If a job stops, scan again with the same options to reuse completed windows.

The separate .youtube folder contains the YouTube tools.

To reclaim space, close StreamCut and delete its `workspace` folder if you no longer need the last scan or cache. Removing `.speech` and `speech-model` removes speech setup. Keep `Exports` if you want your clips. Do not share the workspace, which contains local paths and transcripts.

The app currently accepts local MP4, MOV, MKV, M4V and WebM files in SDR. It does not crop to individual faces, translate conversation, transcribe nonverbal events or cut out pauses inside a selection. Fast action, game audio, songs and mixed languages can mislead the ranker or speech model. Amber lines indicate possible recognition errors. Review before using the output. For permission checks, confirm the source, music, platform, credit and allowed time range yourself.

## Verification

```powershell
py -3.12 -m unittest discover -s tests -v
```

The tests generate temporary media and require no network or speech model. They cover skipped distractions, independent evidence, variable selection counts, unresolved endings, stale notes, cancellation, replay parsing and timed overlays. The generated test stream has two strong audiovisual moments and one isolated silent change. The silent moment requires corroboration.
Tested with FFmpeg, CPU speech recognition and Chromium on Linux. Native Windows operation and access to a particular YouTube video depend on the local environment.
