"""Measure perceived loudness and cap constant gain for presets and batch edits."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from .audio_commands import build_ffmpeg_command
from .audio_external import render_external_error_message, run_external_command
from .audio_output_policy import resolve_output_policy
from .audio_rendering import make_output_filename
from .audio_state import AudioProcessingConfig
from .audio_tools import find_ffmpeg
from .errors import AudioProcessingError

_TARGET_LUFS = -16
_PEAK_DBTP = -1.5
_MAX_BOOST_DB = 12
_ANALYSIS = f"apad=whole_dur=0.4,loudnorm=I={_TARGET_LUFS}:TP={_PEAK_DBTP}:print_format=json"


def gain_from_report(report: dict[str, Any]) -> tuple[float, str]:
    """Return the fixed gain and the reason it was limited or skipped."""
    try:
        loudness = float(report["input_i"])
        peak = float(report["input_tp"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Invalid FFmpeg loudness report.") from exc
    if loudness == -math.inf:
        return 0, "silence or unmeasurable loudness"
    if not math.isfinite(loudness) or not math.isfinite(peak):
        raise ValueError("Invalid loudness or true peak.")
    requested = _TARGET_LUFS - loudness
    allowance = _PEAK_DBTP - peak
    gain = min(requested, allowance, _MAX_BOOST_DB)
    reason = ""
    if gain < requested:
        reason = "peak limited" if gain == allowance else "boost limited"
    if abs(gain) < 0.5 and allowance >= 0:
        return 0, reason or "already matched"
    return gain, reason


def _run(command: tuple[str, ...]) -> str:
    result = run_external_command(command, "Could not start FFmpeg.")
    if result.returncode:
        raise AudioProcessingError(render_external_error_message(result, "Normalization failed."))
    return result.stderr


def measure_normalization_gain(source: Path, config: AudioProcessingConfig) -> tuple[float, str]:
    """Measure loudness and true peak, padding only the analysis of clips shorter than 400 ms."""
    ffmpeg = find_ffmpeg(config.ffmpeg_path)
    log = _run((
        str(ffmpeg), "-hide_banner", "-nostats", "-xerror", "-i", str(source),
        "-vn", "-af", _ANALYSIS, "-f", "null", "-",
    ))
    report = json.loads(log[log.rfind("{"):log.rfind("}") + 1])
    return gain_from_report(report)


def render_normalized(source: Path, config: AudioProcessingConfig, directory: Path) -> tuple[Path | None, str]:
    """Apply measured constant gain to the unpadded original, skipping unchanged clips."""
    gain, reason = measure_normalization_gain(source, config)
    if not gain:
        return None, reason
    output = directory / make_output_filename(source.name, output_format=config.output_format)
    render_measured_gain(source, config, gain, output)
    return output, f"{gain:+.2f} dB {reason}".strip()


def render_measured_gain(source: Path, config: AudioProcessingConfig, gain: float, output: Path) -> None:
    """Apply the measured gain without manual volume or trim limits."""
    ffmpeg = find_ffmpeg(config.ffmpeg_path)
    policy = resolve_output_policy(source, config, output_path=output)
    _run(build_ffmpeg_command(ffmpeg, source, f"volume={gain:.2f}dB", output, policy.codec_args))
