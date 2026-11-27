"""Inline editor UI bundle injection for Audio Quick Editor."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .i18n import active_context

_BUNDLE_DIR = Path(__file__).parent / "templates" / "editor"
_BUNDLE_JS = _BUNDLE_DIR / "editor_bundle.js"
_BUNDLE_CSS = _BUNDLE_DIR / "editor_bundle.css"
_STYLE_ID = "aqe-inline-style"


@dataclass(frozen=True)
class EditorInitialState:
    """Session history, status, and pending intent restored when a WebView mounts."""

    initial_history_availability_by_field: dict[int, dict[str, bool]] | None = None
    initial_history_snapshots_by_field: Mapping[int, object] | None = None
    initial_status_by_field: dict[int, dict[str, str]] | None = None
    pending_editor_intent: dict[str, object] | None = None


def injection_script(
    audio_field_indices: list[int] | None = None,
    *,
    audio_field_metadata: dict[int, dict[str, int | None]] | None = None,
    audio_field_sources: dict[int, str] | None = None,
    editor_history_size: int = 100,
    repeat_playback_by_default: bool = True,
    selection_marker_shift_buttons_enabled: bool = False,
    show_graph_by_default: bool = True,
    split_button_defaults: dict[str, object] | None = None,
    backend_editor_context: dict[str, object] | None = None,
    visible_editor_buttons: list[str] | None = None,
    editor_button_modes: dict[str, str] | None = None,
    processing_presets: list[dict[str, object]] | None = None,
    initial_state: EditorInitialState | None = None,
) -> str:
    """Return JavaScript that mounts compact controls next to audio fields."""
    initial_state = initial_state or EditorInitialState()
    i18n = active_context()
    config = {
        "audioFieldIndices": audio_field_indices or [],
        "audioFieldMetadata": audio_field_metadata or {},
        "audioFieldSources": audio_field_sources or {},
        "initialHistoryAvailabilityByField": initial_state.initial_history_availability_by_field or {},
        "initialHistorySnapshotsByField": initial_state.initial_history_snapshots_by_field or {},
        "initialStatusByField": initial_state.initial_status_by_field or {},
        "editorHistorySize": int(editor_history_size),
        "pendingEditorIntent": initial_state.pending_editor_intent,
        "backendEditorContext": backend_editor_context,
        "repeatPlaybackByDefault": bool(repeat_playback_by_default),
        "selectionMarkerShiftButtonsEnabled": bool(selection_marker_shift_buttons_enabled),
        "showGraphByDefault": bool(show_graph_by_default),
        "visibleEditorButtons": visible_editor_buttons,
        "editorButtonModes": editor_button_modes,
        "processingPresets": processing_presets or [],
        "splitButtonDefaults": split_button_defaults
        or {
            "volumeStepDb": 15.0,
            "speedStep": 1.5,
            "shareTarget": "litterbox",
            "repeatPauseSeconds": 0.0,
            "chorusingPauseSeconds": 0.0,
            "chorusingAutoAdvanceByDefault": False,
            "chorusingAutoAdvanceRepeats": 3,
            "chorusingMarkerIntervalMs": 500,
            "voiceRecordingCountdownSeconds": 0,
            "pauseAggressiveness": "normal",
            "pauseDetectionAlgorithm": "silencedetect",
            "pauseSilencedetectThresholdDb": -45.0,
            "pauseSilencedetectMinSilenceSeconds": 0.30,
            "pauseSilencedetectMinSpeechSeconds": 0.10,
            "pauseSilencedetectPreprocessDenoise": True,
            "pauseSileroThreshold": 0.50,
            "pauseSileroMinSilenceSeconds": 0.45,
            "pauseSileroMinSpeechSeconds": 0.10,
            "pauseSileroPreprocessDenoise": False,
            "outputFormat": "mp3",
            "sizeReductionMode": "normal",
            "sizeReductionBitrateKbps": 64,
            "sizeReductionSampleRateHz": 32000,
            "sizeReductionChannels": 1,
            "denoiseAlgorithm": "standard",
            "pitchHumMode": "direct",
            "dpdfnetAttnLimitDb": 12.0,
            "graphVoiceRange": "general",
            "graphRecordingCondition": "auto",
            "graphSmoothness": "very_smooth",
            "graphConnectShortDropoutsMs": 240,
            "graphVoiceLock": "balanced",
        },
        "locale": i18n["locale"],
        "direction": i18n["direction"],
        "messages": i18n["messages"],
    }
    return (
        "(function() {\n"
        f"  window.__AQE_EDITOR_CONFIG__ = {json.dumps(config)};\n"
        "  if (window.__aqeEditorDispose) window.__aqeEditorDispose();\n"
        "  const styleId = "
        f"{json.dumps(_STYLE_ID)};\n"
        "  let style = document.getElementById(styleId);\n"
        "  if (!style) {\n"
        "    style = document.createElement('style');\n"
        "    style.id = styleId;\n"
        "    document.head.appendChild(style);\n"
        "  }\n"
        f"  style.textContent = {json.dumps(_read_text(_BUNDLE_CSS))};\n"
        f"{_read_text(_BUNDLE_JS)}\n"
        "})();"
    )


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""
