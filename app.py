"""StreamCut • local single-user server. Nothing in this app posts to a platform."""

from __future__ import annotations

import argparse
import datetime
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import media
import scan
from media import CACHE, EXPORTS, ROOT, digest, number, read_json, save_json, unchanged

LOCK = threading.RLock()
CANCEL = threading.Event()
JOB = {"state": "idle"}
META = {}
LAST = CACHE / "session.json"
WEB = ROOT / "web"
SESSION = uuid.uuid4().hex
TEMP = None
PROXIES = {}


def launch(cmd, fn):
    global JOB
    with LOCK:
        if JOB["state"] == "working":
            raise ValueError("A job is already running. Wait for it or stop it first.")
        job = {
            "state": "working",
            "id": uuid.uuid4().hex,
            "kind": cmd,
            "message": "Starting",
            "fraction": 0,
        }
        JOB = job
        CANCEL.clear()

    def update(v, msg):
        with LOCK:
            job.update(fraction=max(0, min(1, v)), message=msg)

    def runner():
        try:
            result = fn(update)
            with LOCK:
                job.update(state="done", fraction=1, result=result)
        except media.Cancelled as ex:
            with LOCK:
                job.update(state="stopped", message=str(ex))
        except Exception as ex:
            with LOCK:
                job.update(state="failed", message=str(ex) or type(ex).__name__)

    threading.Thread(target=runner, daemon=True).start()
    return {"id": job["id"]}


def interval(meta, p, bounds):
    a, b = round(number(p["start"]), 3), round(number(p["end"]), 3)
    if not (bounds[0] <= a < b <= min(bounds[1], meta["duration"]) and 1 <= round(b - a, 3) <= 90):
        raise ValueError("Choose between 1 and 90 seconds inside the scanned range.")
    return a, b


def current(key):
    with LOCK:
        meta = META.get(key)
    if not meta:
        raise ValueError("Reopen the recording.")
    unchanged(meta)
    return meta


def verified(p):
    meta = current(p["key"])
    saved = read_json(LAST)
    if (
        saved.get("media_missing")
        or saved["meta"]["key"] != meta["key"]
        or p.get("scan") != saved["id"]
    ):
        raise ValueError("This selection belongs to an earlier scan. Reopen the latest results.")
    return meta, interval(meta, p, (saved["lo"], saved["hi"]))


def scan_action(meta, p, report):
    result = scan.scan(meta, p, CANCEL, report)
    result["id"] = uuid.uuid4().hex
    result["options"] = p
    if result.get("youtube"):
        # Only the canonical public video ID belongs in the saved session.
        result["options"]["youtube"] = "https://www.youtube.com/watch?v=" + result["youtube"]["id"]
    if not result.get("media_missing"):
        with LOCK:
            META[result["meta"]["key"]] = result["meta"]
    save_json(LAST, result)
    return result


def preview_action(p, report):
    meta, (a, b) = verified(p)
    name = digest([meta["key"], a, b])
    dest = TEMP / (name + ".mp4")
    if not dest.exists():
        report(0.2, "Building a small preview of this selection")
        with tempfile.TemporaryDirectory(dir=TEMP) as d:
            made = media.proxy(meta, a, b, Path(d), CANCEL)
            os.replace(made, dest)
    with LOCK:
        PROXIES[name] = dest
        for key in list(PROXIES)[:-3]:
            try:
                PROXIES[key].unlink(missing_ok=True)
                del PROXIES[key]
            except OSError:
                pass
    return {"url": "/preview/" + name}


def srt_time(t):
    s, ms = divmod(max(0, round(t * 1000)), 1000)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def srt(cues, duration):
    blocks = []
    last = 0
    for cue in cues:
        a, b = number(cue["a"]), number(cue["b"])
        text = " ".join(str(cue["text"]).replace("*", "").split())
        if not text:
            continue
        if not 0 <= a < b <= duration + 0.001 or a < last - 0.001:
            raise ValueError("Check for overlapping or out-of-range captions.")
        last = b
        blocks.append(f"{len(blocks) + 1}\n{srt_time(a)} --> {srt_time(b)}\n{text}\n")
    return "\n".join(blocks)


def listing(path):
    data = read_json(path)
    video = path.with_suffix(".mp4")
    if not video.exists() or video.stat().st_size != data["bytes"]:
        raise ValueError("Incomplete export.")
    return dict(
        name=video.name,
        size=data["bytes"],
        source=data["file"],
        start=data["start"],
        end=data["end"],
        description=data["description"],
        style=data["style"],
        srt=path.with_suffix(".srt").exists(),
        created=data["created"],
    )


