"""Normalise optional local sources. Chat bodies and names never go into the result."""

import csv
import html
import json
import re

from media import number

TIME = re.compile(
    r"((?:\d+:)?\d{1,2}:\d{2}(?:[.,]\d+)?)\s*-->\s*((?:\d+:)?\d{1,2}:\d{2}(?:[.,]\d+)?)"
)
REACT = re.compile(
    r"\b(lol+|lmao+|lmfao+|wtf|omg|pog\w*|kekw|clip(?:ped)?|no+ way|wow|crazy|gg|haha\w*|bruh|sheesh|xdd+|w{2,})\b|[😂💀😭🤣🔥😱]",
    re.I,
)


def seconds(value):
    parts = str(value).strip().replace(",", ".").split(":")
    if not 1 <= len(parts) <= 3:
        raise ValueError("Use seconds or hh:mm:ss for each time.")
    return round(sum(number(p) * 60**i for i, p in enumerate(reversed(parts))), 3)


def subtitles(path):
    if path.stat().st_size > 64 * 1024**2:
        raise ValueError("Subtitle track is too large.")
    blocks = re.split(r"\n[ \t]*\n", path.read_text("utf-8-sig", errors="replace"))
    result = []
    for block in blocks:
        hit = TIME.search(block)
        if not hit:
            continue
        start, end = map(seconds, hit.groups())
        body = "\n".join(block[hit.end() :].splitlines()[1:])
        body = html.unescape(re.sub(r"<[^>]*>|\{\\[^}]*\}", "", body))
        tokens = body.split()
        if not tokens or end <= start:
            continue
        # WebVTT auto-captions can repeat the last displayed line on the following cue.
        prev = [w[2] for w in result[-18:]] if result and start <= result[-1][1] + 0.15 else []
        if path.suffix.lower() == ".vtt":
            for n in range(min(len(prev), len(tokens)), 1, -1):
                if prev[-n:] == tokens[:n]:
                    tokens = tokens[n:]
                    break
        if not tokens:
            continue
        start = max(start, result[-1][1] if result else 0)
        if end <= start:
            continue
        total = sum(max(2, len(w)) for w in tokens)
        rate = (end - start) / total
        for token in tokens:
            t = start + rate * max(2, len(token))
            result.append([round(start, 3), round(t, 3), token, None])
            start = t
    if not result:
        raise ValueError("No timed subtitles found. Use an SRT or WebVTT track.")
    return result


def objects(path, keys):
    """Iterate CSV, JSONL or a JSON array (including nested uncompressed comments arrays)."""
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as f:
        if path.suffix.lower() == ".csv":
            for row in csv.DictReader(f):
                yield {str(k).strip().lower(): v for k, v in row.items()}
            return
        if path.suffix.lower() in (".jsonl", ".ndjson") or path.name.lower().endswith(
            ".live_chat.json"
        ):
            for line in f:
                if line.strip():
                    yield json.loads(line)
            return
        buf = f.read(65536)
        if buf.lstrip().startswith("["):
            buf = buf[buf.index("[") + 1 :]
        else:
            pattern = re.compile(r'"(?:' + "|".join(keys) + r')"\s*:\s*\[')
            match = pattern.search(buf)
            while not match and len(buf) < 8 * 1024 * 1024:
                part = f.read(65536)
                if not part:
                    break
                buf += part
                match = pattern.search(buf)
            if not match:
                raise ValueError("Expected a JSON array or a CSV with timestamps.")
            buf = buf[match.end() :]
        decoder = json.JSONDecoder()
        while True:
            # Consume many rows per block and keep only unfinished records.
            i = 0
            while True:
                while i < len(buf) and buf[i] in "\n\r\t ,":
                    i += 1
                if i >= len(buf):
                    break
                if buf[i] == "]":
                    return
                try:
                    obj, i = decoder.raw_decode(buf, i)
                except json.JSONDecodeError:
                    break
                yield obj
            part = f.read(65536)
            if not part or len(buf) - i > 8 * 1024**2:
                raise ValueError("Incomplete JSON. Check the supplied data file.")
            buf = buf[i:] + part


