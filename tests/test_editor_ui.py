"""Tests for injected editor controls bundle wiring."""

from __future__ import annotations

import json
import re

import pytest

import anki_audio_quick_editor.editor_ui as editor_ui
from anki_audio_quick_editor.editor_ui import EditorInitialState, injection_script


def _embedded_config(script: str) -> dict:
    match = re.search(r"window\.__AQE_EDITOR_CONFIG__ = (?P<config>\{.*?\});", script)
    assert match is not None
    return json.loads(match.group("config"))


def test_injection_script_embeds_audio_field_indices_and_bundle() -> None:
    script = injection_script(
        [1, 3],
    )
    config = _embedded_config(script)

    assert config["audioFieldIndices"] == [1, 3]
    assert config["audioFieldMetadata"] == {}
    assert config["audioFieldSources"] == {}
    assert config["initialHistoryAvailabilityByField"] == {}
    assert config["initialHistorySnapshotsByField"] == {}
    assert config["editorHistorySize"] == 100
    assert config["pendingEditorIntent"] is None
    assert config["backendEditorContext"] is None
    assert config["repeatPlaybackByDefault"] is True
    assert config["selectionMarkerShiftButtonsEnabled"] is False
    assert config["showGraphByDefault"] is True
    assert config["visibleEditorButtons"] is None
    assert config["splitButtonDefaults"]["repeatPauseSeconds"] == 0.0
    assert config["splitButtonDefaults"]["chorusingPauseSeconds"] == 0.0
    assert config["splitButtonDefaults"]["chorusingAutoAdvanceByDefault"] is False
    assert config["splitButtonDefaults"]["chorusingAutoAdvanceRepeats"] == 3
    assert config["splitButtonDefaults"]["chorusingMarkerIntervalMs"] == 500
    assert config["splitButtonDefaults"]["voiceRecordingCountdownSeconds"] == 0
    assert config["splitButtonDefaults"]["shareTarget"] == "litterbox"
    assert config["splitButtonDefaults"]["sizeReductionMode"] == "normal"
    assert config["splitButtonDefaults"]["sizeReductionBitrateKbps"] == 64
    assert config["splitButtonDefaults"]["sizeReductionSampleRateHz"] == 32000
    assert config["splitButtonDefaults"]["sizeReductionChannels"] == 1
    assert config["splitButtonDefaults"]["pitchHumMode"] == "direct"
    assert config["splitButtonDefaults"]["pauseDetectionAlgorithm"] == "silencedetect"
    assert config["splitButtonDefaults"]["pauseSilencedetectThresholdDb"] == -45.0
    assert config["splitButtonDefaults"]["pauseSilencedetectMinSilenceSeconds"] == 0.30
    assert config["splitButtonDefaults"]["pauseSilencedetectMinSpeechSeconds"] == 0.10
    assert config["splitButtonDefaults"]["pauseSilencedetectPreprocessDenoise"] is True
    assert config["splitButtonDefaults"]["pauseSileroThreshold"] == 0.50
    assert config["splitButtonDefaults"]["pauseSileroMinSilenceSeconds"] == 0.45
    assert config["splitButtonDefaults"]["pauseSileroMinSpeechSeconds"] == 0.10
    assert config["splitButtonDefaults"]["pauseSileroPreprocessDenoise"] is False
    assert config["splitButtonDefaults"]["dpdfnetAttnLimitDb"] == 12.0
    assert config["splitButtonDefaults"]["outputFormat"] == "mp3"
    assert config["splitButtonDefaults"]["graphVoiceRange"] == "general"
    assert config["splitButtonDefaults"]["graphRecordingCondition"] == "auto"
    assert config["splitButtonDefaults"]["graphSmoothness"] == "very_smooth"
    assert config["splitButtonDefaults"]["graphConnectShortDropoutsMs"] == 240
    assert config["splitButtonDefaults"]["graphVoiceLock"] == "balanced"
    assert "window.__aqeEditorDispose" in script
    assert "aqe:frontend-log" in script
    assert "aqe:show-file" in script
    assert "aqe:share" in script
    assert "aqe:convert" in script
    assert "aqe:reduce-size" in script
    assert "aqe:volume-down" in script
    assert "aqe:volume-up" in script
    assert "aqe:denoise-standard" in script
    assert "aqe:rnnoise" in script
    assert "aqe:dpdfnet" in script
    assert "aqe:voice-only" in script
    assert "aqe:dialogue" in script
    assert "aqe:redo" in script
    assert "aqe:settings" in script
    assert "aqe:save-split-defaults" in script
    assert ("aqe:" + "remove" + "-noise") not in script
    assert "aqe:cancel" not in script


