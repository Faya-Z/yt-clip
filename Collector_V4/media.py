"""Local media I/O. Only the selected short edit is encoded at full resolution."""

from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess as sp
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOME = Path(os.environ.get("CLIPS_HOME", ROOT)).resolve()
CACHE, EXPORTS = HOME / "workspace", HOME / "Exports"
HIDE = getattr(sp, "CREATE_NO_WINDOW", 0)
FORMATS = (".mp4", ".mov", ".m4v", ".mkv", ".webm")
FF = [
    "ffmpeg",
    "-nostdin",
    "-hide_banner",
    "-loglevel",
    "error",
    "-y",
    "-filter_threads",
    "2",
    "-filter_complex_threads",
    "2",
]
LOCAL = ["-protocol_whitelist", "file", "-threads", "3"]
HZ = 4
W, H, STRIP = 720, 1280, 240
VERSION = "1.1.0"


def pip_source_args():
    """Explicit wheelhouse for offline setup; never fall back to the network."""
    configured = os.environ.get("STREAMCUT_WHEELHOUSE")
    if not configured:
        return []
    folder = Path(configured).expanduser().resolve()
    if not folder.is_dir() or not any(folder.glob("*.whl")):
        raise ValueError("STREAMCUT_WHEELHOUSE must point to a folder containing compatible wheels.")
    return ["--no-index", "--find-links", str(folder)]


def digest(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, allow_nan=False, ensure_ascii=False).encode()
    ).hexdigest()[:20]


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(".write-" + uuid.uuid4().hex)
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=1), "utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def read_json(path):
    return json.loads(path.read_text("utf-8"))


def number(x):
    v = float(x)
    if not math.isfinite(v):
        raise ValueError("Enter a valid time in seconds or minutes and seconds.")
    return v


class Cancelled(Exception):
    pass


def run(cmd, cwd=None, stop=None, timeout=1200, progress=None):
    """No shell. Poll for cancellation without blocking on FFmpeg output pipes."""
    with tempfile.TemporaryFile() as log:
        p = sp.Popen(
            [str(v) for v in cmd],
            cwd=cwd,
            stdin=sp.DEVNULL,
            stdout=log,
            stderr=sp.STDOUT,
            creationflags=HIDE,
        )
        t = time.monotonic()
        try:
            while p.poll() is None:
                if stop and stop.is_set():
                    raise Cancelled("Stopped. Completed scan windows are saved.")
                if time.monotonic() - t > timeout:
                    raise TimeoutError("This step timed out. Try a shorter selection.")
                if progress:
                    progress()
                time.sleep(0.15)
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
        if p.returncode:
            log.seek(max(0, log.tell() - 1500))
            raise ValueError(
                log.read().decode("utf-8", "replace").strip()
                or "Media processing failed. Check the input file."
            )


def stamp(path):
    s = path.stat()
    return dict(path=str(path), size=s.st_size, mtime=str(s.st_mtime_ns))


def probe(path):
    path = Path(path).resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in FORMATS:
        raise ValueError("Select an MP4, MOV, M4V, MKV or WebM recording.")
    before = stamp(path)
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-protocol_whitelist",
        "file",
        "-show_streams",
        "-show_format",
        "-of",
        "json",
        path,
    ]
    raw = sp.run(cmd, capture_output=True, creationflags=HIDE, timeout=45)
    if raw.returncode:
        raise ValueError("Could not read this file. Check that recording has finished.")
    info = json.loads(raw.stdout)
    if not {"mov", "mp4", "matroska", "webm"}.intersection(
        info["format"]["format_name"].split(",")
    ):
        raise ValueError("Use a local MP4, MOV, MKV or WebM recording.")
    videos = [
        s
        for s in info["streams"]
        if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")
    ]
    audio = [s for s in info["streams"] if s["codec_type"] == "audio"]
    if not videos:
        raise ValueError("No picture track found.")
    v = videos[0]
    dur = number(v.get("duration") or info["format"].get("duration", 0))
    if dur < 1:
        raise ValueError("The recording must last at least one second.")
    if v.get("color_transfer") in ("smpte2084", "arib-std-b67"):
        raise ValueError("This file uses HDR. Please use an SDR version to preserve its colours.")
    width, height = v["width"], v["height"]
    sar = v.get("sample_aspect_ratio", "")
    if re.fullmatch(r"[1-9]\d*:[1-9]\d*", sar):
        a, b = map(int, sar.split(":"))
        width = round(width * a / b)
    rot = next((int(d["rotation"]) for d in v.get("side_data_list", []) if "rotation" in d), 0)
    if rot % 180:
        width, height = height, width
    scale = min(W / width, H / height)
    fw, fh = [max(2, round(a * scale / 2) * 2) for a in (width, height)]
    if stamp(path) != before:
        raise ValueError("Source changed while opening it. Finish recording first.")
    return dict(
        **before,
        key=digest(before),
        name=path.name,
        duration=round(dur, 3),
        w=width,
        h=height,
        fw=fw,
        fh=fh,
        audio=bool(audio),
        codec=v["codec_name"],
        audio_codec=audio[0]["codec_name"] if audio else "",
        tracks=len(audio),
    )