def chat_row(row):
    if "replayChatItemAction" in row:
        item = row["replayChatItemAction"]
        for act in item.get("actions", []):
            msg = (
                act.get("addChatItemAction", {}).get("item", {}).get("liveChatTextMessageRenderer")
            )
            if msg:
                body = " ".join(
                    str(r.get("text") or r.get("emoji", {}).get("emojiId", ""))
                    for r in msg.get("message", {}).get("runs", [])
                )
                yield (
                    number(item["videoOffsetTimeMsec"]) / 1000,
                    msg.get("authorExternalChannelId", ""),
                    body,
                )
        return
    t = next(
        (
            row[k]
            for k in (
                "time",
                "seconds",
                "timestamp",
                "offset",
                "time_in_seconds",
                "content_offset_seconds",
            )
            if k in row
        ),
        None,
    )
    if t is None:
        return
    u = row.get("commenter") or row.get("author") or row.get("user") or row.get("username") or ""
    if isinstance(u, dict):
        u = u.get("_id") or u.get("id") or u.get("name") or u.get("display_name") or ""
    txt = row.get("message") or row.get("text") or ""
    if isinstance(txt, dict):
        txt = txt.get("body", "")
    yield seconds(t), str(u), str(txt)


MAX_TRACKED_CHAT_USERS = 8192


def chat(path, lo, hi, lag, stop=None, *, rows=None):
    # Bounded per-bin sets. Every user can contribute at most twice in a 3s bin.
    bins = {}
    for index, row in enumerate(objects(path, ["comments", "messages"]) if rows is None else rows):
        if index % 8192 == 0 and stop and stop.is_set():
            from media import Cancelled

            raise Cancelled("Scan stopped.")
        for t, uid, txt in chat_row(row):
            if not lo <= t - lag < hi:
                continue
            k = int((t - lag - lo) // 3)
            seen, counts = bins.setdefault(k, ({}, [0, 0, 0]))
            if uid:
                key = hash(uid)
                if seen.get(key, 0) >= 2:
                    continue
                if key not in seen:
                    # Once the per-bin bound is reached, do not falsely count
                    # an untracked author as a new distinct user on every message.
                    if len(seen) >= MAX_TRACKED_CHAT_USERS:
                        continue
                    counts[1] += 1
                seen[key] = seen.get(key, 0) + 1
            else:
                # Unknown authors share a single two-message allowance. Do not
                # let a flood gain weight from high-diversity adjacent bins.
                if seen.get(None, 0) >= 2:
                    continue
                seen[None] = seen.get(None, 0) + 1
            counts[0] += 1
            # Only attributable reactions can increase the reaction-share signal.
            if uid:
                counts[2] += int(bool(REACT.search(txt[:400])))
    if not bins:
        raise ValueError("No chat messages matched this time range. Use stream-relative seconds.")
    return {k: v[1] for k, v in bins.items()}


def replay(path, lo, hi):
    points = []
    for row in objects(path, ["heatmap", "markers", "points"]):
        if isinstance(row, list):
            t, v = row[:2]
        else:
            t = row.get("time", row.get("seconds", row.get("start_time")))
            if t is None:
                continue
            t = seconds(t)
            if "end_time" in row:
                t = (t + seconds(row["end_time"])) / 2
            v = row.get("value", row.get("score", row.get("intensity")))
        if lo <= seconds(t) < hi and v is not None:
            points.append((seconds(t), number(v)))
    if not points:
        raise ValueError("No replay points matched. Use time,value in seconds.")
    return sorted(points)


def partial_chat(path, duration):
    """Read complete NDJSON records from an interrupted yt-dlp replay.

    Stop at a malformed row, never count a truncated message, and report only
    the last observed timestamp (not proof of continuous coverage). No raw
    message or author data leaves this function.
    """
    stats = {"status": "partial", "records": 0, "last_observed_seconds": None,
             "invalid_tail": False, "source_bytes": path.stat().st_size}
    def prefix():
        with path.open("rb") as f:
            while True:
                line = f.readline(4 * 1024**2 + 1)
                if not line:
                    break
                if len(line) > 4 * 1024**2:
                    stats["invalid_tail"] = True
                    break
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                    if not isinstance(row, dict):
                        raise ValueError("not a record")
                except (ValueError, UnicodeError):
                    stats["invalid_tail"] = True
                    break
                stats["records"] += 1
                try:
                    t = number(row.get("replayChatItemAction", {}).get("videoOffsetTimeMsec"))/1000
                    if 0 <= t <= duration:
                        stats["last_observed_seconds"] = max(t, stats["last_observed_seconds"] or 0)
                except (ValueError, TypeError, AttributeError):
                    pass
                # Validate the shape before allowing the existing aggregator to
                # process it. Bad records are not silently treated as empty bins.
                try:
                    list(chat_row(row))
                except (ValueError, TypeError, KeyError, AttributeError):
                    stats["invalid_tail"] = True
                    break
                yield row
    try:
        bins = chat(path, 0, duration, 0, rows=prefix())
    except ValueError:
        bins = {}
    return bins, stats
