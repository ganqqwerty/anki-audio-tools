"""Measure each clip and stage constant-gain edits for one Browser note."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from .audio_normalization import gain_from_report, render_normalized
from .audio_state import AudioProcessingConfig
from .batch_operation_types import BatchNoteResult, BatchNoteSnapshot
from .error_codes import AQE_AUDIO_PROCESSING_FAILED, format_coded_message
from .media_paths import existing_media_file_path
from .sound_refs import (
    SoundReference,
    find_sound_references,
    is_supported_audio_filename,
    replace_sound_reference,
)

logger = logging.getLogger(__name__)

__all__ = ["gain_from_report", "normalize_note", "render_normalized"]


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
