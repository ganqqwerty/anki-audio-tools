"""Synthetic audio references and independent release measurements."""

from __future__ import annotations

import hashlib
import json
import locale
import os
import platform
import subprocess
from functools import cache
from importlib.metadata import version
from pathlib import Path

from PyQt6.QtCore import qVersion
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWebEngineCore import qWebEngineVersion
from tests.media_oracles import decode_mono_f32, probe_audio, window_rms

from e2e.audible_audio_capture import AUDIBLE_FIXTURE_DIR, AUDIBLE_SOURCE_NAME, ROOT
from e2e.conftest import import_runtime_addon_module

CODECS = {
    "wav": "pcm_s16le", "mp3": "mp3", "ogg": "vorbis", "oga": "vorbis",
    "opus": "opus", "webm": "opus", "flac": "flac", "aac": "aac", "m4a": "aac",
}
ENCODERS = {
    "oga": ["-ac", "2", "-c:a", "libvorbis", "-b:a", "128k"],
    "opus": ["-c:a", "libopus", "-b:a", "128k"],
    "webm": ["-c:a", "libopus", "-b:a", "128k"],
    "flac": ["-c:a", "flac"],
    "aac": ["-c:a", "aac", "-f", "adts"],
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_reference(directory: Path, ffmpeg: Path, extension: str) -> Path:
    """Use the committed encoding or render from the lossless time code."""
    path = directory / f"Grüße 音 50% #1.{extension}"
    if extension in ENCODERS:
        subprocess.run([
            str(ffmpeg), "-v", "error", "-xerror", "-i", str(AUDIBLE_FIXTURE_DIR / AUDIBLE_SOURCE_NAME),
            *ENCODERS[extension], str(path),
        ], check=True, timeout=30)
    else:
        path.write_bytes((AUDIBLE_FIXTURE_DIR / f"addressable-timecode.{extension}").read_bytes())
    return path


@cache
def _tool_version(binary: Path) -> str:
    result = subprocess.run([str(binary), "-version"], check=True, capture_output=True, timeout=10)
    return result.stdout.decode("utf-8", errors="replace").splitlines()[0]


def verify_media(path: Path, ffmpeg: Path, codec: str, *, report: dict | None = None):
    """Reject wrong encoding and silent sections even if duration is plausible."""
    ffprobe = import_runtime_addon_module(".audio_processor").find_ffprobe(ffmpeg)
    info = probe_audio(ffprobe, path)
    assert info.codec == codec
    assert info.channels in (1, 2), info
    if report is not None:
        extension = report["extension"]
        expected = {"oga": "ogg", "opus": "ogg"}.get(extension, extension)
        assert expected in info.container.split(","), info
        assert info.channels == (2 if extension == "oga" else 1), info
        assert info.sample_rate == 48000, info
        report.update(container=info.container, channels=info.channels, inputRate=info.sample_rate,
                      ffmpeg=_tool_version(ffmpeg), ffprobe=_tool_version(ffprobe))
    samples = decode_mono_f32(ffmpeg, path)
    assert abs(len(samples) / 48000 - 10) < 0.15, info
    for start in (0.25, 4, 6, 9):
        assert window_rms(samples, start_s=start, end_s=start + 0.5) > 0.005, (path, info, start)
    return samples


def expects_aac() -> bool:
    """Use the runner's declared baseline. A capability change requires review."""
    baseline = os.environ.get("AQE_WEBVIEW_AAC", "unsupported")
    assert baseline in ("supported", "unsupported"), baseline
    return baseline == "supported"


def record_result(name: str, data: dict) -> None:
    """Write per-test files to keep parallel shards independent."""
    root = ROOT / "e2e-artifacts" / "audio"
    root.mkdir(parents=True, exist_ok=True)
    screen = QGuiApplication.primaryScreen()
    row = {
        "locale": locale.getlocale(), "pixelRatio": screen.devicePixelRatio(), "refreshHz": screen.refreshRate(),
        "aacExpected": expects_aac(), "run": os.environ.get("GITHUB_RUN_ID", "local"),
        "system": platform.system(), "arch": platform.machine(), "anki": version("aqt"),
        "qt": qVersion(), "webengine": qWebEngineVersion(), "seed": os.environ.get("DEV_E2E_RANDOM_SEED", "fixed"),
        "runtimeLock": digest(ROOT / "runtime_release.lock.json"), **data,
    }
    (root / f"{name}.json").write_text(json.dumps(row, indent=2), encoding="utf-8")