def test_injection_script_embeds_repeat_default() -> None:
    script = injection_script(
        [0],
        repeat_playback_by_default=True,
    )

    assert _embedded_config(script)["repeatPlaybackByDefault"] is True


def test_injection_script_embeds_show_graph_default() -> None:
    script = injection_script(
        [0],
        show_graph_by_default=True,
    )

    assert _embedded_config(script)["showGraphByDefault"] is True


def test_injection_script_embeds_selection_marker_shift_toggle() -> None:
    script = injection_script(
        [0],
        selection_marker_shift_buttons_enabled=False,
    )

    assert _embedded_config(script)["selectionMarkerShiftButtonsEnabled"] is False


def test_injection_script_embeds_visible_editor_buttons() -> None:
    script = injection_script(
        [0],
        visible_editor_buttons=["aqe:play", "aqe:settings"],
    )

    assert _embedded_config(script)["visibleEditorButtons"] == ["aqe:play", "aqe:settings"]


def test_injection_script_embeds_editor_button_modes() -> None:
    script = injection_script(
        [0],
        editor_button_modes={"aqe:play": "icon", "aqe:settings": "text"},
    )

    assert _embedded_config(script)["editorButtonModes"] == {
        "aqe:play": "icon",
        "aqe:settings": "text",
    }


def test_injection_script_embeds_processing_presets() -> None:
    script = injection_script(
        [0],
        processing_presets=[
            {
                "id": "clean_graph",
                "name": "Clean + graph",
                "hasTransforms": True,
                "graphEnabled": True,
            }
        ],
    )

    assert _embedded_config(script)["processingPresets"] == [
        {
            "id": "clean_graph",
            "name": "Clean + graph",
            "hasTransforms": True,
            "graphEnabled": True,
        }
    ]


def test_injection_script_embeds_audio_field_sources() -> None:
    script = injection_script(
        [0, 2],
        audio_field_sources={0: "front.wav", 2: "back.mp3"},
    )

    assert '"audioFieldSources": {"0": "front.wav", "2": "back.mp3"}' in script


def test_injection_script_embeds_initial_history_availability() -> None:
    script = injection_script(
        [0],
        initial_state=EditorInitialState(
            initial_history_availability_by_field={
            0: {"canUndo": True, "canRedo": False},
        },
        ),
    )

    assert _embedded_config(script)["initialHistoryAvailabilityByField"] == {
        "0": {"canUndo": True, "canRedo": False},
    }


def test_injection_script_embeds_initial_history_snapshots() -> None:
    script = injection_script(
        [0],
        editor_history_size=25,
        initial_state=EditorInitialState(
            initial_history_snapshots_by_field={
            0: {
                "canUndo": True,
                "canRedo": False,
                "undoItems": [{"id": "undo:1", "label": "Shorten pauses"}],
                "redoItems": [],
            },
        },
        ),
    )

    config = _embedded_config(script)
    assert config["initialHistorySnapshotsByField"] == {
        "0": {
            "canUndo": True,
            "canRedo": False,
            "undoItems": [{"id": "undo:1", "label": "Shorten pauses"}],
            "redoItems": [],
        },
    }
    assert config["editorHistorySize"] == 25


def test_injection_script_embeds_audio_field_metadata() -> None:
    script = injection_script(
        [0],
        audio_field_metadata={
            0: {"bitRate": 128000, "sampleRate": 44100, "channels": 2},
        },
    )

    assert _embedded_config(script)["audioFieldMetadata"] == {
        "0": {"bitRate": 128000, "sampleRate": 44100, "channels": 2},
    }


