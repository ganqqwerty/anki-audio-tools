"""Check that every interactive audio case ran on the requested Anki host."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "e2e-artifacts" / "audio"
TARGETS = {
    ("Darwin", "arm64"): "macos-arm64",
    ("Darwin", "x86_64"): "macos-x86_64",
    ("Windows", "amd64"): "windows-x86_64",
}
FORMATS = ("mp3", "wav", "flac", "m4a", "aac", "oga", "ogg", "opus", "webm")
NAMES = (
    *FORMATS, "seek-wav-False", "seek-wav-True", "seek-mp3-False",
    "repeat-0", "repeat-200", "edit-gap", "resume", "pitch-full", "pitch-seek", "pitch-repeat", "pitch-stall",
)


def measurements_pass(name: str, row: dict, passes: int) -> bool:
    """Reject incomplete reports even if they have a positive status flag."""
    if name.startswith("pitch-"):
        count = {"pitch-full": 4, "pitch-seek": 3, "pitch-repeat": 8, "pitch-stall": 4}[name]
        return len(row["audioEdgesMs"]) == len(row["errorsMs"]) == count and (
            row["worstMs"] <= 80 and abs(row["medianMs"]) <= 45
        )
    content = sum(s["kind"] == "content" for s in row.get("segments", []))
    if name.startswith("repeat-"):
        return row["pass"] and row["passes"] == content == passes
    if not row["passed"]:
        return False
    if name == "resume":
        return content == 2 and abs(row["jumpMs"]) <= 70 and row["paused"]["trusted"] and row["resumed"]["trusted"]
    if name == "edit-gap":
        return len(row["gains"]) == 3 and all(abs(db + 15) < 1 for db in row["gains"])
    if name in FORMATS:
        if not all(row.get(key) for key in ("hash", "container", "codec", "analyzer", "ffmpeg", "ffprobe")):
            return False
        supported = name not in ("aac", "m4a") or row["aacExpected"]
        ready = row["readiness"] == "ready" and content == 1
        failed = row["readiness"] == "failed" and row["reason"] == "audio_error"
        return (ready if supported else failed) and abs(row["gainDb"] + 15) < 1.2 and any(
            s["kind"] == "content" for s in row["replay"]
        )
    return content == 3 and all(
        events and events[0]["type"] == "pointerdown" and events[-1]["type"] == "pointerup"
        and any(e["type"] == "pointermove" and e["buttons"] == 1 for e in events)
        and all(e["trusted"] for e in events)
        for events in (row["forward"], row["reverse"])
    )


def verify_results(directory: Path, target: str, passes: int) -> None:
    """Fail on a missing desktop case, wrong processor or stale measurements."""
    lock = hashlib.sha256((ROOT / "runtime_release.lock.json").read_bytes()).hexdigest()
    for name in NAMES:
        row = json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))
        actual = TARGETS.get((row["system"], row["arch"].lower()))
        if actual != target or not row["anki"].startswith("25.9."):
            raise ValueError(f"{name} ran on {actual} with Anki {row['anki']}")
        if row.get("runtimeLock") != lock or row.get("run") != os.environ.get("GITHUB_RUN_ID", "local"):
            raise ValueError(f"Stale report for {name}")
        if not measurements_pass(name, row, passes):
            raise ValueError(f"Missing or failed audio measurements for {name}")
    print(f"{target} passed {len(NAMES)} audio measurements")


if __name__ == "__main__":
    verify_results(RESULTS, os.environ["AQE_AUDIO_TARGET"], 100 if os.environ.get("AQE_AUDIO_SOAK") == "1" else 12)
