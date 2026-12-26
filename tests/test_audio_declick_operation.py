"""Exercise mouth de-click through editor, batch, preset and trigger requests."""

import json
from dataclasses import fields
from unittest.mock import Mock

import pytest

from anki_audio_quick_editor.audio_declick_settings import DeclickSettings
from anki_audio_quick_editor.audio_operation_params import (
    effective_config_for_operation,
)
from anki_audio_quick_editor.audio_processing_preset_runner import (
    ProcessingPresetRunnerAdapters,
    run_processing_preset,
)
from anki_audio_quick_editor.audio_processing_presets import presets_from_raw
from anki_audio_quick_editor.audio_state import AudioProcessingConfig
from anki_audio_quick_editor.batch_operations import (
    BatchNoteSnapshot,
    process_note_batch_operation,
)
from anki_audio_quick_editor.browser_dialog_state import (
    request_from_batch_start_payload,
)
from anki_audio_quick_editor.editor_actions import (
    decode_editor_command_payload,
    processing_config_for_command,
)
from anki_audio_quick_editor.editor_bridge import handle_payload_command
from anki_audio_quick_editor.editor_special_transforms import declick_async
from anki_audio_quick_editor.editor_split_defaults import split_default_config_updates
from anki_audio_quick_editor.editor_status import command_status_summary
from anki_audio_quick_editor.errors import AudioProcessingError
from anki_audio_quick_editor.trigger_rules import (
    action_fingerprint,
    trigger_rules_from_raw,
)


@pytest.mark.parametrize("algorithm", ["speech", "decrackle", "declicker", "izotope"])
def test_editor_and_promoted_settings_use_same_validated_values(algorithm):
    raw = {
        "declick_algorithm": algorithm, "declick_sensitivity": 123,
        "declick_strength": -20, "declick_max_click_ms": 2.5,
    }
    payload = decode_editor_command_payload(json.dumps({
        "command": "aqe:declick", "fieldOrd": 1, "overrides": {"declick": raw},
    }))
    saved = split_default_config_updates({"defaults": {"declick": raw}})
    default = AudioProcessingConfig()
    config = processing_config_for_command(payload, default)
    assert config.declick == AudioProcessingConfig.from_config(saved).declick
    assert config.declick == DeclickSettings(algorithm=algorithm, sensitivity=100, strength=0, max_click_ms=2.5)
    assert default.declick == DeclickSettings()


@pytest.mark.parametrize("invalid", [True, float("nan"), float("inf"), None, [], "bad"])
def test_invalid_settings_use_dialogue_defaults(invalid):
    raw = {key: invalid for key in DeclickSettings().to_mapping()}
    assert DeclickSettings.from_mapping(raw) == DeclickSettings()


def test_editor_command_routes_to_special_transform_and_reports_local_engine():
    editor, deps = Mock(), Mock()
    deps.declick_async.side_effect = lambda target, payload: declick_async(target, payload, deps)
    payload = decode_editor_command_payload(json.dumps({
        "command": "aqe:declick", "overrides": {"declick": {"declick_algorithm": "izotope"}},
    }))
    assert handle_payload_command(editor, payload, deps)
    run = deps.run_special_audio_transform_async.call_args
    assert run.args == (editor,)
    assert run.kwargs["renderer"] is deps.render_declick_audio
    assert run.kwargs["command"] is payload
    assert "iZotope" in command_status_summary(payload, AudioProcessingConfig())