def exports():
    rows = []
    for f in sorted(EXPORTS.glob("SC-*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            rows.append(listing(f))
        except (OSError, KeyError, ValueError):
            pass
        if len(rows) >= 100:
            break
    return rows


def render_action(p, report):
    meta, (a, b) = verified(p)
    frames = p.get("frames", [])
    y = int(number(p.get("y", 120)))
    if not 0 <= y <= media.H - media.STRIP:
        raise ValueError("Move the text back inside the frame.")
    if p.get("style") not in ("words", "headline", "clean"):
        raise ValueError("Choose an edit style.")
    cues = p.get("cues", [])
    subtitles = srt(cues, round(b - a, 3))
    if p["style"] == "words" and cues and not frames:
        raise ValueError("Missing caption overlay. Reload this edit.")
    key = digest(
        [
            media.VERSION,
            meta["key"],
            a,
            b,
            p["style"],
            y,
            frames,
            cues,
            str(p.get("description", ""))[:2000],
        ]
    )
    base = EXPORTS / ("SC-" + srt_time(a).replace(":", "").replace(",", "-") + "-" + key[:12])
    mp4, notes, sub = [base.with_suffix(ext) for ext in (".mp4", ".json", ".srt")]
    if notes.exists() and mp4.exists():
        try:
            result = listing(notes)
            if read_json(notes)["id"] == key:
                media.validate_export(mp4, b - a, meta["audio"])
                if subtitles and not sub.is_file():
                    sub.write_text(subtitles, encoding="utf-8")
                    result["srt"] = True
                return dict(result, reused=True)
        except (ValueError, OSError, KeyError):
            pass
    if any(f.exists() for f in (mp4, notes, sub)):
        raise ValueError(
            "An incomplete or modified export has this name. Move its files out of Exports and retry."
        )
    report(0.01, "Compositing the 9:16 edit")
    with tempfile.TemporaryDirectory(dir=TEMP, prefix="edit-") as tmp:
        folder = Path(tmp)
        rendered = media.render(
            meta,
            a,
            b,
            y,
            frames,
            folder,
            CANCEL,
            lambda x: report(0.03 + 0.91 * x, "Rendering the selected clip"),
        )
        if CANCEL.is_set():
            raise media.Cancelled("Export stopped.")
        report(0.96, "Checking the finished file")
        record = dict(
            id=key,
            version=media.VERSION,
            source_id=meta["key"],
            youtube_id=meta.get("youtube_id"),
            file=meta["name"],
            start=a,
            end=b,
            style=p["style"],
            headline=p.get("headline", ""),
            y=y,
            description=str(p.get("description", ""))[:2000],
            cues=cues,
            created=datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            bytes=rendered.stat().st_size,
        )
        save_json(folder / "note.json", record)
        if subtitles:
            (folder / "clip.srt").write_text(subtitles, encoding="utf-8")
        unchanged(meta)
        committed = []
        try:
            # Commit the note last. Only complete exports show up in the list.
            for src, dst in [
                (rendered, mp4),
                (folder / "clip.srt", sub),
                (folder / "note.json", notes),
            ]:
                if src.exists():
                    os.replace(src, dst)
                    committed.append(dst)
        except OSError:
            for item in committed:
                item.unlink(missing_ok=True)
            raise
    return listing(notes)


def pick_file(kind):
    opts = {
        "source": "*.mp4 *.mkv *.mov *.m4v *.webm",
        "sub": "*.srt *.vtt",
        "chat": "*.csv *.json *.jsonl *.ndjson",
        "heat": "*.csv *.json *.jsonl",
        "note": "*.json",
    }
    # Keep Tk on its own main thread on Windows.
    result = subprocess.run(
        [sys.executable, str(ROOT / "app.py"), "--picker", opts[kind]],
        capture_output=True,
        creationflags=media.HIDE,
    )
    if result.returncode:
        raise ValueError("Could not open a file chooser. Paste the full file path instead.")
    return {"path": result.stdout.decode("utf8")}


def command(cmd, p):
    if cmd == "pick":
        return pick_file(p["kind"])
    if cmd == "open":
        meta = media.probe(str(p["path"]).strip().strip('"'))
        with LOCK:
            META[meta["key"]] = meta
        return meta
    if cmd == "note":
        fp = scan.sidecar(p["path"], (".json",))
        if fp.stat().st_size > 65536:
            raise ValueError("Choose a small time note.")
        a, b = media.check_note(current(p["key"]), read_json(fp))
        return dict(start=a, end=b)
    if cmd == "resume":
        saved = read_json(LAST)
        meta = saved["meta"]
        if saved.get("media_missing"):
            return saved
        unchanged(meta)
        with LOCK:
            META[meta["key"]] = meta
        return saved
    if cmd == "scan":
        m = current(p["key"]) if p.get("key") else None
        return launch(cmd, lambda progress: scan_action(m, p, progress))
    if cmd == "preview":
        return launch(cmd, lambda progress: preview_action(p, progress))
    if cmd == "export":
        return launch(cmd, lambda progress: render_action(p, progress))
    if cmd == "cancel":
        CANCEL.set()
        return {}
    if cmd == "folder":
        if os.name == "nt":
            os.startfile(str(EXPORTS))
        else:
            return {"path": str(EXPORTS)}
        return {}
    raise ValueError("Unknown request.")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        )
        super().end_headers()

    def authorize(self):
        host = f"127.0.0.1:{self.server.server_port}"
        if (
            self.headers.get("Host") != host
            or self.headers.get("Origin", f"http://{host}") != f"http://{host}"
        ):
            raise ValueError("Open the local address printed by StreamCut.")
        if self.command == "POST" and self.headers.get("X-StreamCut") != SESSION:
            raise ValueError("Session expired. Reload the page.")

    def obj(self, obj, status=200):
        data = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def stream(self, path, download=False):
        n = path.stat().st_size
        a, b = 0, n - 1
        spec = self.headers.get("Range")
        if spec:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", spec)
            if not match or not any(match.groups()):
                return self.send_error(416)
            start, end = match.groups()
            a = int(start) if start else max(0, n - int(end))
            b = min(int(end), n - 1) if end and start else n - 1
            if a > b:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{n}")
                self.end_headers()
                return
        self.send_response(206 if spec else 200)
        self.send_header(
            "Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        )
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(b - a + 1))
        if spec:
            self.send_header("Content-Range", f"bytes {a}-{b}/{n}")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
        self.end_headers()
        if self.command == "HEAD":
            return
        with path.open("rb") as f:
            f.seek(a)
            left = b - a + 1
            while left:
                data = f.read(min(left, 256 * 1024))
                if not data:
                    break
                self.wfile.write(data)
                left -= len(data)

    def route(self):
        self.authorize()
        url = urlparse(self.path)
        path = url.path
        if self.command == "POST":
            size = int(self.headers.get("Content-Length", 0))
            limit = 48 * 1024**2 if path == "/api/export" else 1024**2
            if size > limit or size < 0 or self.headers.get("Transfer-Encoding"):
                raise ValueError("Request too large. Try a shorter clip.")
            p = json.loads(self.rfile.read(size) or b"{}")
            return self.obj(command(path.removeprefix("/api/"), p))
        if path in ("/", "/main.js", "/styles.css"):
            return self.stream(WEB / ("index.html" if path == "/" else path[1:]))
        if path == "/api/start":
            last = None
            if LAST.is_file():
                try:
                    last = read_json(LAST)["meta"]["name"]
                except (KeyError, ValueError):
                    pass
            return self.obj(
                dict(
                    token=SESSION,
                    speech={n: scan.installed(n) for n in scan.MODELS},
                    last=last,
                    exports=exports(),
                    folder=str(EXPORTS),
                    version=media.VERSION,
                )
            )
        if path == "/api/job":
            with LOCK:
                snapshot = JOB.copy()
            return self.obj(snapshot)
        if path == "/api/exports":
            return self.obj(exports())
        if re.fullmatch(r"/stream/[0-9a-f]{20}", path):
            return self.stream(Path(current(path[8:])["path"]))
        if re.fullmatch(r"/preview/[0-9a-f]{20}", path):
            return self.stream(PROXIES[path[9:]])
        if re.fullmatch(r"/out/SC-[a-f0-9-]+\.(mp4|srt|json)", path):
            return self.stream(EXPORTS / path[5:], url.query == "download")
        self.send_error(404)

    def do_GET(self):
        try:
            self.route()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as ex:
            self.obj({"error": str(ex)}, 400)

    do_HEAD = do_POST = do_GET


def browser(url):
    if os.name == "nt":
        for name in ("PROGRAMFILES", "LOCALAPPDATA", "PROGRAMFILES(X86)"):
            f = (
                Path(os.environ.get(name, "C:/"))
                / "BraveSoftware/Brave-Browser/Application/brave.exe"
            )
            if f.is_file():
                subprocess.Popen([str(f), url])
                return
    webbrowser.open(url)


def main():
    global TEMP
    args = argparse.ArgumentParser()
    args.add_argument("--picker")
    args.add_argument("--port", type=int, default=0)
    args.add_argument("--no-browser", action="store_true")
    opt = args.parse_args()
    if opt.picker:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        name = filedialog.askopenfilename(
            parent=root, title="Choose a local file", filetypes=[("Supported files", opt.picker)]
        )
        root.destroy()
        sys.stdout.buffer.write(name.encode("utf8"))
        return
    if not all(shutil.which(x) for x in ("ffmpeg", "ffprobe")):
        raise SystemExit("Install FFmpeg and ffprobe and put both on PATH.")
    for d in CACHE, EXPORTS:
        d.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        dir=CACHE, prefix="session-", ignore_cleanup_errors=True
    ) as temp:
        TEMP = Path(temp)
        with ThreadingHTTPServer(("127.0.0.1", opt.port), Handler) as server:
            url = f"http://127.0.0.1:{server.server_port}"
            print(
                f"\n  StreamCut   {url}\n  Keep this window open. Press Ctrl+C to stop.\n  Clips go to {EXPORTS}\n",
                flush=True,
            )
            if not opt.no_browser:
                browser(url)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                CANCEL.set()
                for _ in range(25):
                    if JOB["state"] != "working":
                        break
                    time.sleep(0.2)


if __name__ == "__main__":
    main()
