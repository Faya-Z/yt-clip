"""Bounded, resumable stream scans and speech setup."""

import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

import evidence
import media
import moments
import youtube_source as youtube
from media import (
    CACHE,
    HOME,
    HZ,
    ROOT,
    Cancelled,
    digest,
    read_json,
    run,
    save_json,
    unchanged,
)

ENV = HOME / ".speech"
PY = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
MODEL = HOME / "speech-model"
MODELS = ("base", "small")
FEATURES = CACHE / "features"
TRANSCRIPTS = CACHE / "words"


def ready(name):
    return MODEL / ("ready-v1-" + name)


def local_model(name):
    path = MODEL / name
    return all((path / filename).is_file() for filename in ("config.json", "tokenizer.json", "vocabulary.txt", "model.bin"))


def installed(name="base"):
    return (
        name in MODELS
        and PY.is_file()
        and ready(name).exists()
        and (local_model(name) or any(MODEL.glob("*--faster-whisper-" + name + "/snapshots/*/model.bin")))
    )


def install(progress, stop, name):
    if installed(name):
        return
    if shutil.disk_usage(HOME).free < (1700 if name == "small" else 1200) * 1024**2:
        raise ValueError("Free some disk space for speech setup or attach a subtitle file.")
    if not any(installed(model) for model in MODELS):
        progress(0.012, "Creating the local speech environment")
        run([sys.executable, "-m", "venv", ENV], stop=stop)
        progress(0.025, "Installing speech packages · first run only")
        run(
            [
                PY,
                "-m",
                "pip",
                "--disable-pip-version-check",
                "install",
                "--no-cache-dir",
                "--only-binary=:all:",
                *media.pip_source_args(),
                "faster-whisper==1.2.1",
                "socksio>=1.0,<2",
            ],
            stop=stop,
        )
    progress(0.05, f"Downloading and testing the multilingual {name} model")
    MODEL.mkdir(parents=True, exist_ok=True)
    run([PY, ROOT / "speech_worker.py", "install", MODEL, name], stop=stop)
    ready(name).write_text("ready", "ascii")


def windows(a, b):
    while a < b:
        end = min(b, a + 600)
        yield a, end
        if end >= b:
            return
        a = end - 15


def normalize(ranges):
    """Split overlong windows, merging overlapping speech requests first."""
    combined = []
    for a, b in sorted(ranges):
        if combined and a <= combined[-1][1] + 0.1:
            combined[-1] = (combined[-1][0], max(b, combined[-1][1]))
        else:
            combined.append((a, b))
    return [part for a, b in combined for part in windows(a, b)]


def detect(meta, lo, hi, stop, progress):
    segments = list(windows(lo, hi))
    motion = []
    sound = []
    hits = 0
    length = max(1, round((hi - lo) * HZ))
    for j, (a, b) in enumerate(segments):
        if stop.is_set():
            raise Cancelled("Scan stopped. Completed windows are saved.")
        unchanged(meta)
        path = FEATURES / (digest(["motion-v2", meta["key"], a, b]) + ".json")

        def tick(v, j=j):
            progress(
                (j + v) / len(segments),
                f"Reading picture and audio · window {j + 1} of {len(segments)}",
            )

        tick(0)
        if not path.exists():
            with tempfile.TemporaryDirectory(dir=CACHE, prefix="scan-") as d:
                part = media.analyse_chunk(meta, a, b, Path(d), False, stop, tick)
            save_json(path, part)
        else:
            hits += 1
            part = read_json(path)
        edge = round((a - lo) * HZ)
        begin = min(len(motion), edge + (30 if j else 0))
        motion[begin:] = part["m"][max(0, begin - edge) :]
        sound[begin:] = part["db"][max(0, begin - edge) :]
    unchanged(meta)
    return dict(m=motion[:length], db=sound[:length]), hits, len(segments)


def combine(tracks):
    result = []
    previous_end = -1
    for a, b, rows in sorted(tracks, key=lambda t: (t[0], t[1])):
        if b <= previous_end:
            continue
        boundary = (a + previous_end) / 2 if previous_end > a else a
        while result and mean_time(result[-1]) >= boundary:
            result.pop()
        for w in rows:
            if mean_time(w) < boundary:
                continue
            if (
                result
                and result[-1][2].casefold() == w[2].casefold()
                and abs(mean_time(w) - mean_time(result[-1])) < 0.18
                and w[0] < result[-1][1]
            ):
                continue
            result.append(w)
        previous_end = b
    return result


