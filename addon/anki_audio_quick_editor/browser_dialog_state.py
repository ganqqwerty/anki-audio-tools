"""Import-safe state and contract helpers for the Browser batch dialog."""

from __future__ import annotations

from typing import Any

from .audio_operation_params import RawSizeReductionParameters, parameters_from_raw
from .audio_operations import (
    BATCH_OPERATIONS,
    OP_CONVERT,
    OP_DECLICK,
    OP_DENOISE,
    OP_DEREVERB,
    OP_FASTER,
    OP_GRAPH,
    OP_NORMALIZE_VOLUME,
    OP_PRESET,
    OP_REDUCE_SIZE,
    OP_REMOVE_PAUSES,
    OP_SLOWER,
    OP_VOLUME_DOWN,
    OP_VOLUME_UP,
    operation_label,
    requires_target_field,
)
from .audio_processing_presets import AudioProcessingPreset, preset_by_id
from .audio_state import AudioProcessingConfig
from .batch_operations import BatchRunRequest, FieldGroup
from .browser_report import BatchRunReport
from .contracts_generated import BatchStartRequest
from .i18n import active_context, format_message


def build_batch_initial_state(
    *,
    note_count: int,
    groups: tuple[FieldGroup, ...],
    config: AudioProcessingConfig,
    processing_presets: tuple[AudioProcessingPreset, ...] = (),
) -> dict[str, Any]:
    """Return JSON-serializable state consumed by the batch Svelte app."""
    i18n = active_context()
    messages = dict(i18n["messages"])
    operations = [_operation_option(operation, messages) for operation in BATCH_OPERATIONS]
    if processing_presets:
        operations.append(_operation_option(OP_PRESET, messages))
    return {
        "surface": "operations",
        "note_count": note_count,
        "operations": operations,
        "normalization_fields": [
            {"notetype_name": group.notetype_name, "fields": list(group.sound_fields)}
            for group in groups if group.sound_fields
        ],
        "field_groups": [
            {"notetype_name": group.notetype_name, "fields": list(group.fields)}
            for group in groups
        ],
        "processing_presets": [
            _processing_preset_option(preset) for preset in processing_presets
        ],
        "defaults": {
            "speed_step": config.speed_step,
            "volume_step_db": config.volume_step_db,
            "pause_aggressiveness": config.pause_aggressiveness,
            "pause_detection_algorithm": config.pause_detection_algorithm,
            "pause_silencedetect_threshold_db": config.pause_silencedetect_threshold_db,
            "pause_silencedetect_min_silence_seconds": (
                config.pause_silencedetect_min_silence_seconds
            ),
            "pause_silencedetect_min_speech_seconds": (
                config.pause_silencedetect_min_speech_seconds
            ),
            "pause_silencedetect_preprocess_denoise": (
                config.pause_silencedetect_preprocess_denoise
            ),
            "pause_silero_threshold": config.pause_silero_threshold,
            "pause_silero_min_silence_seconds": config.pause_silero_min_silence_seconds,
            "pause_silero_min_speech_seconds": config.pause_silero_min_speech_seconds,
            "pause_silero_preprocess_denoise": config.pause_silero_preprocess_denoise,
            **config.declick.to_mapping(),
            **config.dereverb.to_mapping(),
            "denoise_algorithm": config.denoise_algorithm,
            "dpdfnet_attn_limit_db": config.dpdfnet_attn_limit_db,
            "output_format": config.output_format,
            "size_reduction_mode": config.size_reduction_mode,
            "size_reduction_bitrate_kbps": config.size_reduction_bitrate_kbps,
            "size_reduction_sample_rate_hz": config.size_reduction_sample_rate_hz,
            "size_reduction_channels": config.size_reduction_channels,
        },
        "locale": i18n["locale"],
        "direction": i18n["direction"],
        "messages": messages,
    }


def request_from_batch_start_payload(
    raw_payload: object,
    processing_presets: tuple[AudioProcessingPreset, ...] = (),
    groups: tuple[FieldGroup, ...] = (),
) -> BatchRunRequest:
    """Decode and validate one frontend batch start request."""
    payload = BatchStartRequest.from_dict(raw_payload).to_dict()
    if payload["operation"] == OP_NORMALIZE_VOLUME:
        return _normalization_request(payload.get("field_selections") or [], groups)
    params = payload.get("parameters") or {}
    return BatchRunRequest(
        operation=str(payload.get("operation") or ""),
        source_field=str(payload.get("source_field") or ""),
        target_field=payload.get("target_field"),
        preset_id=payload.get("preset_id"),
        audio_target_field=payload.get("audio_target_field"),
        graph_target_field=payload.get("graph_target_field"),
        preset=(
            _preset_by_id_safe(processing_presets, str(payload.get("preset_id") or ""))
            if payload.get("operation") == OP_PRESET
            else None
        ),
        parameters=parameters_from_raw(
            speed_step=params.get("speed_step"),
            volume_step_db=params.get("volume_step_db"),
            pause_aggressiveness=params.get("pause_aggressiveness"),
            pause_detection_algorithm=params.get("pause_detection_algorithm"),
            pause_threshold=params.get("pause_threshold"),
            pause_min_silence_seconds=params.get("pause_min_silence_seconds"),
            pause_min_speech_seconds=params.get("pause_min_speech_seconds"),
            pause_preprocess_denoise=params.get("pause_preprocess_denoise"),
            declick=params,
            dereverb=params,
            denoise_algorithm=params.get("denoise_algorithm"),
            dpdfnet_attn_limit_db=params.get("dpdfnet_attn_limit_db"),
            target_format=params.get("target_format"),
            size_reduction=RawSizeReductionParameters(
                size_reduction_mode=params.get("size_reduction_mode"),
                size_reduction_bitrate_kbps=params.get("size_reduction_bitrate_kbps"),
                size_reduction_sample_rate_hz=params.get("size_reduction_sample_rate_hz"),
                size_reduction_channels=params.get("size_reduction_channels"),
            ),
        ),
    )


