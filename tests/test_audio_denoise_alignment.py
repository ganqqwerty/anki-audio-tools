"""Check speech timing and output policy with the real denoising engines."""

from __future__ import annotations

import math
import subprocess
import wave
from array import array
from pathlib import Path

import pytest

from anki_audio_quick_editor.audio_output_policy import probe_audio_metadata
from anki_audio_quick_editor.audio_processor import (
    find_ffmpeg,
    render_dpdfnet_audio,
    render_noise_reduced_audio,
    render_rnnoise_audio,
    render_voice_only_audio,
)
from anki_audio_quick_editor.audio_state import AudioProcessingConfig
from tests.audio_fixtures import (
    DEEP_FILTER_AVAILABLE,
    _db_drop,
    _decode_mono_pcm16,
    _generate_noisy_speech_like_clip,
    _window_rms,
)

SPEECH = Path(__file__).parents[1] / "e2e/fixtures/audio/3d8ca69aee6_input_48k_mono.wav"
pytestmark = pytest.mark.allow_managed_runtime


@pytest.mark.parametrize(
    ("render", "rate", "channels", "frames"),
    [
        (render_dpdfnet_audio, 16000, 1, 26661),
        (render_dpdfnet_audio, 16000, 1, 26560),
        (render_voice_only_audio, 44100, 2, 73206),
        (render_voice_only_audio, 44100, 2, 73728),
    ],
)
def test_model_renders_keep_the_last_speech_frame(tmp_path, render, rate, channels, frames):
    source = tmp_path / "word.wav"
    output = tmp_path / "clean.wav"
    subprocess.run(
        [str(find_ffmpeg("")), "-v", "error", "-i", str(SPEECH),
         "-af", f"aresample={rate},atrim=end_sample={frames}", "-ac", str(channels), str(source)],
        check=True,
    )
    render(source, AudioProcessingConfig(ffmpeg_path=""), output_path=output)
    with wave.open(str(source), "rb") as original, wave.open(str(output), "rb") as cleaned:
        assert original.getnframes() == cleaned.getnframes() == frames
        assert cleaned.getframerate() == rate
        assert cleaned.getnchannels() == channels
        # The last 10 ms of each crop contain real voiced speech.
        tail = rate // 100
        original.setpos(frames - tail)
        cleaned.setpos(frames - tail)
        reference = array("h", original.readframes(tail))
        actual = array("h", cleaned.readframes(tail))
        assert math.hypot(*actual) > 0.1 * math.hypot(*reference)
        assert math.sumprod(actual, reference) > 0.8 * math.hypot(*actual) * math.hypot(*reference)


@pytest.mark.parametrize("render", [render_noise_reduced_audio, render_rnnoise_audio])
@pytest.mark.parametrize(("start", "length"), [(0, 79680), (0, 79984), (79000, 960)])
def test_denoise_preserves_alignment_and_active_end(tmp_path: Path, render, start: int, length: int) -> None:
    # End in the middle of voiced speech, on and between 10 ms frame boundaries.
    source = tmp_path / "word.wav"
    output = tmp_path / "clean.wav"
    with wave.open(str(SPEECH), "rb") as speech, wave.open(str(source), "wb") as clip:
        speech.setpos(start)
        pcm = speech.readframes(length)
        clip.setparams(speech.getparams())
        clip.writeframes(pcm)

    render(source, AudioProcessingConfig(output_format="source"), output_path=output)

    with wave.open(str(output), "rb") as cleaned:
        assert cleaned.getnframes() == length
        original = array("h", pcm)
        result = array("h", cleaned.readframes(length))
    # A delayed signal can be the right length and still lose the last phoneme.
    similarity = math.sumprod(original, result) / math.sqrt(
        math.sumprod(original, original) * math.sumprod(result, result)
    )
    assert similarity > 0.80
    assert math.hypot(*result[-480:]) > 0.05 * math.hypot(*original[-480:])


@pytest.mark.parametrize("render", [render_noise_reduced_audio, render_rnnoise_audio])
def test_denoise_uses_source_rate_and_channels_for_encoding(tmp_path: Path, render) -> None:
    source = tmp_path / "stereo.wav"
    output = tmp_path / "clean.wav"
    with wave.open(str(SPEECH), "rb") as speech, wave.open(str(source), "wb") as clip:
        clip.setparams((2, 2, 44100, 0, "NONE", "not compressed"))
        clip.writeframes(speech.readframes(88200))

    render(source, AudioProcessingConfig(output_format="source"), output_path=output)

    with wave.open(str(output), "rb") as cleaned:
        assert cleaned.getframerate() == 44100
        assert cleaned.getnchannels() == 2
        assert cleaned.getnframes() == 44100


@pytest.mark.parametrize(
    ("extension", "encoder", "codec"),
    [("mp3", "libmp3lame", "mp3"), ("ogg", "libvorbis", "vorbis")],
)
def test_standard_denoise_preserves_compressed_source_settings(tmp_path, extension, encoder, codec):
    config = AudioProcessingConfig(ffmpeg_path="")
    source = tmp_path / f"speech.{extension}"
    output = tmp_path / f"clean.{extension}"
    subprocess.run(
        [str(find_ffmpeg("")), "-v", "error", "-i", str(SPEECH), "-t", "1.66",
         "-ar", "44100", "-c:a", encoder, "-b:a", "64k", str(source)],
        check=True,
    )

    render_noise_reduced_audio(source, config, output_path=output)

    info = probe_audio_metadata(output, config)
    assert (info.codec_name, info.sample_rate, info.channels, info.bit_rate) == (codec, 44100, 1, 64000)


def test_render_noise_reduced_audio_reduces_measured_noise_floor(tmp_path: Path) -> None:
    if not DEEP_FILTER_AVAILABLE:
        pytest.fail("deep-filter is required for denoise quality smoke tests")

    source = tmp_path / "noisy_speech_like.wav"
    output = tmp_path / "denoised.mp3"
    _generate_noisy_speech_like_clip(source)

    input_samples = _decode_mono_pcm16(source)
    input_noise_rms = _window_rms(input_samples, start_s=0.05, end_s=0.30)
    input_signal_rms = _window_rms(input_samples, start_s=0.55, end_s=1.10)

    result = render_noise_reduced_audio(
        source,
        AudioProcessingConfig(deep_filter_post_filter=True),
        output_path=output,
    )

    output_samples = _decode_mono_pcm16(output)
    output_noise_rms = _window_rms(output_samples, start_s=0.05, end_s=0.30)
    output_signal_rms = _window_rms(output_samples, start_s=0.55, end_s=1.10)

    assert result.output_path == output
    assert output.is_file()
    assert result.duration_ms is not None
    assert 1400 <= result.duration_ms <= 1800
    assert _db_drop(input_noise_rms, output_noise_rms) >= 3.0
    assert _db_drop(input_signal_rms, output_signal_rms) < 12.0