def test_batch_accepts_partial_overrides_and_replaces_only_first_reference(tmp_path, monkeypatch):
    source = tmp_path / "clip.wav"
    source.write_bytes(b"original")
    note = BatchNoteSnapshot(7, "Basic", {"Audio": "[sound:clip.wav] [sound:other.wav]"})
    request = request_from_batch_start_payload({
        "operation": "declick", "source_field": "Audio", "target_field": None,
        "parameters": {"declick_strength": 0, "declick_max_click_ms": 1.5},
    })
    config = AudioProcessingConfig(declick=DeclickSettings(algorithm="decrackle", sensitivity=35))
    render = Mock(side_effect=lambda _source, _config, path: path.write_bytes(b"processed"))
    monkeypatch.setattr("anki_audio_quick_editor.batch_operations.render_declick_audio", render)
    writer = Mock(return_value="new.wav")
    result = process_note_batch_operation(
        note, request=request, media_dir=tmp_path, config=config, media_writer=writer,
    )
    assert result.written
    assert render.call_args.args[1].declick == DeclickSettings("decrackle", 35, 0, 1.5)
    assert config.declick.strength == 100
    assert writer.call_args.args[1] == b"processed"
    assert result.target_html == "[sound:new.wav] [sound:other.wav]"
    assert source.read_bytes() == b"original"


def test_missing_rx_reports_failure_without_writing_media(tmp_path, monkeypatch):
    source = tmp_path / "clip.wav"
    source.write_bytes(b"original")
    note = BatchNoteSnapshot(7, "Basic", {"Audio": "[sound:clip.wav]"})
    request = request_from_batch_start_payload({
        "operation": "declick", "source_field": "Audio", "target_field": None,
        "parameters": {"declick_algorithm": "izotope"},
    })
    render = Mock(side_effect=AudioProcessingError("Install iZotope RX Mouth De-click."))
    monkeypatch.setattr("anki_audio_quick_editor.batch_operations.render_declick_audio", render)
    writer = Mock()
    result = process_note_batch_operation(
        note, request=request, media_dir=tmp_path, config=AudioProcessingConfig(), media_writer=writer,
    )
    assert render.call_args.args[1].declick.algorithm == "izotope"
    assert result.failure
    assert "iZotope" in result.message
    assert result.target_html is None
    writer.assert_not_called()
    assert source.read_bytes() == b"original"


def test_trigger_and_preset_pass_same_settings_to_renderer(tmp_path):
    parameters = {"declick_algorithm": "declicker", "declick_sensitivity": 30, "declick_strength": 65}
    preset = presets_from_raw([{
        "id": "voice", "name": "Voice",
        "steps": [{"id": "clicks", "operation": "declick", "parameters": parameters}],
        "graph": {"enabled": False, "parameters": {
            "graph_voice_range": "general", "graph_recording_condition": "auto",
            "graph_smoothness": "smooth", "graph_connect_short_dropouts_ms": 240,
            "graph_voice_lock": "balanced",
        }},
    }])[0]
    rule = trigger_rules_from_raw([{
        "id": "clicks", "name": "Remove clicks", "enabled": True, "event": "add",
        "note_type": {"id": 1, "name": "Basic"}, "source_field": "Audio",
        "action_type": "operation", "operation": "declick", "parameters": parameters,
    }])[0]
    assert rule.parameters == preset.steps[0].parameters
    assert json.loads(action_fingerprint(rule, ()))["parameters"]["declick_sensitivity"] == 30
    source, output = tmp_path / "source.wav", tmp_path / "result.wav"
    source.write_bytes(b"original")
    adapters = Mock(spec=[field.name for field in fields(ProcessingPresetRunnerAdapters)])
    adapters.make_audio_output_filename.return_value = output.name
    adapters.temp_output_path.return_value = output
    adapters.render_declick_audio.side_effect = lambda _source, _config, path: path.write_bytes(b"processed")
    config = AudioProcessingConfig(declick=DeclickSettings(max_click_ms=2))
    result = run_processing_preset(
        preset, source_path=source, source_filename=source.name, config=config, adapters=adapters,
    )
    rendered = adapters.render_declick_audio.call_args.args[1].declick
    assert rendered == DeclickSettings("declicker", 30, 65, 2)
    assert effective_config_for_operation(rule.operation, config, rule.parameters).declick == rendered
    assert result.final_audio_path == output
    assert source.read_bytes() == b"original"
