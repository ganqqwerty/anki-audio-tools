"""Noise-reduction and playback command builders."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from .ffmpeg_output_contracts import (
    validate_final_ffmpeg_output,
    validate_intermediate_ffmpeg_output,
)

# FFmpeg can otherwise report success after skipping damaged packets or encoding no frames.
FFMPEG_RENDER_CHECKS = ("-xerror", "-abort_on", "empty_output")
FFMPEG_AUDIO_CODEC_ARG = "-codec:a"
DEFAULT_MP3_CODEC_ARGS = (FFMPEG_AUDIO_CODEC_ARG, "libmp3lame", "-q:a", "4")
# The bundled RNNoise 0.2 CLI emits a two-frame delay at 48 kHz.
_RNNOISE_DELAY_SAMPLES = 960


def build_deep_filter_prepare_command(
    ffmpeg_path: Path,
    source_path: Path,
    output_wav_path: Path,
) -> tuple[str, ...]:
    """Build the ffmpeg command that prepares a 48 kHz mono WAV for DeepFilterNet."""
    codec_args = (FFMPEG_AUDIO_CODEC_ARG, "pcm_s16le")
    validate_intermediate_ffmpeg_output(output_wav_path, codec_args)
    return (
        str(ffmpeg_path),
        "-y",
        "-i",
        str(source_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "48000",
        *FFMPEG_RENDER_CHECKS,
        *codec_args,
        str(output_wav_path),
    )


def build_silero_vad_prepare_command(
    ffmpeg_path: Path,
    source_path: Path,
    output_wav_path: Path,
) -> tuple[str, ...]:
    """Build the ffmpeg command that prepares 16 kHz mono WAV for Silero VAD."""
    codec_args = (FFMPEG_AUDIO_CODEC_ARG, "pcm_s16le")
    validate_intermediate_ffmpeg_output(output_wav_path, codec_args)
    return (
        str(ffmpeg_path),
        "-y",
        "-i",
        str(source_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        *FFMPEG_RENDER_CHECKS,
        *codec_args,
        str(output_wav_path),
    )


def build_silero_vad_command(
    silero_vad_path: Path,
    model_path: Path,
    input_wav_path: Path,
    output_wav_path: Path,
    *,
    threshold: float,
    min_silence_seconds: float,
    min_speech_seconds: float,
) -> tuple[str, ...]:
    """Build the Sherpa ONNX Silero VAD command for one prepared WAV file."""
    return (
        str(silero_vad_path),
        f"--silero-vad-model={model_path}",
        f"--silero-vad-threshold={threshold:g}",
        f"--silero-vad-min-silence-duration={min_silence_seconds:g}",
        f"--silero-vad-min-speech-duration={min_speech_seconds:g}",
        "--vad-num-threads=1",
        "--print-args=false",
        str(input_wav_path),
        str(output_wav_path),
    )


def build_deep_filter_command(
    deep_filter_path: Path,
    input_wav_path: Path,
    output_dir: Path,
    *,
    post_filter: bool,
) -> tuple[str, ...]:
    """Build the DeepFilterNet command for one prepared WAV file."""
    command = [str(deep_filter_path), "-D"]
    if post_filter:
        command.append("--pf")
    command.extend(("-o", str(output_dir), str(input_wav_path)))
    return tuple(command)


def build_rnnoise_prepare_command(
    ffmpeg_path: Path,
    source_path: Path,
    output_raw_path: Path,
) -> tuple[str, ...]:
    """Prepare mono PCM and flush RNNoise's delayed final frames at 48 kHz."""
    codec_args = (FFMPEG_AUDIO_CODEC_ARG, "pcm_s16le")
    validate_intermediate_ffmpeg_output(output_raw_path, codec_args, muxer="s16le")
    return (
        str(ffmpeg_path),
        "-y",
        "-i",
        str(source_path),
        "-vn",
        "-af",
        f"aresample=48000,apad=pad_len={_RNNOISE_DELAY_SAMPLES}",
        "-ac",
        "1",
        "-ar",
        "48000",
        "-f",
        "s16le",
        *FFMPEG_RENDER_CHECKS,
        *codec_args,
        str(output_raw_path),
    )


