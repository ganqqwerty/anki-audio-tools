import json
from dataclasses import asdict, fields
from unittest.mock import Mock

import pytest

from anki_audio_quick_editor.audio_dereverb_settings import DereverbSettings
from anki_audio_quick_editor.audio_operation_params import (
    effective_config_for_operation,
    parameters_from_raw,
)
from anki_audio_quick_editor.audio_operations import BATCH_OPERATIONS
from anki_audio_quick_editor.audio_processing_preset_runner import (
    ProcessingPresetRunnerAdapters,
    run_processing_preset,
)
from anki_audio_quick_editor.audio_processing_presets import presets_from_raw
from anki_audio_quick_editor.audio_state import AudioProcessingConfig
from anki_audio_quick_editor.editor_actions import (
    decode_editor_command_payload,
    processing_config_for_command,
)
from anki_audio_quick_editor.editor_split_defaults import split_default_config_updates
from anki_audio_quick_editor.trigger_rules import trigger_rules_from_raw


def test_partial_override_preserves_saved_engine_settings():
    config = AudioProcessingConfig(dereverb=DereverbSettings(algorithm="cathar", cathar_strength=2.0))
    params = parameters_from_raw(dereverb={"dereverb_mix": 0})
    updated = effective_config_for_operation("dereverb", config, params)
    assert updated.dereverb == DereverbSettings(algorithm="cathar", cathar_strength=2.0, mix=0)
    assert config.dereverb.mix == .5
    assert asdict(params)["dereverb_mix"] == 0
    assert "dereverb" in BATCH_OPERATIONS


@pytest.mark.parametrize("engine", ["nara_wpe", "cathar", "localvqe"])
def test_editor_and_saved_defaults_share_parameter_validation(engine):
    raw = {"dereverb_algorithm": engine, "dereverb_mix": .25, "dereverb_taps": 999}
    payload = decode_editor_command_payload(json.dumps({"command": "aqe:dereverb", "overrides": {"dereverb": raw}}))
    config = processing_config_for_command(payload, AudioProcessingConfig())
    saved = split_default_config_updates({"defaults": {"dereverb": raw}})
    assert config.dereverb == AudioProcessingConfig.from_config(saved).dereverb
    assert config.dereverb.algorithm == engine
    assert config.dereverb.taps == 30
    assert config.dereverb.mix == .25


@pytest.mark.parametrize("invalid", [True, float("nan"), float("inf"), None, [], "bad"])
def test_invalid_mix_uses_natural_default(invalid):
    assert DereverbSettings.from_mapping({"dereverb_mix": invalid}).mix == .5


@pytest.mark.parametrize("engine", ["nara_wpe", "cathar", "localvqe"])
def test_preset_and_trigger_keep_engine_settings_when_saved_as_json(tmp_path, engine):
    parameters = {"dereverb_algorithm": engine, "dereverb_mix": .25, "dereverb_cathar_strength": 2}
    preset_raw = {
        "id": "voice", "name": "Natural voice",
        "steps": [{"id": "room", "operation": "dereverb", "parameters": parameters}],
        "graph": {"enabled": False, "parameters": {
            "graph_voice_range": "general", "graph_recording_condition": "auto",
            "graph_smoothness": "smooth", "graph_connect_short_dropouts_ms": 240,
            "graph_voice_lock": "balanced",
        }},
    }
    preset = presets_from_raw(json.loads(json.dumps([preset_raw])))[0]
    rule = trigger_rules_from_raw([{
        "id": "room", "name": "Reduce room reflections", "enabled": True, "event": "add",
        "note_type": {"id": 1, "name": "Basic"}, "source_field": "Audio",
        "action_type": "operation", "operation": "dereverb", "parameters": parameters,
    }])[0]
    assert rule.parameters == preset.steps[0].parameters
    source, output = tmp_path / "source.wav", tmp_path / "result.wav"
    source.write_bytes(b"source")
    adapters = Mock(spec=[field.name for field in fields(ProcessingPresetRunnerAdapters)])
    adapters.make_audio_output_filename.return_value = output.name
    adapters.temp_output_path.return_value = output
    adapters.render_dereverb_audio.side_effect = lambda _source, _config, path: path.write_bytes(b"processed")
    config = AudioProcessingConfig(dereverb=DereverbSettings(taps=17))
    result = run_processing_preset(preset, source_path=source, source_filename=source.name,
                                   config=config, adapters=adapters)
    rendered_config = adapters.render_dereverb_audio.call_args.args[1]
    assert rendered_config.dereverb == DereverbSettings(algorithm=engine, mix=.25, cathar_strength=2, taps=17)
    assert effective_config_for_operation(rule.operation, config, rule.parameters).dereverb == rendered_config.dereverb
    assert result.final_audio_path == output
    assert output.read_bytes() == b"processed"
    assert source.read_bytes() == b"source"
