"""Real editor and FFmpeg regressions for codec policy and preset no-op steps."""

import subprocess
from pathlib import Path

import pytest

from e2e.conftest import import_runtime_addon_module
from e2e.editor_note_helpers import (
    _basic_audio_note,
    _button_selector,
    _configure_ffmpeg,
    _open_editor,
)
from e2e.helpers import click_selector
from e2e.test_editor_convert_workflow import _wait_for_generated_audio
from e2e.test_trigger_action_workflows import _graph_parameters


def test_editor_converts_96khz_wav_to_supported_mp3_rate(anki_mw, ffmpeg_config):
    media = Path(anki_mw.col.media.dir())
    source = media / "high-rate-conversion.wav"
    subprocess.run([ffmpeg_config.ffmpeg_path, "-y", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=96000:duration=1", str(source)], check=True, capture_output=True)
    original = source.read_bytes()
    note = _basic_audio_note(anki_mw, source.name)
    _configure_ffmpeg(anki_mw, ffmpeg_config, output_format="mp3")
    editor, parent = _open_editor(anki_mw, note)
    try:
        click_selector(editor.web, _button_selector("aqe:convert"), timeout=10)
        name = _wait_for_generated_audio(note, media, source.name, suffix=".mp3")
        metadata = import_runtime_addon_module(".audio_output_policy").probe_audio_metadata(media / name, ffmpeg_config)
        assert metadata.codec_name == "mp3"
        assert metadata.sample_rate == 48000
        duration = import_runtime_addon_module(".audio_processor").probe_duration_ms(media / name, ffmpeg_config)
        assert 950 <= duration <= 1150
        assert source.read_bytes() == original
    finally:
        editor.set_note(None)
        parent.close()


@pytest.mark.parametrize("compact", [False, True])
def test_editor_preset_preserves_format_and_continues_compact_step(anki_mw, ffmpeg_config, compact):
    media = Path(anki_mw.col.media.dir())
    source = media / ("preset-compact.mp3" if compact else "preset-source.wav")
    codec = ["-codec:a", "libmp3lame", "-b:a", "16k"] if compact else []
    subprocess.run([ffmpeg_config.ffmpeg_path, "-y", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=16000:duration=1.5", *codec, str(source)], check=True, capture_output=True)
    original = source.read_bytes()
    steps = [{"id": "faster", "operation": "faster", "parameters": {"speed_step": 1.25}}]
    if compact:
        steps.insert(0, {"id": "compact", "operation": "reduce_size", "parameters": {"size_reduction_mode": "normal"}})
    note = _basic_audio_note(anki_mw, source.name)
    _configure_ffmpeg(anki_mw, ffmpeg_config, output_format="wav" if compact else "mp3", audio_processing_presets=[{
        "id": "format-regression", "name": "Format regression", "steps": steps,
        "graph": {"enabled": False, "parameters": _graph_parameters()},
    }])
    editor, parent = _open_editor(anki_mw, note)
    try:
        click_selector(editor.web, _button_selector("aqe:preset"), timeout=10)
        name = _wait_for_generated_audio(note, media, source.name, suffix=source.suffix)
        metadata = import_runtime_addon_module(".audio_output_policy").probe_audio_metadata(media / name, ffmpeg_config)
        assert metadata.codec_name == ("mp3" if compact else "pcm_s16le")
        duration = import_runtime_addon_module(".audio_processor").probe_duration_ms(media / name, ffmpeg_config)
        assert 1050 <= duration <= 1400
        assert source.read_bytes() == original
    finally:
        editor.set_note(None)
        parent.close()


def test_editor_preset_normalizes_mp3_after_another_edit(anki_mw, ffmpeg_config):
    media = Path(anki_mw.col.media.dir())
    source = media / "preset-levels.mp3"
    speech = Path(__file__).parent / "fixtures/audio/3d8ca69aee6_input_48k_mono.wav"
    subprocess.run(
        [ffmpeg_config.ffmpeg_path, "-y", "-i", str(speech), "-codec:a", "libmp3lame", "-b:a", "64k", str(source)],
        check=True, capture_output=True,
    )
    original = source.read_bytes()
    note = _basic_audio_note(anki_mw, source.name)
    _configure_ffmpeg(anki_mw, ffmpeg_config, output_format="wav", audio_processing_presets=[{
        "id": "level", "name": "Level", "steps": [
            {"id": "quiet", "operation": "volume_down", "parameters": {"volume_step_db": 3}},
            {"id": "level", "operation": "normalize_volume", "parameters": {}},
        ],
        "graph": {"enabled": False, "parameters": _graph_parameters()},
    }])
    editor, parent = _open_editor(anki_mw, note)
    try:
        click_selector(editor.web, _button_selector("aqe:preset"), timeout=10)
        name = _wait_for_generated_audio(note, media, source.name, suffix=".mp3")
        output = media / name
        metadata = import_runtime_addon_module(".audio_output_policy").probe_audio_metadata(output, ffmpeg_config)
        assert metadata.codec_name == "mp3"
        assert metadata.bit_rate == 64000
        meter = subprocess.run(
            [ffmpeg_config.ffmpeg_path, "-i", str(output), "-af", "ebur128=peak=true", "-f", "null", "-"],
            check=True, capture_output=True, text=True,
        )
        assert float(meter.stderr.rsplit("Peak:", 1)[1].split()[0]) < 0
        assert float(meter.stderr.rsplit("I:", 1)[1].split()[0]) == pytest.approx(-16, abs=1.5)
        assert source.read_bytes() == original
    finally:
        editor.set_note(None)
        parent.close()