def _normalization_request(
    selections: list[dict[str, Any]], groups: tuple[FieldGroup, ...],
) -> BatchRunRequest:
    allowed = {group.notetype_name: set(group.sound_fields) for group in groups}
    selected: dict[str, tuple[str, ...]] = {}
    for group in selections:
        name, fields = group["notetype_name"], tuple(group["fields"])
        if name in selected or len(set(fields)) != len(fields) or not set(fields) <= allowed.get(name, set()):
            raise ValueError("Invalid audio field selection.")
        selected[name] = fields
    return BatchRunRequest(OP_NORMALIZE_VOLUME, "", field_selections=selected)


def batch_progress_payload(
    *,
    processed: int,
    total: int,
    current_audio: str,
    failures: int,
    message: str,
) -> dict[str, Any]:
    """Return the typed progress payload sent to Svelte."""
    return {
        "processed": processed,
        "total": total,
        "current_audio": current_audio,
        "failures": failures,
        "message": message,
    }


def batch_finish_payload(report: BatchRunReport) -> dict[str, Any]:
    """Return the typed final payload sent to Svelte."""
    return {
        "processed": report.processed,
        "total": report.total,
        "written": report.written,
        "skipped": report.skipped,
        "failures": report.failures,
        "canceled": report.canceled,
        "summary": report.summary,
    }


def batch_error_payload(
    message: str,
    *,
    recoverable: bool = False,
    user_error: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Return the typed error payload sent to Svelte."""
    payload: dict[str, Any] = {
        "message": message,
        "recoverable": recoverable,
    }
    if user_error is not None:
        payload["user_error"] = user_error
    return payload


def _preset_by_id_safe(
    processing_presets: tuple[AudioProcessingPreset, ...],
    preset_id: str,
) -> AudioProcessingPreset | None:
    try:
        return preset_by_id(processing_presets, preset_id)
    except ValueError:
        return None


def invalid_start_message() -> str:
    """Return the stable message for invalid frontend start payloads."""
    return format_message(
        dict(active_context()["messages"]),
        "batch.failed",
        {"error": "Invalid batch request"},
    )


def _operation_option(operation: str, messages: dict[str, str]) -> dict[str, Any]:
    return {
        "operation": operation,
        "label": operation_label(operation, messages),
        "requires_target_field": requires_target_field(operation),
        "parameter_kind": _parameter_kind(operation),
        "parameter_name": _parameter_name(operation),
    }


def _processing_preset_option(preset: AudioProcessingPreset) -> dict[str, Any]:
    return {
        "id": preset.id,
        "name": preset.name,
        "has_transforms": preset.has_transforms,
        "graph_enabled": preset.graph.enabled,
    }


def _parameter_kind(operation: str) -> str:
    if operation in {OP_SLOWER, OP_FASTER}:
        return "speed"
    if operation in {OP_VOLUME_DOWN, OP_VOLUME_UP}:
        return "volume"
    if operation == OP_REMOVE_PAUSES:
        return "pause"
    if operation in {OP_DECLICK, OP_DENOISE, OP_DEREVERB}:
        return operation
    if operation == OP_CONVERT:
        return "format"
    if operation == OP_PRESET:
        return "preset"
    if operation == OP_REDUCE_SIZE:
        return "size_reduction"
    if operation == OP_GRAPH:
        return "none"
    return "none"


def _parameter_name(operation: str) -> str:
    if operation in {OP_SLOWER, OP_FASTER}:
        return "speed_step"
    if operation in {OP_VOLUME_DOWN, OP_VOLUME_UP}:
        return "volume_step_db"
    if operation == OP_REMOVE_PAUSES:
        return "pause_aggressiveness"
    if operation in {OP_DECLICK, OP_DENOISE, OP_DEREVERB}:
        return f"{operation}_algorithm"
    if operation == OP_CONVERT:
        return "target_format"
    if operation == OP_PRESET:
        return "preset_id"
    if operation == OP_REDUCE_SIZE:
        return "size_reduction_mode"
    return "none"
