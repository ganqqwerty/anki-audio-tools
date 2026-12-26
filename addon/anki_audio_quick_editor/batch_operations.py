"""Import-safe batch operation planning and per-note execution."""

from __future__ import annotations

import html
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .audio_operations import (
    OP_GRAPH,
    OP_NORMALIZE_VOLUME,
    OP_PRESET,
    is_transform_operation,
)
from .audio_processor import (
    render_audio,
    render_converted_audio,
    render_declick_audio,
    render_dereverb_audio,
    render_dialogue_audio,
    render_dpdfnet_audio,
    render_noise_reduced_audio,
    render_rnnoise_audio,
    render_size_reduced_audio,
    render_voice_only_audio,
)
from .audio_state import AudioProcessingConfig
from .batch_normalization import normalize_note
from .batch_operation_processing import (
    BatchOperationDeps,
    process_graph_operation,
    process_transform_operation,
)
from .batch_operation_types import (
    BatchNoteResult,
    BatchNoteSnapshot,
    BatchRunRequest,
    FieldGroup,
)
from .batch_operations_helpers import render_batch_denoise, skipped_batch_note
from .batch_processing_presets import process_preset_operation
from .diagnostics_runtime import new_operation_id, record_breadcrumb
from .error_codes import AQE_MEDIA_REFERENCED_AUDIO_MISSING, format_coded_message
from .errors import AudioQuickEditorError
from .media_paths import existing_media_file_path
from .prosody_cache import analyze_prosody_cached
from .sound_refs import (
    SoundReference,
    find_sound_references,
    safe_media_basename,
    select_first_sound_reference,
)

MediaWriter = Callable[[str, bytes], str]
NowProvider = Callable[[], datetime]
logger = logging.getLogger(__name__)
__all__ = [
    "BatchNoteResult",
    "BatchNoteSnapshot",
    "BatchRunRequest",
    "FieldGroup",
    "MediaWriter",
    "NowProvider",
    "analyze_prosody_cached",
    "append_image_reference",
    "field_groups_for_notes",
    "first_audio_filename",
    "process_note_batch_operation",
    "render_audio",
    "render_converted_audio",
    "render_declick_audio",
    "render_dereverb_audio",
    "render_dialogue_audio",
    "render_dpdfnet_audio",
    "render_noise_reduced_audio",
    "render_rnnoise_audio",
    "render_size_reduced_audio",
    "render_voice_only_audio",
    "unique_note_ids",
]


@dataclass(frozen=True)
class _BatchAudioSource:
    source_html: str
    source_path: Path
    selection: SoundReference
    audio_filename: str


def unique_note_ids(note_ids: Sequence[int]) -> list[int]:
    """Return note IDs once, preserving first-seen order."""
    seen: set[int] = set()
    deduped: list[int] = []
    for note_id in note_ids:
        value = int(note_id)
        if value in seen:
            continue
        seen.add(value)
        deduped.append(value)
    return deduped


def field_groups_for_notes(notes: Sequence[BatchNoteSnapshot]) -> tuple[FieldGroup, ...]:
    """Return field choices grouped by note type from selected note snapshots."""
    grouped: dict[str, list[str]] = {}
    marked: dict[str, set[str]] = {}
    for note in notes:
        audio = marked.setdefault(note.notetype_name, set())
        fields = grouped.setdefault(note.notetype_name, [])
        for field_name in note.fields:
            if field_name not in audio and find_sound_references(note.fields[field_name]):
                audio.add(field_name)
            if field_name not in fields:
                fields.append(field_name)
    return tuple(
        FieldGroup(name, tuple(fields), tuple(key for key in fields if key in marked[name]))
        for name, fields in sorted(grouped.items(), key=lambda item: item[0].casefold())
    )


def append_image_reference(field_html: str, image_filename: str) -> str:
    """Append an Anki image media reference on a new visual line."""
    image_tag = f'<img src="{html.escape(image_filename, quote=True)}">'
    return f"{field_html}<br>{image_tag}" if field_html else image_tag


def _batch_operation_deps() -> BatchOperationDeps:
    return BatchOperationDeps(
        analyze_prosody_cached=analyze_prosody_cached,
        render_audio=render_audio,
        render_converted_audio=render_converted_audio,
        render_declick_audio=render_declick_audio,
        render_dereverb_audio=render_dereverb_audio,
        render_size_reduced_audio=render_size_reduced_audio,
        render_batch_denoise=render_batch_denoise,
    )


def first_audio_filename(note: BatchNoteSnapshot, source_field: str) -> str | None:
    """Return the selected source audio filename for progress display, if available."""
    if source_field not in note.fields:
        return None
    try:
        selection = select_first_sound_reference(note.fields[source_field])
    except AudioQuickEditorError:
        return None
    if selection.selected is None:
        return None
    return safe_media_basename(selection.selected.filename)


