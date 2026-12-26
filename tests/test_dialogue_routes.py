"""Dialogue uses the shared Denoise operation and protects notes on near silence."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from anki_audio_quick_editor.audio_state import AudioProcessingConfig
from anki_audio_quick_editor.batch_operations import (
    BatchNoteSnapshot,
    process_note_batch_operation,
)
from anki_audio_quick_editor.browser_dialog_state import (
    request_from_batch_start_payload,
)
from anki_audio_quick_editor.editor_actions import decode_editor_command_payload
from anki_audio_quick_editor.editor_callbacks import handle_bridge_command
from anki_audio_quick_editor.editor_runtime import SESSIONS
from anki_audio_quick_editor.errors import NoSpeechDetectedError
from anki_audio_quick_editor.trigger_batch_adapter import process_trigger_operation
from tests.test_editor_convert_callbacks import _patch_common, _setup_editor
from tests.test_editor_presets import _preset_config
from tests.test_trigger_batch_adapter import _operation_rule

_QUIET_MESSAGE = "Dialogue was almost silent."
_DIALOGUE_STEP = {"id": "isolate", "operation": "denoise", "parameters": {"denoise_algorithm": "dialogue"}}


@pytest.mark.parametrize("preset", [False, True])
@pytest.mark.parametrize("quiet", [False, True])
def test_editor_dialogue_routes_and_preserves_original(tmp_path: Path, monkeypatch, preset: bool, quiet: bool) -> None:
    config = _preset_config(graph_enabled=False, steps=[_DIALOGUE_STEP])
    config["denoise_algorithm"] = "voice_only"
    editor, source = _setup_editor(tmp_path, config=config)
    _patch_common(monkeypatch)
    monkeypatch.setattr("anki_audio_quick_editor.editor_runtime.artifact_root", lambda _: tmp_path / "artifacts")
    rendered = []

    def render(path, effective, *, output_path, **kwargs):
        rendered.append(path)
        if preset:
            assert effective.denoise_algorithm == "dialogue"
        if quiet:
            raise NoSpeechDetectedError(_QUIET_MESSAGE)
        output_path.write_bytes(b"dialogue")

    monkeypatch.setattr("anki_audio_quick_editor.editor_dependencies.render_dialogue_audio", render)
    command = json.dumps({
        "command": "aqe:dialogue", "fieldOrd": 0, "overrides": {"denoiseAlgorithm": "dialogue"},
    })
    assert decode_editor_command_payload(command).overrides.denoise_algorithm == "dialogue"
    if preset:
        command = json.dumps({"command": "aqe:preset", "presetId": "clean_graph", "fieldOrd": 0})
    handle_bridge_command(editor, command)

    session = SESSIONS[editor]
    assert rendered == [source]
    assert source.read_bytes() == b"source"
    assert not session.processing.active
    if quiet:
        editor.mw.col.media.write_data.assert_not_called()
        assert editor.note.fields == ["[sound:clip.wav]"]
        assert not session.undo_history.entries
        assert any(_QUIET_MESSAGE in c.args[0] and "warning" in c.args[0] for c in editor.web.eval.call_args_list)
    else:
        filename, data = editor.mw.col.media.write_data.call_args.args
        assert data == b"dialogue"
        assert editor.note.fields == [f"[sound:{filename}]"]
        assert session.undo_history.pop().filename == "clip.wav"


@pytest.mark.parametrize("change", ["field", "operation", "session"])
def test_queued_dialogue_warning_does_not_affect_another_edit(tmp_path: Path, monkeypatch, change: str) -> None:
    editor, _source = _setup_editor(tmp_path)
    _patch_common(monkeypatch)
    session = SESSIONS[editor]
    callbacks = []
    editor.mw.taskman.run_on_main = callbacks.append
    monkeypatch.setattr(
        "anki_audio_quick_editor.editor_dependencies.render_dialogue_audio",
        MagicMock(side_effect=NoSpeechDetectedError(_QUIET_MESSAGE)),
    )

    handle_bridge_command(editor, "aqe:dialogue")
    assert session.processing.active
    if change == "field":
        editor.currentField = 1
    elif change == "operation":
        session.begin_processing(field_index=0, source_filename="clip.wav")
    else:
        del SESSIONS[editor]
    for callback in callbacks:
        callback()

    assert session.processing.active == (change != "field")
    assert all(_QUIET_MESSAGE not in c.args[0] for c in editor.web.eval.call_args_list)
    editor.mw.col.media.write_data.assert_not_called()


@pytest.mark.parametrize("trigger", [False, True])
@pytest.mark.parametrize("quiet", [False, True])
def test_dialogue_batch_and_trigger_use_local_override(tmp_path: Path, monkeypatch, trigger: bool, quiet: bool) -> None:
    source = tmp_path / "clip.wav"
    source.write_bytes(b"source")
    note = BatchNoteSnapshot(10, "Basic", {"Audio": "[sound:clip.wav]"})
    request = request_from_batch_start_payload({
        "operation": "denoise", "source_field": "Audio", "target_field": None,
        "parameters": {"denoise_algorithm": "dialogue"},
    })
    writer = MagicMock(return_value="saved.flac")
    config = AudioProcessingConfig(denoise_algorithm="voice_only", output_format="flac")

    def render(path, effective, *, output_path):
        assert path == source
        assert effective.denoise_algorithm == "dialogue"
        if quiet:
            raise NoSpeechDetectedError(_QUIET_MESSAGE)
        output_path.write_bytes(b"dialogue")

    monkeypatch.setattr("anki_audio_quick_editor.batch_operations_helpers.render_dialogue_audio", render)
    if trigger:
        result = process_trigger_operation(
            note, rule=_operation_rule("denoise", parameters=request.parameters),
            media_dir=tmp_path, config=config, media_writer=writer,
        )
    else:
        result = process_note_batch_operation(
            note, request=request, media_dir=tmp_path, config=config, media_writer=writer,
        )
    assert source.read_bytes() == b"source"
    assert config.denoise_algorithm == "voice_only"
    if quiet:
        assert result.status == "skipped"
        assert _QUIET_MESSAGE in result.message
        writer.assert_not_called()
    else:
        assert result.written
        assert writer.call_args.args[1] == b"dialogue"
