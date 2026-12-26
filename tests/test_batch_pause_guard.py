"""Exercise the same pause safety stop through Browser and trigger adapters."""

from __future__ import annotations

import subprocess
import wave
from pathlib import Path

import pytest

from anki_audio_quick_editor import audio_pause_pipeline_stage
from anki_audio_quick_editor.audio_operation_params import AudioOperationParameters
from anki_audio_quick_editor.audio_state import AudioProcessingConfig
from anki_audio_quick_editor.batch_operations import (
    BatchNoteSnapshot,
    BatchRunRequest,
    process_note_batch_operation,
)
from anki_audio_quick_editor.trigger_batch_adapter import process_trigger_operation
from anki_audio_quick_editor.trigger_preset_adapter import process_trigger_preset
from tests.test_audio_processing_preset_runner import _graph, _preset
from tests.test_trigger_batch_adapter import _operation_rule
from tests.test_trigger_preset_adapter import _rule


@pytest.mark.allow_managed_runtime
@pytest.mark.parametrize("via_trigger", [False, True])
@pytest.mark.parametrize("via_preset", [False, True])
@pytest.mark.parametrize(("detector", "length_ms"), [("silero_vad", 200), ("silencedetect", 1000)])
def test_pause_guard_skips_whole_item_without_writing_audio_or_graph(
    tmp_path: Path, via_trigger: bool, via_preset: bool, detector: str, length_ms: int,
) -> None:
    source = tmp_path / "quiet.wav"
    with wave.open(str(source), "wb") as writer:
        writer.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        writer.writeframes(bytes(length_ms * 32))
    original = source.read_bytes()
    fields = {"Audio": "before [sound:quiet.wav] after", "Graph": "existing graph"}
    note = BatchNoteSnapshot(10, "Basic", fields.copy())
    writes: list[str] = []

    def write(name: str, _data: bytes) -> str:
        writes.append(name)
        return name

    config = AudioProcessingConfig(pause_detection_algorithm=detector)
    params = AudioOperationParameters(pause_preprocess_denoise=False)
    preset = _preset({
        "id": "clean",
        "name": "Clean",
        "steps": [
            {"id": "first", "operation": "volume_down"},
            {"id": "pause", "operation": "remove_pauses", "parameters": {"pause_preprocess_denoise": False}},
            {"id": "last", "operation": "volume_up"},
        ],
        "graph": _graph(True),
    })
    artifacts = tmp_path / "artifacts"
    if via_trigger and via_preset:
        result = process_trigger_preset(
            note, rule=_rule("Graph"), presets=(preset,), config=config,
            media_dir=tmp_path, media_writer=write, artifact_root=artifacts,
        )
    elif via_trigger:
        result = process_trigger_operation(
            note, rule=_operation_rule("remove_pauses", parameters=params), config=config,
            media_dir=tmp_path, media_writer=write, artifact_root=artifacts,
        )
    else:
        request = BatchRunRequest(
            operation="preset", source_field="Audio", preset_id=preset.id, preset=preset,
            audio_target_field="Audio", graph_target_field="Graph",
        ) if via_preset else BatchRunRequest("remove_pauses", "Audio", parameters=params)
        result = process_note_batch_operation(
            note, request=request, config=config,
            media_dir=tmp_path, media_writer=write, artifact_root=artifacts,
        )
    assert result.status == "skipped"
    assert "would remove the entire clip" in result.message
    assert result.audio_filename == source.name
    assert result.written_filename is None
    assert result.target_html is None
    assert not result.field_updates
    assert note.fields == fields
    assert not writes
    assert source.read_bytes() == original


@pytest.mark.allow_managed_runtime
@pytest.mark.parametrize(("stderr", "write_output", "reason"), [
    ("0.010 -- 0.180", False, "valid speech WAV"),
    ("", True, "do not match"),
    ("0.010 -- 0.160\n0.170 -- ???", True, "malformed speech timestamps"),
    ("0.120 -- 0.040", True, "invalid speech timestamps"),
])
def test_invalid_detector_output_is_a_failure_even_below_minimum_pause_length(
    tmp_path: Path, monkeypatch, stderr: str, write_output: bool, reason: str,
) -> None:
    source = tmp_path / "quiet.wav"
    with wave.open(str(source), "wb") as writer:
        writer.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        writer.writeframes(bytes(200 * 32))

    run = audio_pause_pipeline_stage.run_pipeline_stage

    def corrupt_silero(stage, command, *args, **kwargs):
        if stage != "silero_vad_analysis":
            return run(stage, command, *args, **kwargs)
        if write_output:
            Path(command[-1]).write_bytes(source.read_bytes())
        return subprocess.CompletedProcess(command, 0, "", stderr)

    monkeypatch.setattr(audio_pause_pipeline_stage, "run_pipeline_stage", corrupt_silero)
    writes: list[str] = []
    result = process_note_batch_operation(
        BatchNoteSnapshot(1, "Basic", {"Audio": "[sound:quiet.wav]"}),
        request=BatchRunRequest("remove_pauses", "Audio"),
        config=AudioProcessingConfig(pause_detection_algorithm="silero_vad"),
        media_dir=tmp_path,
        media_writer=lambda name, _data: writes.append(name) or name,
        artifact_root=tmp_path / "artifacts",
    )
    assert result.failure
    assert reason in result.message
    assert not writes