def test_injection_script_embeds_pending_editor_intent() -> None:
    pending = {
        "autoplay": {
            "expectedDurationMs": None,
            "kind": "once",
            "repeatPauseMs": 0,
            "requireGraphRedraw": True,
        },
        "deliveryId": "delivery-4",
        "expiresAtEpochMs": 123456,
        "schemaVersion": 1,
        "sourceKind": "generated_edit",
        "target": {
            "backendMediaGeneration": 4,
            "editorSessionId": 7,
            "fieldOrd": 0,
            "noteId": 11,
            "sourceFilename": "clip__aqe.mp3",
        },
    }
    script = injection_script(
        [0],
        initial_state=EditorInitialState(
            pending_editor_intent=pending,
        ),
    )

    assert _embedded_config(script)["pendingEditorIntent"] == pending


def test_injection_script_embeds_split_button_defaults() -> None:
    script = injection_script(
        [0],
        split_button_defaults={
            "volumeStepDb": 2.5,
            "speedStep": 0.1,
            "repeatPauseSeconds": 2.0,
            "chorusingPauseSeconds": 1.5,
            "chorusingAutoAdvanceByDefault": True,
            "chorusingAutoAdvanceRepeats": 6,
            "pauseAggressiveness": "normal",
            "pauseDetectionAlgorithm": "silero_vad",
            "outputFormat": "mp3",
            "sizeReductionMode": "aggressive",
            "sizeReductionBitrateKbps": 40,
            "sizeReductionSampleRateHz": 22050,
            "sizeReductionChannels": 1,
            "denoiseAlgorithm": "standard",
            "pitchHumMode": "pitch_tier",
            "dpdfnetAttnLimitDb": 18.0,
        },
    )

    assert _embedded_config(script)["splitButtonDefaults"] == {
        "volumeStepDb": 2.5,
        "speedStep": 0.1,
        "repeatPauseSeconds": 2.0,
        "chorusingPauseSeconds": 1.5,
        "chorusingAutoAdvanceByDefault": True,
        "chorusingAutoAdvanceRepeats": 6,
        "pauseAggressiveness": "normal",
        "pauseDetectionAlgorithm": "silero_vad",
        "outputFormat": "mp3",
        "sizeReductionMode": "aggressive",
        "sizeReductionBitrateKbps": 40,
        "sizeReductionSampleRateHz": 22050,
        "sizeReductionChannels": 1,
        "denoiseAlgorithm": "standard",
        "pitchHumMode": "pitch_tier",
        "dpdfnetAttnLimitDb": 18.0,
    }


def test_injection_script_keeps_python_window_contract() -> None:
    script = injection_script(
        [0],
    )

    assert "__aqeSetBusy" in script
    assert "__aqeSetHistoryAvailability" in script
    assert "__aqeSetStatus" in script
    assert "__aqeSetVisualizer" in script
    assert "__aqeSetLearnerRecordingState" in script
    assert "__aqeSetLearnerVisualizer" in script
    assert "__aqeSetVisualizerStatus" in script
    assert "__aqeGetPlaybackRequest" not in script
    assert "__aqeGetCursorIntent" in script
    assert "__aqePopFrontendLog" in script
    assert "__aqePopPendingGraphAnalysisRequest" in script
    assert "__aqeScan" in script
    assert "__aqeGraphStateForTest" in script


def test_injection_script_inlines_editor_bundle_assets(monkeypatch: pytest.MonkeyPatch) -> None:
    css_bundle = ".aqe-test { color: red; }"
    js_bundle = "console.log('aqe test bundle');"

    def fake_read_text(path) -> str:
        if path == editor_ui._BUNDLE_CSS:
            return css_bundle
        if path == editor_ui._BUNDLE_JS:
            return js_bundle
        raise AssertionError(f"Unexpected bundle path: {path}")

    monkeypatch.setattr(editor_ui, "_read_text", fake_read_text)

    script = injection_script(
        [0],
    )

    assert "const styleId = \"aqe-inline-style\";" in script
    assert "style = document.createElement('style');" in script
    assert "document.head.appendChild(style);" in script
    assert f"style.textContent = {json.dumps(css_bundle)};" in script
    assert js_bundle in script
