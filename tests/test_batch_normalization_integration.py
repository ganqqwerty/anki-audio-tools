"""Exercise FFmpeg analysis, encoding and repeat runs on real media."""

import subprocess
from pathlib import Path

import pytest

from anki_audio_quick_editor.audio_processor import find_ffmpeg
from anki_audio_quick_editor.audio_state import AudioProcessingConfig
from anki_audio_quick_editor.batch_normalization import render_normalized
from anki_audio_quick_editor.errors import AudioProcessingError
from tests.audio_fixtures import FFMPEG_AVAILABLE, FFMPEG_SKIP_REASON
from tests.media_oracles import decode_mono_f32


@pytest.mark.parametrize(("duration", "channels", "fmt"), [(0.2, 1, "wav"), (0.4, 2, "wav"), (1, 2, "mp3")])
def test_analysis_padding_and_repeat_run(tmp_path: Path, duration, channels, fmt):
    assert FFMPEG_AVAILABLE, FFMPEG_SKIP_REASON
    config = AudioProcessingConfig(output_format=fmt)
    ffmpeg = find_ffmpeg(config.ffmpeg_path)
    source = tmp_path / "tone.wav"
    subprocess.run(
        [str(ffmpeg), "-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}",
         "-ac", str(channels), str(source)], capture_output=True, check=True,
    )
    output, _ = render_normalized(source, config, tmp_path)
    assert output is not None
    assert output.suffix == f".{fmt}"
    samples = decode_mono_f32(ffmpeg, output)
    assert len(samples) / 48000 == pytest.approx(duration, abs=0.002)
    assert max(map(abs, samples)) < 1
    assert render_normalized(output, config, tmp_path) == (None, "already matched")


def test_silent_and_corrupt_audio(tmp_path: Path):
    assert FFMPEG_AVAILABLE, FFMPEG_SKIP_REASON
    config = AudioProcessingConfig()
    source = tmp_path / "silence.wav"
    subprocess.run(
        [str(find_ffmpeg(config.ffmpeg_path)), "-f", "lavfi", "-i", "anullsrc", "-t", "1", str(source)],
        capture_output=True, check=True,
    )
    assert render_normalized(source, config, tmp_path)[0] is None
    source.write_bytes(b"invalid audio")
    with pytest.raises(AudioProcessingError):
        render_normalized(source, config, tmp_path)