def unchanged(meta):
    try:
        if all(meta[k] == v for k, v in stamp(Path(meta["path"])).items()):
            return
    except OSError:
        pass
    raise ValueError("Recording moved or changed. Open it again and rescan.")


def check_note(meta, note):
    if not note:
        return None
    if (
        note.get("version") != 1
        or note.get("source") != meta["name"]
        or str(note.get("modified_ns")) != meta["mtime"]
        or note.get("bytes") != meta["size"]
    ):
        raise ValueError("The time note belongs to a different or changed recording.")
    a, b = number(note["start_seconds"]), number(note["end_seconds"])
    if not 0 <= a < b <= meta["duration"] + 0.002:
        raise ValueError("This note is outside the recording.")
    return round(a, 3), min(round(b, 3), meta["duration"])


def read_metrics(path, key):
    prefix = "lavfi." + key + "="
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if line.startswith(prefix):
                x = float(line[len(prefix) :])
                yield round(x if math.isfinite(x) else -96, 2)


def analyse_chunk(meta, start, end, folder, pcm, stop, update):
    """One demux per window. FFmpeg streams 4 Hz scene and audio features to disk."""
    unchanged(meta)
    length = round(end - start, 3)
    cmd = (
        FF
        + ["-progress", "progress.txt", "-stats_period", "0.5"]
        + LOCAL
        + [
            "-ss",
            start,
            "-t",
            length,
            "-i",
            meta["path"],
            "-map",
            "0:V:0",
            "-vf",
            "fps=4,scale=96:54:flags=fast_bilinear,format=yuv420p,signalstats,"
            "metadata=mode=print:file=visual.txt",
            "-f",
            "null",
            "-",
        ]
    )
    if meta["audio"]:
        cmd += [
            "-map",
            "0:a:0",
            "-af",
            "aresample=16000:async=1:first_pts=0,aformat=channel_layouts=mono,"
            "asetnsamples=n=4000:p=0,astats=metadata=1:reset=1:measure_perchannel=none:"
            "measure_overall=RMS_level,ametadata=mode=print:key=lavfi.astats.Overall.RMS_level:"
            "file=volume.txt",
        ]
        cmd += ["-f", "s16le", "chunk.pcm"] if pcm else ["-f", "null", "-"]
    run(cmd, folder, stop, progress=lambda: update(progress_at(folder, length)))
    unchanged(meta)
    y, u, v = [list(read_metrics(folder / "visual.txt", "signalstats." + c + "DIF")) for c in "YUV"]
    if len(y) < max(1, int(length * HZ * 0.9) - 1):
        raise ValueError("The video ended early. Try a shorter range or check the recording.")
    motion = [round(min(200, yy + 0.32 * (uu + vv)), 2) for yy, uu, vv in zip(y, u, v)]
    rms = (
        list(read_metrics(folder / "volume.txt", "astats.Overall.RMS_level"))
        if meta["audio"]
        else []
    )
    return dict(m=motion, db=(rms + [-96.0] * len(motion))[: len(motion)])


def progress_at(folder, seconds):
    try:
        lines = (folder / "progress.txt").read_text("ascii", errors="ignore")
        cuts = re.findall(r"out_time_us=(\d+)", lines)
        if cuts:
            return min(1, int(cuts[-1]) / 1e6 / seconds)
    except OSError:
        pass
    return 0


