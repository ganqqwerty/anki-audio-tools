"""Measure each clip and stage constant-gain edits for one Browser note."""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from .audio_commands import build_ffmpeg_command
from .audio_processor import (
    find_ffmpeg,
    make_output_filename,
    render_external_error_message,
    resolve_output_policy,
    run_external_command,
)
from .audio_state import AudioProcessingConfig
from .batch_operation_types import BatchNoteResult, BatchNoteSnapshot
from .error_codes import AQE_AUDIO_PROCESSING_FAILED, format_coded_message
from .errors import AudioProcessingError
from .media_paths import existing_media_file_path
from .sound_refs import (
    SoundReference,
    find_sound_references,
    is_supported_audio_filename,
    replace_sound_reference,
)

logger = logging.getLogger(__name__)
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


def render_normalized(source: Path, config: AudioProcessingConfig, directory: Path) -> tuple[Path | None, str]:
    """Analyze with short-clip padding, then render the unpadded original once."""
    ffmpeg = find_ffmpeg(config.ffmpeg_path)
    log = _run((
        str(ffmpeg), "-hide_banner", "-nostats", "-xerror", "-i", str(source),
        "-vn", "-af", _ANALYSIS, "-f", "null", "-",
    ))
    report = json.loads(log[log.rfind("{"):log.rfind("}") + 1])
    gain, reason = gain_from_report(report)
    if not gain:
        return None, reason
    output = directory / make_output_filename(source.name, output_format=config.output_format)
    policy = resolve_output_policy(source, config, output_path=output)
    _run(build_ffmpeg_command(ffmpeg, source, f"volume={gain:.2f}dB", output, policy.codec_args))
    return output, f"{gain:+.2f} dB {reason}".strip()


def _replacements(
    note: BatchNoteSnapshot,
    refs: list[tuple[str, SoundReference]],
    saved: dict[str, str],
) -> dict[str, str]:
    updates: dict[str, str] = {}
    for field, ref in reversed(refs):
        if ref.filename in saved:
            html = updates.get(field, note.fields[field])
            updates[field] = replace_sound_reference(html, ref, saved[ref.filename])
    return updates


def _selected_markers(note: BatchNoteSnapshot, fields: tuple[str, ...]) -> list[tuple[str, SoundReference]]:
    return [
        (field, ref)
        for field in fields if field in note.fields
        for ref in find_sound_references(note.fields[field])
    ]


def normalize_note(
    note: BatchNoteSnapshot,
    fields: tuple[str, ...],
    media_dir: Path,
    config: AudioProcessingConfig,
    media_writer: Callable[[str, bytes], str],
) -> BatchNoteResult:
    """Stage all clips before writing media and return a single guarded note update."""
    refs = _selected_markers(note, fields)
    if not refs:
        return BatchNoteResult(note.note_id, "skipped", "No sound markers in selected fields.")
    staged: dict[str, tuple[Path | None, str]] = {}
    details: list[str] = []
    current = ""
    try:
        with TemporaryDirectory(prefix="aqe_normalize_") as directory:
            for field, ref in refs:
                current = f"{field} / {ref.filename}"
                if ref.filename not in staged:
                    staged[ref.filename] = _stage_clip(ref.filename, media_dir, config, Path(directory))
                details.append(f"{current} ({staged[ref.filename][1]})")
            saved = {}
            for current, (path, _) in staged.items():
                if path is not None:
                    saved[current] = media_writer(path.name, path.read_bytes())
    except Exception as exc:
        logger.exception("Normalization failed for note %s, %s", note.note_id, current)
        message = format_coded_message(AQE_AUDIO_PROCESSING_FAILED, f"{current}: {exc}")
        return BatchNoteResult(note.note_id, "failed", message)
    updates = _replacements(note, refs, saved)
    return BatchNoteResult(
        note.note_id, "written" if updates else "skipped", ", ".join(details),
        field_updates=updates, original_field_html={field: note.fields[field] for field in updates},
        audio_filename=refs[-1][1].filename,
    )


def _stage_clip(
    filename: str, media_dir: Path, config: AudioProcessingConfig, directory: Path,
) -> tuple[Path | None, str]:
    if not is_supported_audio_filename(filename):
        return None, "unsupported format"
    source = existing_media_file_path(media_dir, filename)
    if source is None:
        raise FileNotFoundError(filename)
    return render_normalized(source, config, directory)