def mean_time(w):
    return (w[0] + w[1]) / 2


def transcribe(meta, ranges, lang, model, stop, progress):
    entries = []
    for a, b in normalize(ranges):
        name = (
            digest(
                ["speech-v3" if model == "small" else "speech-v2", model, meta["key"], lang, a, b]
            )
            + ".json"
        )
        entries.append(dict(a=a, b=b, file=str(TRANSCRIPTS / name)))
    todo = [job for job in entries if not Path(job["file"]).exists()]
    unchanged(meta)
    if todo:

        def status():
            done = sum(Path(job["file"]).exists() for job in todo)
            progress(done / len(todo), f"Transcribing speech · {done} of {len(todo)} windows ready")

        with tempfile.TemporaryDirectory(prefix="speech-", dir=CACHE) as d:
            jobfile = Path(d) / "request.json"
            save_json(jobfile, dict(jobs=todo, lang=lang, path=meta["path"]))
            run(
                [PY, ROOT / "speech_worker.py", "transcribe", MODEL, model, jobfile],
                stop=stop,
                timeout=max(1200, len(todo) * 1200),
                progress=status,
            )
    unchanged(meta)
    return [(j["a"], j["b"], read_json(Path(j["file"]))) for j in entries]


def markers(text, lo, hi):
    items = [evidence.seconds(t) for t in re.split("[,;\\s]+", text.strip()) if t]
    if any(not lo <= t < hi for t in items):
        raise ValueError("A marker is outside the selected range.")
    return items


def sidecar(value, kinds):
    if not value:
        return None
    p = Path(str(value).strip().strip('"')).expanduser().resolve(strict=True)
    if not p.is_file() or p.suffix.lower() not in kinds:
        raise ValueError(f"Choose a file ending in {' or '.join(kinds)}.")
    return p


def span_covers(ranges, c):
    """Coverage can straddle the overlap of two transcription windows."""
    left = c["start"]
    for a, b in ranges:
        if a <= left:
            left = max(left, b)
    return left >= c["end"]


