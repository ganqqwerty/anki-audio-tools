"""Region and smoke rendering tests."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from anki_audio_quick_editor.audio_processor import (
    find_ffmpeg,
    format_ffmpeg_command,
    probe_duration_ms,
    render_audio,
    render_audio_region_deleted,
    render_audio_region_kept,
)
from anki_audio_quick_editor.audio_state import AudioEditState, AudioProcessingConfig
from anki_audio_quick_editor.errors import AudioProcessingError

FFMPEG = str(Path("/bin/ffmpeg"))


def test_render_audio_region_deleted_uses_concat_filter(monkeypatch, tmp_path: Path) -> None:
    calls: list[tuple[list[str], bool, bool, bool]] = []
    durations = iter([2000, 1250])
    commands: list[tuple[str, ...]] = []
    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.find_ffmpeg", lambda _path: Path("/bin/ffmpeg"))
    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.probe_duration_ms", lambda *_args: next(durations))
    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.resolve_output_policy",
                        lambda *_args, **_kwargs: _mp3_policy())
    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.subprocess.run",
        lambda cmd, capture_output, text, check, **_kwargs: calls.append((cmd, capture_output, text, check))
                                                            or SimpleNamespace(returncode=0, stdout="", stderr=""),
    )
    output = tmp_path / "cut.mp3"
    result = render_audio_region_deleted(
        tmp_path / "source.wav",
        500,
        1250,
        AudioProcessingConfig(),
        output_path=output,
        on_command=commands.append,
    )
    filter_complex = (
        "[0:a]atrim=start=0.000:end=0.500,asetpts=PTS-STARTPTS,afade=t=out:st=0.4970:d=0.003[a0];"
        "[0:a]atrim=start=1.250:end=2.000,asetpts=PTS-STARTPTS,afade=t=in:d=0.003[a1];"
        "[a0][a1]concat=n=2:v=0:a=1[out]"
    )
    expected_command = (
        FFMPEG,
        "-y",
        "-i",
        str(tmp_path / "source.wav"),
        "-vn",
        "-filter_complex",
        filter_complex,
        "-map",
        "[out]",
        "-xerror", "-abort_on", "empty_output",
        "-codec:a",
        "libmp3lame",
        "-b:a",
        "192k",
        "-ar",
        "44100",
        "-ac",
        "1",
        str(output),
    )
    assert calls == [(list(expected_command), True, True, False)]
    assert commands == [expected_command]
    assert result.output_path == output
    assert result.command == expected_command
    assert result.duration_ms == 1250


def test_render_audio_region_kept_uses_single_trim_filter(monkeypatch, tmp_path: Path) -> None:
    calls: list[tuple[list[str], bool, bool, bool]] = []
    durations = iter([2000, 750])
    commands: list[tuple[str, ...]] = []
    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.find_ffmpeg", lambda _path: Path("/bin/ffmpeg"))
    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.probe_duration_ms", lambda *_args: next(durations))
    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.resolve_output_policy",
                        lambda *_args, **_kwargs: _mp3_policy())
    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.subprocess.run",
        lambda cmd, capture_output, text, check, **_kwargs: calls.append((cmd, capture_output, text, check))
                                                            or SimpleNamespace(returncode=0, stdout="", stderr=""),
    )
    output = tmp_path / "kept.mp3"
    result = render_audio_region_kept(
        tmp_path / "source.wav",
        500,
        1250,
        AudioProcessingConfig(),
        output_path=output,
        on_command=commands.append,
    )
    expected_command = (
        FFMPEG,
        "-y",
        "-i",
        str(tmp_path / "source.wav"),
        "-vn",
        "-filter_complex",
        "[0:a]atrim=start=0.500:end=1.250,asetpts=PTS-STARTPTS,"
        "afade=t=in:d=0.003,afade=t=out:st=0.7470:d=0.003[out]",
        "-map",
        "[out]",
        "-xerror", "-abort_on", "empty_output",
        "-codec:a",
        "libmp3lame",
        "-b:a",
        "192k",
        "-ar",
        "44100",
        "-ac",
        "1",
        str(output),
    )
    assert calls == [(list(expected_command), True, True, False)]
    assert commands == [expected_command]
    assert result.output_path == output
    assert result.command == expected_command
    assert result.duration_ms == 750


def test_render_audio_uses_default_error_message_for_blank_stderr(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.find_ffmpeg", lambda _path: Path("/bin/ffmpeg"))
    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.probe_duration_ms", lambda *_args: 1000)
    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.build_audio_filters", lambda *_args: "filters")
    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.resolve_output_policy",
                        lambda *_args, **_kwargs: _mp3_policy())
    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.subprocess.run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=1, stdout="", stderr="   "),
    )
    with pytest.raises(AudioProcessingError, match="Audio processing failed."):
        render_audio(
            tmp_path / "source.wav",
            AudioEditState("clip.wav"),
            AudioProcessingConfig(),
            output_path=tmp_path / "output.mp3",
        )


def _mp3_policy() -> SimpleNamespace:
    return SimpleNamespace(
        extension=".mp3",
        mime_type="audio/mpeg",
        codec_args=("-codec:a", "libmp3lame", "-b:a", "192k", "-ar", "44100", "-ac", "1"),
    )


@pytest.mark.allow_managed_runtime
def test_render_audio_smoke_with_path_spaces_and_non_ascii(tmp_path: Path) -> None:
    source_dir = tmp_path / "media with spaces"
    source_dir.mkdir()
    source = source_dir / "短い clip.wav"
    output = tmp_path / "edited preview.mp3"
    ffmpeg_path = find_ffmpeg(AudioProcessingConfig().ffmpeg_path)
    subprocess.run(
        [str(ffmpeg_path), "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=1", str(source)],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    result = render_audio(
        source,
        AudioEditState("短い clip.wav", left_trim_ms=100, speed=1.05),
        AudioProcessingConfig(),
        output_path=output,
    )
    assert result.output_path == output
    assert " -y -i " in format_ffmpeg_command(result.command)
    assert output.is_file()
    assert 700 <= probe_duration_ms(output, AudioProcessingConfig()) <= 1000


@pytest.mark.allow_managed_runtime
def test_render_audio_region_kept_smoke_outputs_selected_duration(tmp_path: Path) -> None:
    source = tmp_path / "source.wav"
    output = tmp_path / "kept.mp3"
    ffmpeg_path = find_ffmpeg(AudioProcessingConfig().ffmpeg_path)
    subprocess.run(
        [str(ffmpeg_path), "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", str(source)],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    result = render_audio_region_kept(source, 500, 1250, AudioProcessingConfig(), output_path=output)
    probed_duration_ms = probe_duration_ms(output, AudioProcessingConfig())
    assert result.output_path == output
    assert output.is_file()
    assert result.duration_ms == probed_duration_ms
    assert 650 <= probed_duration_ms <= 900
