"""Single public YouTube VOD input, with an optional original recording on disk.

The child interpreter contains yt-dlp and Deno. Only reduced, time-based signals
cross back to the editor. We never serialise signed media URLs or cookies.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import statistics
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import evidence
import media
import moments
from media import CACHE, HOME, ROOT, read_json, save_json

VENV = HOME / ".youtube"
PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
STORE = CACHE / "youtube"
VERSION = "2026.12.12"
READY = VENV / ("installed-" + VERSION)
ID = re.compile(r"[A-Za-z0-9_-]{11}")
RAW_LIMIT = 64 * 1024**2
CACHE_VERSION = 2


def video_id(url):
    s = str(url).strip()
    if "://" not in s:
        s = "https://" + s
    link = urlsplit(s)
    host = link.hostname or ""
    name = ""
    if (
        link.scheme not in ("http", "https")
        or link.username is not None
        or link.password is not None
        or link.port is not None
        or len(s) > 2048
    ):
        raise ValueError("Paste a direct YouTube video or replay link.")
    path = link.path.rstrip("/")
    if host in {"youtu.be", "www.youtu.be"}:
        name = path[1:]
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}:
        if path == "/watch":
            name = parse_qs(link.query).get("v", [""])[0]
        elif re.fullmatch(r"/(?:live|shorts|embed)/[^/]+", path):
            name = path.rsplit("/", 1)[1]
    if not ID.fullmatch(name):
        raise ValueError("Use a YouTube video link, not a channel or playlist.")
    return name


def watch(vid):
    if not ID.fullmatch(vid):
        raise ValueError("Invalid video ID.")
    return "https://www.youtube.com/watch?v=" + vid


def setup(stop, report):
    if PY.exists() and READY.exists():
        return
    report(0.01, "Preparing local YouTube tools · first use only")
    media.run([sys.executable, "-m", "venv", VENV], stop=stop)
    media.run(
        [
            PY,
            "-m",
            "pip",
            "--disable-pip-version-check",
            "install",
            "--only-binary=:all:",
            "--no-cache-dir",
            *media.pip_source_args(),
            "yt-dlp[default]==" + VERSION,
            "deno>=2.3,<3",
        ],
        stop=stop,
    )
    media.run([PY, "-m", "yt_dlp", "--version"], stop=stop)
    READY.write_text("ok", encoding="ascii")


def source_in(folder):
    return next(
        (
            folder / ("source" + suffix)
            for suffix in media.FORMATS
            if (folder / ("source" + suffix)).is_file()
        ),
        None,
    )


def validate_duration(expected, actual):
    if expected and abs(float(expected) - actual) > max(2.5, min(6, actual * 0.0015)):
        raise ValueError(
            "YouTube and the recording have different lengths. Use the full matching recording or clear the link."
        )


def load(url, local, lang, stop, report, refresh=False):
    vid = video_id(url)
    if not re.fullmatch(r"[a-z]{2}|", lang):
        raise ValueError("Select a valid language.")
    folder = STORE / vid
    folder.mkdir(parents=True, exist_ok=True)
    summary = folder / ("signals-" + (lang or "auto") + ".json")
    can_reuse = False
    if summary.exists() and not refresh:
        try:
            saved = read_json(summary)
            can_reuse = (
                saved["id"] == vid
                and saved["version"] == CACHE_VERSION
                and 0 <= time.time() - saved["read_at"] < 86400
            )
        except (ValueError, KeyError, OSError):
            pass
    existing = source_in(folder)
    if existing and not local:
        try:
            media.probe(existing)
        except (ValueError, OSError):
            raise ValueError(
                "Cached video is incomplete. Remove the affected folder under workspace/youtube and retry."
            )
    need_media = not local and not existing
    if not can_reuse or need_media:
        setup(stop, report)
        report(0.035, "Checking YouTube for public replay data")
        with tempfile.TemporaryDirectory(dir=folder, prefix="fetch-") as tmp:
            work = Path(tmp)
            save_json(
                work / "request.json",
                dict(
                    vid=vid,
                    lang=lang,
                    need_media=need_media,
                    local_duration=local["duration"] if local else None,
                ),
            )
            if can_reuse:
                save_json(work / "previous.json", saved)
            last = None

            def update():
                nonlocal last
                try:
                    state = read_json(work / "progress.json")
                except (OSError, ValueError):
                    return
                if state != last:
                    report(*state)
                    last = state

            try:
                media.run(
                    [PY, ROOT / "youtube_source.py", "run"],
                    cwd=work,
                    stop=stop,
                    timeout=6 * 3600,
                    progress=update,
                )
            except ValueError as err:
                if (work / "error.json").exists():
                    raise ValueError(read_json(work / "error.json")) from err
                raise ValueError(
                    "YouTube setup or import failed. Check the network connection and try again."
                ) from err
            saved = read_json(work / "result.json")
            if saved["id"] != vid:
                raise ValueError("Unexpected YouTube video returned.")
            save_json(summary, saved)
            if need_media:
                if saved.get("media_error"):
                    return None, saved
                src = source_in(work)
                if not src:
                    raise ValueError(
                        "No complete recording was available. Add a matching local file."
                    )
                info = media.probe(src)
                validate_duration(saved["duration"], info["duration"])
                if info["h"] < 480:
                    raise ValueError(
                        "Only a low-resolution copy was available. Add a higher-quality local recording."
                    )
                existing = folder / src.name
                os.replace(src, existing)
    meta = local or media.probe(existing)
    media.unchanged(meta)
    validate_duration(saved["duration"], meta["duration"])
    meta = dict(meta, name=meta["name"] if local else saved["title"], youtube_id=vid)
    saved.pop("media_error", None)
    return meta, saved


def timed_words(doc):
    """Respect JSON3 segment offsets. Interpolate only within untimed segments."""
    rows = []
    for event in doc.get("events", []):
        if "tStartMs" not in event or not event.get("segs"):
            continue
        start = float(event["tStartMs"]) / 1000
        end = start + float(event.get("dDurationMs") or 2000) / 1000
        pieces = []
        for seg in event["segs"]:
            text = " ".join(str(seg.get("utf8", "")).split())
            if not text or re.fullmatch(r"\[.{1,45}\]", text):
                continue
            timepoint = start + float(seg.get("tOffsetMs") or 0) / 1000
            if pieces and timepoint <= pieces[-1][0]:
                pieces[-1][1] += " " + text
            else:
                pieces.append([timepoint, text])
        if pieces:
            rows.append((start, end, pieces))
    result = []
    for i, (_, end, pieces) in enumerate(rows):
        if i + 1 < len(rows):
            end = min(end, rows[i + 1][0])
        for j, (a, text) in enumerate(pieces):
            b = min(end, pieces[j + 1][0]) if j + 1 < len(pieces) else end
            if result:
                a = max(a, result[-1][1])
            tokens = text.split()
            if len(pieces) > 1 and j == len(pieces) - 1:
                b = min(b, a + max(0.5, 0.52 * len(tokens)))
            if b - a < 0.01 * len(tokens):
                continue
            d = (b - a) / len(tokens)
            for k, word in enumerate(tokens):
                result.append([round(a + k * d, 3), round(a + (k + 1) * d, 3), word, None])
    return result


def timed_fragment_cues(doc):
    """Recover explicit spaces across character-timed segments, never guess spaces.

    Cue-level timing is approximate. Use only if raw text has usable boundaries.
    """
    out = []
    events = [e for e in doc.get("events", []) if "tStartMs" in e and e.get("segs")]
    for i, event in enumerate(events):
        start = float(event["tStartMs"]) / 1000
        end = start + float(event.get("dDurationMs") or 2000) / 1000
        if i+1 < len(events): end = min(end, float(events[i+1]["tStartMs"])/1000)
        raw = "".join(str(seg.get("utf8", "")) for seg in event["segs"])
        tokens = re.sub(r"\[[^\]\n]{1,45}\]", " ", raw).split()
        if not tokens: continue
        start = max(start, out[-1][1] if out else 0)
        if end <= start: continue
        weight = sum(max(1,len(w)) for w in tokens)
        rate = (end-start)/weight
        for word in tokens:
            nxt = start + rate*len(word)
            out.append([round(start,3),round(nxt,3),word,None]);start=nxt
    return out


def original_language(info):
    originals = {k.split("-")[0] for k in (info.get("automatic_captions") or {}) if k.endswith("-orig")}
    if info.get("original_language"):
        return info["original_language"].split("-")[0]
    marked = {f["language"].split("-")[0] for f in info.get("formats", [])
              if f.get("language") and "original" in (f.get("format_note") or "").lower()}
    if len(marked) == 1:
        return next(iter(marked))
    if info.get("language"):
        return info["language"].split("-")[0]
    if len(originals) == 1:
        return next(iter(originals))
    creator = {k.split("-")[0] for k in (info.get("subtitles") or {}) if k != "live_chat"}
    if len(creator) == 1:
        return next(iter(creator))
    return "en" if "en" in originals else ""


def subtitle_candidates(info, lang):
    human = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}
    # Multi-audio replays can have one -orig subtitle track PER DUB.
    # Provider order is frequently alphabetical. Prefer original audio metadata.
    prefer = lang or original_language(info)
    for tracks, kind in [(human, "Creator captions"), (auto, "YouTube auto captions")]:
        for key in sorted(tracks, key=lambda k: (not k.endswith("-orig"), k != prefer, k)):
            if key == "live_chat" or (prefer and key.split("-")[0] != prefer):
                continue
            for ext in ("json3", "vtt", "srt"):
                for track in tracks[key]:
                    if track.get("ext") != ext or not track.get("url"):
                        continue
                    u = urlsplit(track["url"])
                    if u.scheme != "https" or not (
                        u.hostname == "youtube.com" or (u.hostname or "").endswith(".youtube.com")
                    ):
                        continue
                    if "tlang" in parse_qs(u.query):
                        continue
                    yield kind, key, track


def subtitle_choice(info, lang):
    return next(subtitle_candidates(info, lang), None)


def fragmented_words(words):
    return (len(words) >= 10 and sum(len(w[2].strip()) <= 2 for w in words) / len(words) > .7
            and statistics.median(w[1] - w[0] for w in words) < .13)


def get_signals(ydl, info, vid, lang, work, notify, *, include_chat=True, include_captions=True, strict_access=False):
    duration = float(info["duration"])
    result = dict(
        version=CACHE_VERSION,
        id=vid,
        title=str(info.get("title") or vid)[:250],
        duration=duration,
        read_at=time.time(),
        heat=[],
        chat={},
        words=[],
        caption="",
        warnings=[],
    )
    result["chapters"] = [
        (row["start_time"], str(row.get("title") or "")[:90])
        for row in info.get("chapters") or []
        if isinstance(row.get("start_time"), (int, float))
    ]
    for row in info.get("heatmap") or []:
        try:
            a, b, v = (media.number(row[k]) for k in ("start_time", "end_time", "value"))
            if 0 <= a < b and a < duration and 0 <= v <= 1:
                result["heat"].append([a, min(b, duration), v])
        except (KeyError, TypeError, ValueError):
            continue
    notify(0.06, "Checking original-language captions")
    attempted = set()
    fallback = None
    for kind, key, sub in subtitle_candidates(info, lang) if include_captions else ():
        url = sub["url"]
        if url in attempted:
            continue
        if len(attempted) >= 4:
            break
        attempted.add(url)
        target = work / ("transcript." + sub["ext"])
        try:
            with ydl.urlopen(sub["url"]) as response:
                data = response.read(RAW_LIMIT + 1)
            if len(data) > RAW_LIMIT:
                raise ValueError("Oversized transcript")
            if sub["ext"] == "json3":
                doc = json.loads(data)
                words = timed_words(doc)
                if fragmented_words(words):
                    repaired = timed_fragment_cues(doc)
                    # Trust only actual whitespace from source. A very long
                    # unbroken cue is not proof that spaces were recovered.
                    if repaired and not fragmented_words(repaired) and sum(len(w[2])>40 for w in repaired) / len(repaired) < .03 and len(repaired) >= max(2, len(words)/12):
                        words = repaired
            else:
                target.write_bytes(data)
                words = evidence.subtitles(target)
            if not words:
                raise ValueError("Empty captions")
            # Character-timed creator JSON3 can lose spaces. Try a complete
            # cue format before accepting fragmented tokens; preserve fallback.
            if fragmented_words(words):
                if fallback is None:
                    fallback = (words, kind + " · " + key)
                continue
            result.update(words=words, caption=kind + " · " + key)
            break
        except Exception as exc:
            if strict_access and getattr(exc,"status",None) in (401,403,429):
                result["access_error"]="http_"+str(exc.status)
                break
            continue
    if fallback and not result["words"]:
        result.update(words=fallback[0], caption=fallback[1])
        result["warnings"].append("Caption fragments retained; word boundaries are uncertain.")
    if attempted and not result["words"]:
        result["warnings"].append(
            "YouTube captions were unreadable. Local transcription can fill in."
        )
    chat = (info.get("subtitles") or {}).get("live_chat") or []
    if include_chat and not result.get("access_error") and chat and chat[0].get("protocol") == "youtube_live_chat_replay":
        notify(0.085, "Reading live chat replay and counting distinct participants")
        target = work / "activity.live_chat.json"
        try:
            item = dict(chat[0])
            item.setdefault("http_headers", info.get("http_headers"))
            download_result = ydl.dl(str(target), item, subtitle=True)
            if download_result is False or (isinstance(download_result, tuple) and not download_result[0]):
                raise ValueError("Incomplete chat replay")
            result["chat"] = evidence.chat(target, 0, duration, 0)
            result["chat_collection"] = {"status": "complete", "source_bytes": target.stat().st_size}
        except (Exception, KeyboardInterrupt) as exc:
            # yt-dlp writes line-delimited replay records before final rename.
            # A nonempty prefix is useful even if the download did not finish.
            partial = target.with_name(target.name + ".part")
            try:
                source = target if target.exists() else partial
                if source.exists():
                    result["chat"], result["chat_collection"] = evidence.partial_chat(source, duration)
            except (OSError, ValueError):
                pass
            if result["chat"]:
                result["warnings"].append("Incomplete chat prefix aggregated; missing bins are unknown.")
            else:
                result["chat_collection"] = {"status": "unavailable"}
                result["warnings"].append("Chat replay was unavailable. Chat was excluded from the ranking.")
            if isinstance(exc, KeyboardInterrupt):
                result["chat_collection"]["interrupted"] = True
            if strict_access and getattr(exc, "status", None) in (401,403,429):
                result["access_error"] = "http_" + str(exc.status)
        finally:
            # Keep cleanup errors from erasing the recovered aggregate.
            for path in (target, target.with_name(target.name + ".part")):
                try: path.unlink(missing_ok=True)
                except OSError: pass
    return result


def validate_info(info, vid, local_duration=None):
    if not info or info.get("id") != vid or info.get("_type", "video") != "video":
        raise ValueError("Could not read this single YouTube video.")
    if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming", "post_live"):
        raise ValueError("Wait for the stream to finish and its replay to be processed.")
    if info.get("availability") not in (None, "public", "unlisted"):
        raise ValueError("This replay is restricted. Use a permitted local recording instead.")
    if not info.get("duration") or media.number(info["duration"]) <= 0:
        raise ValueError("No usable duration was found for this replay.")
    if local_duration is not None:
        validate_duration(info["duration"], local_duration)


def fetch(work):
    from yt_dlp import YoutubeDL

    request = read_json(work / "request.json")
    vid, lang = request["vid"], request["lang"]
    last = 0

    def notify(value, text):
        save_json(work / "progress.json", [value, text])

    def tick(item):
        nonlocal last
        if time.monotonic() - last < 0.8:
            return
        if "source." not in Path(item.get("filename", "")).name:
            partial = work / "activity.live_chat.json.part"
            if partial.exists():
                last = time.monotonic()
                try:
                    with partial.open("rb") as f:
                        f.seek(max(0, partial.stat().st_size - 49152))
                        lines = f.readlines()
                    off = (
                        json.loads(lines[-2])
                        .get("replayChatItemAction", {})
                        .get("videoOffsetTimeMsec")
                    )
                    fraction = min(1, int(off) / 1000 / info["duration"])
                    notify(
                        0.08 + 0.12 * fraction,
                        f"Reading chat replay · {fraction:.0%} of the stream",
                    )
                except (ValueError, IndexError, TypeError, OSError):
                    pass
            return
        last = time.monotonic()
        size = item.get("downloaded_bytes", 0)
        total = item.get("total_bytes") or item.get("total_bytes_estimate") or 0
        if shutil.disk_usage(work).free < 320 * 1024**2:
            raise OSError("Not enough free space")
        notify(
            0.21 + 0.115 * min(1, size / total) if total else 0.11,
            "Saving the recording · " + str(round(size / 1048576)) + " MB in this track",
        )

    # Reserve a fixed basename. Never use a remote title as a filename.
    # The system trust store is used for TLS verification.
    opts = dict(
        quiet=True,
        no_warnings=True,
        noprogress=True,
        noplaylist=True,
        socket_timeout=22,
        retries=1,
        extractor_retries=1,
        fragment_retries=1,
        ignore_no_formats_error=True,
        compat_opts={"no-certifi"},
        outtmpl=str(work / "source.%(ext)s"),
        paths={"home": str(work)},
        merge_output_format="mp4/mkv",
        progress_hooks=[tick],
        format=(
            "bv[height>=720][height<=1080][fps<=30][vcodec^=avc1]+ba[ext=m4a]/"
            "bv[height>=480][height<=1080][vcodec^=avc1]+ba[ext=m4a]/"
            "b[height>=480][height<=1080][ext=mp4]/"
            "bv[height>=480][height<=1080][dynamic_range!=HDR]+ba/"
            "b[height>=480][height<=1080]"
        ),
    )
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(watch(vid), download=False)
        validate_info(info, vid, request.get("local_duration"))
        if (work / "previous.json").exists():
            data = read_json(work / "previous.json")
            validate_duration(data["duration"], float(info["duration"]))
            data.pop("media_error", None)
        else:
            data = get_signals(ydl, info, vid, lang, work, notify)
        if request["need_media"]:
            try:
                formats = info.get("requested_formats") or [info]
                if not all(f.get("url") for f in formats):
                    raise ValueError(
                        "No compatible video was available. Pair the link with a local recording."
                    )
                estimate = sum(
                    f.get("filesize")
                    or f.get("filesize_approx")
                    or data["duration"] * (f.get("tbr") or 2200) * 125
                    for f in formats
                )
                required = estimate * (2.1 if len(formats) > 1 else 1.1) + 512 * 1024**2
                if shutil.disk_usage(work).free < required:
                    raise ValueError(
                        "Insufficient space for this recording. Pair it with your local file or free disk space."
                    )
                notify(0.205, "Saving a local copy of the stream for review")
                # Use the same extraction session. No second page request or saved login.
                ydl.process_info(info)
                if not source_in(work):
                    raise ValueError(
                        "Could not save this recording. Try pairing the URL with an existing file."
                    )
            except Exception as exc:
                data["media_error"] = (
                    str(exc)
                    if type(exc) is ValueError and "http" not in str(exc)
                    else "The video transfer did not complete. Pair this link with your matching local recording."
                )
        save_json(work / "result.json", data)


if __name__ == "__main__":
    os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")
    try:
        fetch(Path.cwd())
    except Exception as exc:
        # Transport errors can contain signed URLs. Never expose them to the UI.
        reason = (
            str(exc)
            if type(exc) is ValueError and "http" not in str(exc)
            else "YouTube could not provide this replay or media. Check the link, or pair it with your authorised recording. No account sign-in is used."
        )
        save_json(Path("error.json"), reason[:300])
        sys.exit(1)


def local_signals(saved, lo, hi, lag=3):
    """Convert YouTube absolute times to the existing scan grid, without double counting."""
    chat = {}
    for key, values in saved.get("chat", {}).items():
        t = 3 * int(key) + 1.5 - lag
        if lo <= t < hi:
            chat[int((t - lo) // 3)] = values
    # Keep the entire replay series for the relative contrast test even on a subrange.
    heat = saved.get("heat", [])
    words = [w for w in saved.get("words", []) if lo <= w[0] and w[1] <= hi]
    return chat, heat, words


def audience_leads(saved, lo, hi, lag=3):
    """When media isn't available, expose cross-checked times, never fake clips."""
    chat, heat, _ = local_signals(saved, lo, hi, lag)
    candidates = []
    bands = moments.replay_bands(heat)
    for k, strength, label in moments.audience(chat, (hi - lo) * media.HZ):
        t = lo + k * 3 + 1.5
        count, unique, reactions = chat[k]
        band = max((v for a, b, v in bands if a <= t <= b), default=0)
        if not band or strength < 0.57 or unique < 5:
            continue
        reference = [
            chat.get(j, [0])[0]
            for j in range(max(k - 20, 0), min(k + 21, int((hi - lo) / 3) + 1))
            if abs(k - j) > 2
        ] or [0]
        floor = moments.median(reference)
        rise = (count + 2) / (floor + 2)
        if rise < 1.7 and "% over 9s" not in label:
            continue
        reaction_fraction = reactions / count
        merit = band * strength * (min(4, rise) ** 0.5) * (0.7 + min(1, reaction_fraction * 3))
        chapter = next((name for sec, name in reversed(saved.get("chapters", [])) if sec <= t), "")
        candidates.append(
            (
                merit,
                dict(
                    t=round(t, 1),
                    count=count,
                    unique=unique,
                    reactions=reactions,
                    chapter=chapter,
                    label=label,
                    baseline=floor,
                    ratio=round(count / floor, 1) if floor else None,
                ),
            )
        )
    chosen = []
    for merit, row in sorted(candidates, key=lambda x: -x[0]):
        if merit < 0.65 or any(abs(p["t"] - row["t"]) < 35 for p in chosen):
            continue
        chosen.append(row)
    return chosen


def status(saved):
    return dict(
        id=saved["id"],
        title=saved["title"],
        chat=sum(v[0] for v in saved["chat"].values()),
        heat=len(saved["heat"]),
        chapters=len(saved.get("chapters", [])),
        caption=saved["caption"],
        words=len(saved["words"]),
        media_error=saved.get("media_error", ""),
    )
