"""Invoke bundled de-reverb engines while preserving channels and timing."""

from __future__ import annotations

import logging
import math
import stat
from collections.abc import Callable
from pathlib import Path

from .audio_dereverb_dsp import blend_audio, wpe_dereverb
from .audio_dereverb_pcm import read_pcm16, write_pcm16
from .audio_dereverb_settings import DereverbSettings
from .audio_external import run_external_command
from .errors import AudioProcessingError
from .runtime_platform import current_platform_key

logger = logging.getLogger(__name__)
CommandObserver = Callable[[tuple[str, ...]], None]
ASSET_ROOT = Path(__file__).parent / "vendor" / "dereverb"


def bundled_dereverb_tool(name: str) -> Path:
    """Resolve only a packaged executable for the current supported platform."""
    platform = current_platform_key()
    if platform is None:
        raise AudioProcessingError("De-reverb is available on macOS and Windows x64.")
    suffix = ".exe" if platform == "windows-x86_64" else ""
    path = ASSET_ROOT / platform / (name + suffix)
    if not path.is_file():
        raise AudioProcessingError(f"The bundled {name} de-reverb engine is missing. Reinstall the add-on.")
    # Anki's ZIP extraction does not restore Unix executable permissions.
    if platform.startswith("macos") and not path.stat().st_mode & stat.S_IXUSR:
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def run_dereverb_stage(command: tuple[str, ...], observer: CommandObserver | None) -> None:
    """Run a logged audio stage and turn native failures into processing errors."""
    if observer is not None:
        observer(command)
    result = run_external_command(command, "Could not start de-reverb processing.", timeout_seconds=600)
    if result.returncode:
        raise AudioProcessingError(result.stderr.strip() or result.stdout.strip() or "De-reverb failed.")


def _resample(
    source: Path, target: Path, rate: int, ffmpeg: Path, observer: CommandObserver | None,
) -> None:
    run_dereverb_stage((
        str(ffmpeg), "-nostdin", "-y", "-v", "error", "-i", str(source),
        "-ar", str(rate), "-c:a", "pcm_s16le", str(target),
    ), observer)


def _localvqe(
    source: Path, work: Path, rate: int, ffmpeg: Path, observer: CommandObserver | None,
) -> list[float]:
    input_path, reference, output = work / "model-input.wav", work / "reference.wav", work / "model-output.wav"
    _resample(source, input_path, 16000, ffmpeg, observer)
    channels, _ = read_pcm16(input_path)
    samples = channels[0]
    # The streaming STFT delays output by one 256-sample hop. Flush the tail
    # before trimming that delay, including non-hop-aligned and very short clips.
    padded_length = max(512, ((len(samples) + 256 + 255) // 256) * 256)
    write_pcm16(input_path, [samples + [0.0] * (padded_length - len(samples))], 16000)
    write_pcm16(reference, [[0.0] * padded_length], 16000)
    model = ASSET_ROOT / "localvqe-v1.2.gguf"
    if not model.is_file():
        raise AudioProcessingError("The bundled LocalVQE model is missing. Reinstall the add-on.")
    run_dereverb_stage((
        str(bundled_dereverb_tool("localvqe")), str(model), "--in-wav",
        str(input_path), str(reference), "--out-wav", str(output),
    ), observer)
    enhanced, _ = read_pcm16(output)
    aligned = enhanced[0][256:256 + len(samples)]
    write_pcm16(output, [aligned], 16000)
    restored = work / "restored.wav"
    _resample(output, restored, rate, ffmpeg, observer)
    return read_pcm16(restored)[0][0]


def _cathar(
    source: Path, work: Path, strength: float, ffmpeg: Path, observer: CommandObserver | None,
) -> list[float]:
    raw, output = work / "cathar.wav", work / "cathar-pcm.wav"
    run_dereverb_stage((
        str(bundled_dereverb_tool("cathar")), "dereverb", str(source),
        "--strength", str(strength), "--out", str(raw), "--no-banner",
    ), observer)
    run_dereverb_stage((
        str(ffmpeg), "-nostdin", "-y", "-v", "error", "-i", str(raw),
        "-c:a", "pcm_s16le", str(output),
    ), observer)
    return read_pcm16(output)[0][0]


def process_dereverb_wav(
    source: Path, output: Path, settings: DereverbSettings, ffmpeg: Path,
    observer: CommandObserver | None = None,
) -> None:
    """Process PCM16 speech independently per channel and blend aligned output."""
    channels, rate = read_pcm16(source)
    processed = []
    for index, original in enumerate(channels):
        work = output.parent / f"channel-{index}"
        work.mkdir(exist_ok=True)
        channel_path = work / "input.wav"
        write_pcm16(channel_path, [original], rate)
        enhanced = _process_channel(original, channel_path, work, settings, ffmpeg, observer)
        tolerance = math.ceil(rate / 16000) + 1 if settings.algorithm == "localvqe" else 0
        if abs(len(enhanced) - len(original)) > tolerance:
            raise AudioProcessingError("De-reverb returned incomplete audio. The source was kept.")
        # The 16 kHz round trip can round by a few source samples.
        enhanced = (enhanced + [0.0] * max(0, len(original) - len(enhanced)))[:len(original)]
        processed.append(blend_audio(original, enhanced, settings.mix))
    write_pcm16(output, processed, rate)
    logger.info("De-reverb complete: engine=%s rate=%s channels=%s mix=%s", settings.algorithm, rate, len(channels), settings.mix)


def _process_channel(
    original: list[float], source: Path, work: Path, settings: DereverbSettings,
    ffmpeg: Path, observer: CommandObserver | None,
) -> list[float]:
    if settings.mix == 0 or not original or max(map(abs, original)) < 1e-7:
        return list(original)
    _, rate = read_pcm16(source)
    if len(original) < int(rate * 0.032):
        return list(original)
    if settings.algorithm == "nara_wpe":
        return wpe_dereverb(original, rate, taps=settings.taps, delay=settings.delay, iterations=settings.iterations)
    if settings.algorithm == "localvqe":
        return _localvqe(source, work, rate, ffmpeg, observer)
    if settings.algorithm == "cathar":
        return _cathar(source, work, settings.cathar_strength, ffmpeg, observer)
    raise AudioProcessingError(f"Unknown de-reverb engine: {settings.algorithm}")
