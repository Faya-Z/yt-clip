# yt-clip

**StreamCut** is a standalone Windows app for turning long local stream recordings into captioned, vertical highlights. It opens a local editor in Brave or your default browser. No account, subscription or API key is needed.

[Download the project ZIP](https://github.com/Faya-Z/yt-clip/archive/refs/heads/main.zip)

## Quick start

1. Extract the entire ZIP into a writable folder. Windows users need 64-bit Python 3.12 or 3.13 with Tk, plus FFmpeg and ffprobe on PATH. A standard FFmpeg build with libx264, AAC, signalstats and astats is suitable.
2. Double-click `Start_StreamCut.bat`. Leave its window open while you work. If the browser does not open, use the local address printed in that window.
3. Browse to a recording you have permission to clip. Optional files can supply chat, replay activity or subtitles. If you only have the stream, you can still scan it.
4. Start with **Smart scan**, **Base**, five clips and a 28-second target. Click **Find highlights**. The first speech scan sets up a private Python environment and downloads the selected multilingual model from Hugging Face. Allow 1.2 GB of free space for Base or 1.7 GB for Small. All media analysis happens on this computer.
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

The ranker looks for questions and replies, reactions, repeated phrases, sustained motion, sound changes and optional audience activity. It looks back for context and extends the selection through the response. Pauses and sentence endings influence the boundaries. Clips normally target 15–50 seconds. Short inputs up to 45 seconds stay intact. An estimate out of ten covers opening, lead-in, reaction, clarity and framing. Use the score to decide which picks to review first.

Overlapping picks are removed. You can ask for up to 20. If the evidence is weak, the app can return fewer, or just a manual selection. Click the timeline to inspect another moment. The top part of the timeline shows sound and the bottom shows motion. Markers and range limits use the original stream clock. The range picker also accepts version 1 Clip Cutter time notes that match the original file.

## Optional evidence

These are **local files**. StreamCut does not fetch streams, private analytics or chat from URLs. Timings are measured from the start of the recording. Account for any removed intro.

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

The recording is read from its original location. Completed scan windows, word times and the last scan are cached in `workspace`. A new scan replaces the previous scan in the editor. Reloading the same browser tab can restore in-progress edits. Export before closing the tab or starting another scan. The app checks file path, size and modification time before reusing the source. If a job stops, scan again with the same options to reuse completed windows.

To reclaim space, close StreamCut and delete its `workspace` folder if you no longer need the last scan or cache. Removing `.speech` and `speech-model` removes speech setup. Keep `Exports` if you want your clips. Do not share the workspace, which contains local paths and transcripts.

The app currently accepts local MP4, MOV, MKV, M4V and WebM files in SDR. It does not crop to individual faces, translate conversation, transcribe nonverbal events or cut out pauses inside a selection. Fast action, game audio, songs and mixed languages can mislead the ranker or speech model. Amber lines indicate possible recognition errors. Review before using the output. For permission checks, confirm the source, music, platform, credit and allowed time range yourself.

## Verification

```powershell
py -3.12 -m unittest discover -s tests -v
```

The tests generate temporary media with FFmpeg and require no network, model or original stream. They cover silence, a loud distraction, distinct highlights, overlap handling, transcript and audience inputs, stale notes, cancelled scans, cache reuse, timed overlay changes and audio retention. To try the reproducible 10-minute signal test yourself, run `py -3.12 tests\fixture.py sample.mp4` and choose Picture and sound. The action passages sit near 1:26, 5:24 and 9:50. A loud tone at 3:10 should be skipped.

The first build was exercised with FFmpeg, CPU speech recognition and Chromium on Linux. Native Windows launching and the quality of selection on unseen full streams still need real-world testing.