def build_rnnoise_command(
    rnnoise_path: Path,
    input_raw_path: Path,
    output_raw_path: Path,
) -> tuple[str, ...]:
    """Build the RNNoise command for one prepared raw PCM file."""
    return (
        str(rnnoise_path),
        "denoise",
        "--input",
        str(input_raw_path),
        "--output",
        str(output_raw_path),
        "--overwrite",
        "--json",
    )


def build_dpdfnet_command(
    dpdfnet_path: Path,
    input_path: Path,
    output_wav_path: Path,
    *,
    attn_limit_db: float,
) -> tuple[str, ...]:
    """Build the DPDFNet command for one source audio file."""
    return (
        str(dpdfnet_path),
        "enhance",
        "--attn-limit-db",
        f"{attn_limit_db:g}",
        str(input_path),
        str(output_wav_path),
    )


def build_rnnoise_encode_command(
    ffmpeg_path: Path,
    source_raw_path: Path,
    output_path: Path,
    codec_args: Sequence[str] = DEFAULT_MP3_CODEC_ARGS,
) -> tuple[str, ...]:
    """Remove RNNoise's startup delay before resampling or encoding."""
    resolved_codec_args = tuple(codec_args)
    validate_final_ffmpeg_output(output_path, resolved_codec_args)
    return (
        str(ffmpeg_path),
        "-y",
        "-f",
        "s16le",
        "-ar",
        "48000",
        "-ac",
        "1",
        "-i",
        str(source_raw_path),
        "-vn",
        "-af",
        f"atrim=start_sample={_RNNOISE_DELAY_SAMPLES},asetpts=PTS-STARTPTS",
        *FFMPEG_RENDER_CHECKS,
        *resolved_codec_args,
        str(output_path),
    )


def build_spleeter_prepare_command(
    ffmpeg_path: Path,
    source_path: Path,
    output_wav_path: Path,
    *,
    pad_samples: int,
) -> tuple[str, ...]:
    """Prepare 44.1 kHz stereo WAV with enough context for Spleeter's final window."""
    codec_args = (FFMPEG_AUDIO_CODEC_ARG, "pcm_s16le")
    validate_intermediate_ffmpeg_output(output_wav_path, codec_args)
    return (
        str(ffmpeg_path),
        "-y",
        "-i",
        str(source_path),
        "-vn",
        "-af",
        f"aresample=44100,apad=pad_len={pad_samples}",
        "-ac",
        "2",
        "-ar",
        "44100",
        *FFMPEG_RENDER_CHECKS,
        *codec_args,
        str(output_wav_path),
    )


def build_spleeter_command(
    spleeter_path: Path,
    vocals_model_path: Path,
    accompaniment_model_path: Path,
    input_wav_path: Path,
    output_dir: Path,
) -> tuple[str, ...]:
    """Build the Sherpa Spleeter command used for voice-only extraction."""
    return (
        str(spleeter_path),
        f"--spleeter-vocals={vocals_model_path}",
        f"--spleeter-accompaniment={accompaniment_model_path}",
        f"--input-wav={input_wav_path}",
        f"--output-vocals-wav={output_dir / 'vocals.wav'}",
        f"--output-accompaniment-wav={output_dir / 'accompaniment.wav'}",
        "--num-threads=1",
    )


def build_mp3_encode_command(
    ffmpeg_path: Path,
    source_path: Path,
    output_path: Path,
) -> tuple[str, ...]:
    """Build the ffmpeg command used to encode processed WAV output as MP3."""
    return build_audio_encode_command(ffmpeg_path, source_path, output_path, DEFAULT_MP3_CODEC_ARGS)


def build_audio_encode_command(
    ffmpeg_path: Path,
    source_path: Path,
    output_path: Path,
    codec_args: Sequence[str] = DEFAULT_MP3_CODEC_ARGS,
    *,
    input_args: Sequence[str] = (),
) -> tuple[str, ...]:
    """Build the ffmpeg command used to encode processed audio output."""
    resolved_codec_args = tuple(codec_args)
    validate_final_ffmpeg_output(output_path, resolved_codec_args)
    return (
        str(ffmpeg_path),
        "-y",
        *input_args,
        "-i",
        str(source_path),
        "-vn",
        *FFMPEG_RENDER_CHECKS,
        *resolved_codec_args,
        str(output_path),
    )