def scan(meta, p, stop, progress):
    began = time.monotonic()
    CACHE.mkdir(parents=True, exist_ok=True)
    if meta:
        unchanged(meta)
    url = p.get("youtube", "").strip()
    yt = {}
    lag = media.number(p.get("lag", 3))
    if not -60 <= lag <= 60:
        raise ValueError("Choose a reasonable chat delay.")
    if url:
        if p.get("setup") is not True:
            raise ValueError("Enable YouTube tools for this scan.")
        meta, yt = youtube.load(
            url, meta, p.get("lang", ""), stop, progress, p.get("refresh") is True
        )
        outer = progress
        progress = lambda v, t: outer(0.34 + v * 0.66, t)
    if not meta and not yt:
        raise ValueError("Paste a YouTube video link or choose a local file.")
    duration = meta["duration"] if meta else yt["duration"]
    lo = evidence.seconds(p.get("lo") or 0)
    hi = evidence.seconds(p.get("hi") or duration)
    if not (0 <= lo < hi <= duration + 0.001 and hi - lo >= 1):
        raise ValueError("Check the start and end of the recording range.")
    hi = min(hi, duration)
    if not meta:
        # The audience map is useful for a manual check but can never be exported.
        return dict(
            meta=dict(name=yt["title"], duration=duration),
            youtube=youtube.status(yt),
            audience=youtube.audience_leads(yt, lo, hi, lag),
            media_missing=True,
            picks=[],
            warnings=yt["warnings"],
            words=[],
            lo=lo,
            hi=hi,
            wave=[[], []],
            cached=0,
            elapsed=round(time.monotonic() - began, 2),
            transcript=yt["caption"] or "None",
            chat=sum(v[0] for v in yt["chat"].values()),
            heat=len(yt["heat"]),
        )
    focus = p.get("mode", "deep")
    if focus not in ("smart", "deep", "signals"):
        raise ValueError("Unknown speech mode.")
    model = p.get("model", "small")
    if model not in MODELS:
        raise ValueError("Choose a supported speech model.")
    lang = p.get("lang", "")
    if not re.fullmatch(r"[a-z]{2}|", lang):
        raise ValueError("Choose a language.")
    marks = markers(p.get("markers", ""), lo, hi)
    sub = sidecar(p.get("sub"), (".srt", ".vtt"))
    cp = sidecar(p.get("chat"), (".csv", ".json", ".jsonl", ".ndjson"))
    rp = sidecar(p.get("heat"), (".csv", ".json", ".jsonl"))
    progress(0.005, "Reading stream timing and optional evidence")
    chat, heat, words = youtube.local_signals(yt, lo, hi, lag)
    if cp:
        chat = evidence.chat(cp, lo, hi, lag, stop)
    if rp:
        heat = evidence.replay(rp, lo, hi)
    if sub:
        words = [w for w in evidence.subtitles(sub) if lo <= w[0] and w[1] <= hi]
        if not words:
            raise ValueError("No subtitles inside this range. Check the timestamps.")
    caption = "Subtitles" if sub else yt.get("caption", "") if words else ""
    speech = meta["audio"] and not words and focus != "signals"
    spans = []
    warnings = list(yt.get("warnings", []))
    if url and not heat:
        warnings.append("No replay graph was available for this video.")
    if url and not chat and not any("Chat replay" in t for t in warnings):
        warnings.append("No chat replay in the selected range.")
    if meta["h"] < 360:
        warnings.append("Low-resolution input. Check sharpness before exporting.")
    if speech and not installed(model):
        if p.get("setup") is not True:
            raise ValueError(
                "Enable the one-time speech download, attach subtitles or use the picture and sound scan."
            )
        try:
            install(progress, stop, model)
        except (ValueError, OSError, TimeoutError) as ex:
            raise ValueError(
                "Speech setup could not finish. Check your internet connection or use an SRT/VTT file. "
                + str(ex)[-350:]
            ) from ex
    fraction = 0.53 if speech else 0.88
    data, hits, total = detect(meta, lo, hi, stop, lambda v, t: progress(0.07 + fraction * v, t))
    if speech:
        progress(0.61, "Looking for likely moments and sampling quieter sections")
        leads = moments.seeds(data, lo, [], chat, heat, marks)
        spans = [(lo, hi)] if focus == "deep" else moments.speech_ranges(leads, lo, hi)
        tracks = transcribe(
            meta, spans, lang, model, stop, lambda v, t: progress(0.62 + 0.26 * v, t)
        )
        words = combine(tracks)
    progress(0.955, "Finding complete exchanges and removing overlaps")
    if stop.is_set():
        raise Cancelled("Scan stopped.")
    report = {}

    def shortlist():
        return moments.rank(
            data, lo, hi, words, chat, heat, marks, framing=meta["fh"] >= 400, report=report
        )

    picks = shortlist()
    if speech:
        # Always cover the entire final edit even if a lead was outside the first pass.
        extra = [
            (max(lo, c["start"] - 1), min(hi, c["end"] + 1))
            for c in picks
            if not span_covers(normalize(spans), c)
        ]
        if extra:
            tracks += transcribe(
                meta, extra, lang, model, stop, lambda v, t: progress(0.96 + 0.03 * v, t)
            )
            words = combine(tracks)
            spans.extend(extra)
            picks = shortlist()
            covered = normalize(spans)
            picks = [c for c in picks if span_covers(covered, c)]
            report["kept"] = len(picks)
    for pick in picks:
        pick["chapter"] = next(
            (name for sec, name in reversed(yt.get("chapters", [])) if sec <= pick["peak"]), ""
        )
    if speech and any(c.get("review") for c in picks):
        warnings.append(
            "Check uncertain or repeated speech before exporting. Amber lines need review."
        )
    if not words:
        warnings.append(
            "No transcript. Add your own text, supply SRT/VTT or scan with speech enabled."
        )
    if not picks:
        warnings.append("No moment cleared both the evidence and ending checks.")
    if meta["tracks"] > 1:
        warnings.append("Using the first audio track.")
    unchanged(meta)
    return dict(
        meta=meta,
        lo=lo,
        hi=hi,
        words=words,
        picks=picks,
        wave=moments.waveform(data),
        cached=hits,
        windows=total,
        elapsed=round(time.monotonic() - began, 2),
        transcript=caption or ("Whisper " + model if speech else "None"),
        youtube=youtube.status(yt) if yt else None,
        selection=report,
        warnings=warnings,
        chat=sum(v[0] for v in chat.values()),
        heat=len(heat),
        markers=marks,
        mode=focus,
        coverage=normalize(spans) if speech else [(lo, hi)] if words else [],
    )
