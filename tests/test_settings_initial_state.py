"""Tests for the settings initial state JSON."""

from __future__ import annotations

import json

from anki_audio_quick_editor.audio_declick_settings import DeclickSettings
from anki_audio_quick_editor.audio_dereverb_settings import DereverbSettings
from anki_audio_quick_editor.settings.initial_state import build_initial_state


def _full_config() -> dict[str, object]:
    return {
        "_config_version": 2,
        **DeclickSettings().to_mapping(),
        **DereverbSettings().to_mapping(),
        "enabled": True,
        "debug_logging": True,
        "show_ffmpeg_commands": False,
        "enable_reviewer_editor": True,
        "repeat_playback_by_default": True,
        "repeat_pause_seconds": 0.0,
        "chorusing_pause_seconds": 0.0,
        "chorusing_auto_advance_by_default": False,
        "chorusing_auto_advance_repeats": 3,
        "chorusing_marker_interval_ms": 500,
        "voice_recording_countdown_seconds": 0,
        "share_target": "litterbox",
        "show_graph_by_default": True,
        "selection_marker_shift_buttons_enabled": False,
        "editor_history_size": 100,
        "visible_editor_buttons": [
            "aqe:play",
            "aqe:analyze",
            "aqe:chorusing-previous",
            "aqe:chorusing-next",
            "aqe:show-file",
            "aqe:share",
            "aqe:preset",
            "aqe:reduce-size",
            "aqe:remove-pauses",
            "aqe:denoise-standard",
            "aqe:slower",
            "aqe:faster",
            "aqe:delete-selection",
            "aqe:delete-rest",
            "aqe:undo",
            "aqe:redo",
            "aqe:settings",
        ],
        "editor_button_modes": {
            "aqe:play": "icon",
            "aqe:analyze": "icon",
            "aqe:chorusing-previous": "icon",
            "aqe:chorusing-next": "icon",
            "aqe:record-voice": "icon",
            "aqe:play-recording": "icon",
            "aqe:share-recording": "icon",
            "aqe:show-recording-file": "icon",
            "aqe:show-file": "icon",
            "aqe:share": "icon",
            "aqe:preset": "text",
            "aqe:convert": "text",
            "aqe:reduce-size": "text",
            "aqe:remove-pauses": "text",
            "aqe:denoise-standard": "text",
            "aqe:pitch-hum": "text",
            "aqe:slower": "icon",
            "aqe:faster": "icon",
            "aqe:delete-selection": "icon",
            "aqe:delete-rest": "icon",
            "aqe:volume-down": "icon",
            "aqe:volume-up": "icon",
            "aqe:undo": "icon",
            "aqe:redo": "icon",
            "aqe:settings": "icon",
        },
        "graph_voice_range": "general",
        "graph_recording_condition": "auto",
        "graph_smoothness": "very_smooth",
        "graph_connect_short_dropouts_ms": 240,
        "graph_voice_lock": "balanced",
        "audio_processing_presets": [],
        "audio_trigger_rules": [],
        "speed_step": 1.5,
        "min_speed": 0.2,
        "max_speed": 5.0,
        "volume_step_db": 15.0,
        "min_volume_db": -40.0,
        "max_volume_db": 40.0,
        "pause_silencedetect_threshold_db": -45.0,
        "pause_silencedetect_min_silence_seconds": 0.3,
        "pause_silencedetect_min_speech_seconds": 0.1,
        "pause_silencedetect_preprocess_denoise": True,
        "pause_silero_threshold": 0.5,
        "pause_silero_min_silence_seconds": 0.45,
        "pause_silero_min_speech_seconds": 0.1,
        "pause_silero_preprocess_denoise": False,
        "output_format": "mp3",
        "size_reduction_mode": "normal",
        "size_reduction_bitrate_kbps": 64,
        "size_reduction_sample_rate_hz": 32000,
        "size_reduction_channels": 1,
        "ffmpeg_path": "/opt/homebrew/bin/ffmpeg",
        "deep_filter_post_filter": True,
        "dpdfnet_attn_limit_db": 12.0,
        "denoise_algorithm": "standard",
        "pitch_hum_mode": "direct",
        "pause_aggressiveness": "normal",
        "pause_detection_algorithm": "silencedetect",
    }


def test_initial_state_has_required_keys() -> None:
    state = json.loads(build_initial_state(_full_config()))

    assert set(state) == {
        "config",
        "version",
        "addon_dir",
        "log_file_path",
        "locale",
        "direction",
        "messages",
        "diagnostics",
        "triggers",
    }
    assert state["diagnostics"]["addon_id"] == "anki_audio_quick_editor"
    assert state["diagnostics"]["release_info"] == {"commit_hash": "", "commit_message": ""}
    assert state["diagnostics"]["runtime"]["phase"] in {"missing", "ready", "unsupported", "error"}
    assert state["locale"] == "en"
    assert state["direction"] == "ltr"
    assert "settings.title" in state["messages"]
    assert state["triggers"] == {"note_types": []}


def test_initial_state_includes_trigger_note_type_metadata() -> None:
    from aqt import mw

    mw.col.models.all.return_value = [
        {
            "id": 123,
            "name": "Basic",
            "flds": [{"name": "Front"}, {"name": "Audio"}, {"name": "Graph"}],
        }
    ]

    state = json.loads(build_initial_state(_full_config()))

    assert state["triggers"] == {
        "note_types": [
            {
                "id": 123,
                "name": "Basic",
                "fields": ["Front", "Audio", "Graph"],
            }
        ]
    }