def validate_export(path, duration, audio, shape=(W, H)):
    info = probe(path)
    if (
        abs(info["duration"] - duration) > 0.18
        or (info["w"], info["h"]) != shape
        or info["codec"] != "h264"
        or info["audio"] != audio
        or (audio and info["audio_codec"] != "aac")
    ):
        raise ValueError("The output failed picture, duration or audio checks. No clip was saved.")
    return info


def proxy(meta, a, b, folder, stop):
    """Browser compatibility preview, capped to the current selection."""
    unchanged(meta)
    out = folder / "preview.mp4"
    run(
        FF
        + LOCAL
        + [
            "-ss",
            a,
            "-t",
            round(b - a, 3),
            "-i",
            meta["path"],
            "-map",
            "0:V:0",
            "-map",
            "0:a:0?",
            "-vf",
            "scale=640:640:force_original_aspect_ratio=decrease:"
            "force_divisible_by=2,setsar=1,fps=24",
            "-c:v",
            "libx264",
            "-threads",
            "3",
            "-preset",
            "veryfast",
            "-crf",
            "24",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            out,
        ],
        stop=stop,
    )
    unchanged(meta)
    return out


def write_strip(folder, frames, duration):
    """The preview canvas supplies transparent PNG strips. Only numeric names enter FFconcat."""
    if not frames:
        return False
    if len(frames) > 420:
        raise ValueError("Too many caption changes. Shorten your edit.")
    prev = -1
    lines = ["ffconcat version 1.0"]
    for i, frame in enumerate(frames):
        t = round(number(frame["at"]), 3)
        if not (prev < t < duration and (i or t == 0)):
            raise ValueError("Check caption timing.")
        raw = base64.b64decode(frame["png"], validate=True)
        if (
            len(raw) > 550000
            or raw[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
            or struct.unpack(">II", raw[16:24]) != (W, STRIP)
        ):
            raise ValueError("Invalid overlay size.")
        name = f"t{i:04}.png"
        (folder / name).write_bytes(raw)
        if i:
            lines.append(f"duration {t - prev:.3f}")
        lines.extend([f"file {name}", "option framerate 1000"])
        prev = t
    lines.append(f"duration {duration - prev:.3f}")
    (folder / "titles.txt").write_text("\n".join(lines) + "\n", encoding="ascii")
    return True


def render(meta, a, b, y, frames, folder, stop, update):
    unchanged(meta)
    dur = round(b - a, 3)
    if shutil.disk_usage(folder).free < (64 + dur * 1.8) * 1048576:
        raise ValueError("Low free space. Free some disk space or choose a shorter clip.")
    cmd = (
        FF
        + ["-progress", "progress.txt", "-stats_period", "0.4"]
        + LOCAL
        + ["-ss", a, "-t", dur, "-i", meta["path"]]
    )
    fw, fh = meta["fw"], meta["fh"]
    graph = "[0:V:0]fps=30,setsar=1,format=yuv420p,"
    if (fw, fh) != (W, H):
        graph += (
            f"split=2[back][front];[back]scale=180:320:force_original_aspect_ratio=increase,"
            f"crop=180:320,boxblur=10:2,scale={W}:{H},setsar=1[bg];"
            f"[front]scale={fw}:{fh}:flags=lanczos,setsar=1[fg];"
            f"[bg][fg]overlay={(W - fw) // 2}:{(H - fh) // 2}:shortest=1"
        )
    else:
        graph += f"scale={W}:{H}:flags=lanczos,setsar=1"
    if write_strip(folder, frames, dur):
        cmd += ["-protocol_whitelist", "file", "-f", "concat", "-safe", "0", "-i", "titles.txt"]
        graph += f"[base];[1:v]format=rgba[art];[base][art]overlay=0:{int(y)}:eof_action=repeat"
    graph += ",format=yuv420p[pic]"
    cmd += [
        "-filter_complex",
        graph,
        "-map",
        "[pic]",
        "-map",
        "0:a:0?",
        "-t",
        dur,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-threads",
        "4",
        "-crf",
        "18",
        "-maxrate",
        "9M",
        "-bufsize",
        "18M",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-movflags",
        "+faststart",
        "clip.mp4",
    ]
    run(cmd, folder, stop, progress=lambda: update(progress_at(folder, dur)))
    output = folder / "clip.mp4"
    validate_export(output, dur, meta["audio"])
    unchanged(meta)
    return output
