"""Keep a preset's working audio separate from its final encoding policy."""

from __future__ import annotations

import json
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from anki_audio_quick_editor.audio_output_policy import probe_audio_metadata
from anki_audio_quick_editor.audio_processing_preset_runner import run_processing_preset
from anki_audio_quick_editor.audio_processing_presets import presets_from_raw
from anki_audio_quick_editor.audio_state import AudioProcessingConfig
from anki_audio_quick_editor.batch_operation_processing import (
    batch_preset_runner_adapters,
)
from anki_audio_quick_editor.trigger_operation_support import trigger_operation_deps
from tests.audio_fixtures import _ffmpeg_paths, _run_ffmpeg
from tests.test_audio_processing_preset_runner import FakeAdapters, _graph, _preset


def _recipe(*operations: str, target: str = "m4a"):
    steps = [
        {"id": str(i), "operation": op, "parameters": {"target_format": target} if op == "convert" else {}}
        for i, op in enumerate(operations)
    ]
    return _preset({"id": "a", "name": "Example", "steps": steps, "graph": _graph()})


@pytest.mark.parametrize("operations", [
    ("faster", "volume_down", "normalize_volume"),
    ("convert", "faster", "volume_down"),
    ("denoise", "convert", "normalize_volume"),
    ("volume_down", "convert"),
])
def test_preset_only_compresses_final_audio(tmp_path, operations):
    source = tmp_path / "clip.mp3"
    source.write_bytes(b"source")
    fake = FakeAdapters(tmp_path)
    adapters = replace(fake.as_adapters(), measure_normalization_gain=lambda *_: (0, "already matched"))
    result = run_processing_preset(
        _recipe(*operations), source_path=source, source_filename=source.name,
        config=AudioProcessingConfig(), adapters=adapters,
    )
    assert result.final_audio_path == fake.paths[-1]
    assert result.final_audio_name == fake.paths[-1].name
    assert result.final_audio_path.suffix == (".m4a" if "convert" in operations else ".mp3")
    assert all(p.suffix == ".wav" and not p.parent.exists() for p in fake.paths[:-1])
    assert source.read_bytes() == b"source"


def test_normalization_noop_does_not_create_media(tmp_path):
    source = tmp_path / "clip.wav"
    fake = FakeAdapters(tmp_path)
    adapters = replace(fake.as_adapters(), measure_normalization_gain=lambda *_: (0, "silence"))
    result = run_processing_preset(
        _recipe("normalize_volume"), source_path=source, source_filename=source.name,
        config=AudioProcessingConfig(), adapters=adapters,
    )
    assert not result.changed
    assert result.steps[0].status == "skipped"
    assert result.steps[0].message == "silence"
    assert not fake.paths


@pytest.mark.allow_managed_runtime
def test_factory_preset_keeps_mp3_bitrate_and_controls_decoded_peaks(tmp_path):
    root = Path(__file__).parents[1]
    config = json.loads((root / "addon/anki_audio_quick_editor/config.json").read_text())
    preset = presets_from_raw(config["audio_processing_presets"])[0]
    speech = root / "e2e/fixtures/audio/3d8ca69aee6_input_48k_mono.wav"
    source = tmp_path / "speech.mp3"
    _run_ffmpeg("-i", str(speech), "-codec:a", "libmp3lame", "-b:a", "64k", str(source))
    original = source.read_bytes()
    adapters = batch_preset_runner_adapters(trigger_operation_deps())
    fake = FakeAdapters(tmp_path)
    cfg = AudioProcessingConfig(ffmpeg_path=str(_ffmpeg_paths()[0]))
    result = run_processing_preset(
        preset, source_path=source, source_filename=source.name, config=cfg,
        adapters=replace(adapters, temp_output_path=fake.temp_output_path), artifact_root=tmp_path / "logs",
    )
    assert [p.suffix for p in fake.paths] == [".wav", ".wav", ".mp3"]
    final = result.final_audio_path
    assert final == fake.paths[-1]
    assert final.is_file()
    assert probe_audio_metadata(final, cfg).bit_rate == 64000
    _check_decoded_levels(final)
    assert source.read_bytes() == original
    assert all(not path.parent.exists() for path in fake.paths[:-1])