def process_note_batch_operation(
    note: BatchNoteSnapshot,
    *,
    request: BatchRunRequest,
    media_dir: Path,
    config: AudioProcessingConfig,
    media_writer: MediaWriter,
    artifact_root: Path | None = None,
    now_provider: NowProvider | None = None,
) -> BatchNoteResult:
    """Process one batch operation for ``note``."""
    operation_id = new_operation_id("batch-note")
    _record_batch_note_started(note, request, operation_id)
    if request.operation == OP_NORMALIZE_VOLUME:
        fields = request.field_selections.get(note.notetype_name, ())
        return normalize_note(note, fields, media_dir, config, media_writer)
    source = _prepare_batch_audio_source(note, request, media_dir)
    if isinstance(source, BatchNoteResult):
        return source
    return _process_prepared_batch_operation(
        note,
        request=request,
        source=source,
        config=config,
        media_writer=media_writer,
        artifact_root=artifact_root,
        now_provider=now_provider,
        operation_id=operation_id,
    )


def _record_batch_note_started(
    note: BatchNoteSnapshot,
    request: BatchRunRequest,
    operation_id: str,
) -> None:
    record_breadcrumb(
        "browser.batch.note_started",
        source="browser",
        operation="browser.batch",
        operation_id=operation_id,
        context={
            "note_id": note.note_id,
            "operation": request.operation,
            "source_field": request.source_field,
            "target_field": request.target_field,
        },
    )


def _prepare_batch_audio_source(
    note: BatchNoteSnapshot,
    request: BatchRunRequest,
    media_dir: Path,
) -> _BatchAudioSource | BatchNoteResult:
    if request.source_field not in note.fields:
        return skipped_batch_note(note.note_id, f"missing source field {request.source_field!r}")

    source_html = note.fields[request.source_field]
    try:
        selection = select_first_sound_reference(source_html)
    except AudioQuickEditorError as exc:
        return skipped_batch_note(note.note_id, str(exc))
    if selection.selected is None:
        return skipped_batch_note(
            note.note_id,
            f"source field {request.source_field!r} has no supported sound reference",
        )

    audio_filename = safe_media_basename(selection.selected.filename)
    if request.operation == OP_GRAPH:
        target_field = request.target_field
        assert target_field is not None
        if target_field not in note.fields:
            return skipped_batch_note(note.note_id, f"missing target field {target_field!r}")
    source_path = existing_media_file_path(media_dir, audio_filename)
    if source_path is None:
        return _missing_media_result(note.note_id, audio_filename)
    return _BatchAudioSource(
        source_html=source_html,
        source_path=source_path,
        selection=selection.selected,
        audio_filename=audio_filename,
    )


def _missing_media_result(note_id: int, audio_filename: str) -> BatchNoteResult:
    return BatchNoteResult(
        note_id=note_id,
        status="failed",
        message=format_coded_message(
            AQE_MEDIA_REFERENCED_AUDIO_MISSING,
            f"media file not found: {audio_filename}",
        ),
        audio_filename=audio_filename,
    )


def _process_prepared_batch_operation(
    note: BatchNoteSnapshot,
    *,
    request: BatchRunRequest,
    source: _BatchAudioSource,
    config: AudioProcessingConfig,
    media_writer: MediaWriter,
    artifact_root: Path | None,
    now_provider: NowProvider | None,
    operation_id: str,
) -> BatchNoteResult:
    if request.operation == OP_GRAPH:
        return process_graph_operation(
            note,
            request=request,
            source_path=source.source_path,
            audio_filename=source.audio_filename,
            config=config,
            media_writer=media_writer,
            now_provider=now_provider,
            operation_id=operation_id,
            append_image_reference=append_image_reference,
            deps=_batch_operation_deps(),
    )

    if request.operation == OP_PRESET:
        return process_preset_operation(
            note,
            request=request,
            source_html=source.source_html,
            source_path=source.source_path,
            selection=source.selection,
            audio_filename=source.audio_filename,
            config=config,
            media_writer=media_writer,
            artifact_root=artifact_root,
            append_image_reference=append_image_reference,
            deps=_batch_operation_deps(),
            operation_id=operation_id,
        )

    if is_transform_operation(request.operation):
        return process_transform_operation(
            note,
            request=request,
            source_html=source.source_html,
            source_path=source.source_path,
            selection=source.selection,
            audio_filename=source.audio_filename,
            config=config,
            media_writer=media_writer,
            artifact_root=artifact_root,
            operation_id=operation_id,
            deps=_batch_operation_deps(),
        )

    raise ValueError(f"Unsupported batch operation: {request.operation}")
