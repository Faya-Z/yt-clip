"""Runs exclusively in the private speech environment. No network after first setup."""

import os
import subprocess
import sys
from pathlib import Path

from media import FF, HIDE, LOCAL, read_json, save_json


def main():
    setup = sys.argv[1] == "install"
    if not setup:
        os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
    os.environ["HF_HUB_DISABLE_XET"] = "1"
    import numpy as np
    from faster_whisper import WhisperModel

    name = sys.argv[3]
    local = Path(sys.argv[2]).resolve() / name
    supplied = all((local / filename).is_file() for filename in ("config.json", "tokenizer.json", "vocabulary.txt", "model.bin"))
    model = WhisperModel(
        str(local) if supplied else name,
        device="cpu",
        compute_type="int8",
        download_root=str(Path(sys.argv[2]).resolve()),
        cpu_threads=min(4, os.cpu_count() or 2),
        local_files_only=supplied or not setup,
    )
    if setup:
        # Materialise and initialise the voice detector as well as the speech model.
        segments, _ = model.transcribe(
            np.zeros(16000, dtype=np.float32), language="en", vad_filter=True, word_timestamps=True
        )
        list(segments)
        return
    manifest = read_json(Path(sys.argv[4]))
    for job in manifest["jobs"]:
        start, end = job["a"], job["b"]
        args = (
            FF
            + LOCAL
            + [
                "-ss",
                str(start),
                "-t",
                str(end - start),
                "-i",
                manifest["path"],
                "-map",
                "0:a:0",
                "-af",
                "aresample=16000:async=1:first_pts=0",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-f",
                "f32le",
                "-",
            ]
        )
        data = subprocess.run(
            args, stdout=subprocess.PIPE, creationflags=HIDE, check=True, timeout=480
        ).stdout
        pcm = np.frombuffer(data, np.float32)
        words = []
        if pcm.size >= 1600 and np.max(np.abs(pcm)) > 0.001:
            segments, _ = model.transcribe(
                pcm,
                language=manifest["lang"] or None,
                beam_size=3 if name == "small" else 2,
                condition_on_previous_text=False,
                word_timestamps=True,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 2000 if name == "small" else 420},
                temperature=0.0,
            )
            for seg in segments:
                if seg.no_speech_prob > 0.65 and seg.avg_logprob < -0.7:
                    continue
                for w in seg.words or []:
                    a, b = round(max(start, start + w.start), 3), round(min(end, start + w.end), 3)
                    if w.word.strip() and b > a:
                        words.append([a, b, w.word.strip(), round(float(w.probability), 3)])
        save_json(Path(job["file"]), words)


if __name__ == "__main__":
    main()