@pytest.mark.parametrize(("rate", "bitrate", "status"), [(16000, 16, "skipped"), (48000, 128, "rendered")])
def test_smaller_after_pcm_uses_real_source_as_reference(tmp_path, rate, bitrate, status):
    source = tmp_path / "source.mp3"
    _run_ffmpeg("-f", "lavfi", "-i", f"sine=frequency=440:sample_rate={rate}:duration=2",
                "-codec:a", "libmp3lame", "-b:a", f"{bitrate}k", str(source))
    original = source.read_bytes()
    fake = FakeAdapters(tmp_path)
    adapters = batch_preset_runner_adapters(trigger_operation_deps())
    cfg = AudioProcessingConfig()
    result = run_processing_preset(
        _recipe("volume_down", "reduce_size"), source_path=source, source_filename=source.name,
        config=cfg, adapters=replace(adapters, temp_output_path=fake.temp_output_path),
    )
    assert [step.status for step in result.steps] == ["rendered", status]
    assert fake.paths[0].suffix == ".wav"
    final = result.final_audio_path
    assert final is not None
    assert final.suffix == ".mp3"
    assert probe_audio_metadata(final, cfg).bit_rate <= min(bitrate, 64) * 1000
    if status == "rendered":
        assert final.stat().st_size < len(original)
    assert all(not path.parent.exists() for path in fake.paths if path != final)
    assert source.read_bytes() == original


@pytest.mark.parametrize("ext", ["m4a", "mp3"])
def test_normalization_after_conversion_checks_decoded_peak(tmp_path, ext):
    source = tmp_path / "speech.wav"
    speech = Path(__file__).parents[1] / "e2e/fixtures/audio/3d8ca69aee6_input_48k_mono.wav"
    _run_ffmpeg("-i", str(speech), "-af", "volume=6dB", str(source))
    adapters = batch_preset_runner_adapters(trigger_operation_deps())
    fake = FakeAdapters(tmp_path)
    result = run_processing_preset(
        _recipe("convert", "normalize_volume", target=ext), source_path=source, source_filename=source.name,
        config=AudioProcessingConfig(), adapters=replace(adapters, temp_output_path=fake.temp_output_path),
    )
    assert result.steps[-1].status == "rendered"
    assert len(fake.paths) == 1
    final = result.final_audio_path
    assert final is not None
    assert final.suffix == "." + ext
    _check_decoded_levels(final)


def _check_decoded_levels(final: Path) -> None:
    meter = subprocess.run(
        [str(_ffmpeg_paths()[0]), "-i", str(final), "-af", "ebur128=peak=true", "-f", "null", "-"],
        check=True, capture_output=True, text=True,
    )
    assert float(meter.stderr.rsplit("Peak:", 1)[1].split()[0]) < 0
    assert float(meter.stderr.rsplit("I:", 1)[1].split()[0]) == pytest.approx(-16, abs=1)


@pytest.mark.allow_managed_runtime
def test_skipped_final_step_keeps_vorbis_format(tmp_path):
    source = Path(__file__).parents[1] / "e2e/fixtures/audio/forvo_Vertrag.ogg"
    cfg = AudioProcessingConfig(ffmpeg_path="")
    fake = FakeAdapters(tmp_path)
    adapters = replace(
        batch_preset_runner_adapters(trigger_operation_deps()),
        temp_output_path=fake.temp_output_path,
        measure_normalization_gain=lambda *_: (0.0, "already matched"),
    )
    result = run_processing_preset(
        _recipe("volume_down", "normalize_volume"), source_path=source, source_filename=source.name,
        config=cfg, adapters=adapters,
    )
    assert [step.status for step in result.steps] == ["rendered", "skipped"]
    assert [path.suffix for path in fake.paths] == [".wav", ".ogg"]
    assert result.final_audio_path == fake.paths[-1]
    assert probe_audio_metadata(fake.paths[-1], cfg).codec_name == "vorbis"
