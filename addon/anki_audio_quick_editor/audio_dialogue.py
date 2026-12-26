"""Extract spoken dialogue from a soundtrack without modifying the source."""

from __future__ import annotations

import logging
import math
import tempfile
import wave
from collections.abc import Callable
from pathlib import Path

from .audio_bandit import separate_dialogue
from .audio_commands import build_deep_filter_prepare_command, build_ffmpeg_command
from .audio_external import (
    probe_duration_ms,
    render_external_error_message,
    run_external_command,
)
from .audio_output_policy import codec_args_for_output_policy, resolve_output_policy
from .audio_state import AudioProcessingConfig
from .audio_tools import find_ffmpeg
from .audio_types import AudioProcessingResult
from .errors import AudioProcessingError, NoSpeechDetectedError
from .i18n import t

logger = logging.getLogger(__name__)
CommandObserver = Callable[[tuple[str, ...]], None]
_MIN_DIALOGUE_DBFS = -70.0
_MAX_LEVEL_DROP_DB = 35.0


def _run_stage(command: tuple[str, ...], observer: CommandObserver | None) -> None:
    if observer is not None:
        observer(command)
    result = run_external_command(command, "Could not start FFmpeg for Dialogue.", timeout_seconds=600)
    if result.returncode:
        raise AudioProcessingError(render_external_error_message(result, "Dialogue audio conversion failed."))


def _level_dbfs(pcm: bytes) -> float:
    samples = memoryview(pcm).cast("h")
    energy = math.sumprod(samples, samples)
    return 10 * math.log10(energy / len(samples) / 32768**2) if energy else -math.inf


def _source_length_filter(source_path: Path) -> str:
    """Remove any frame rounded up by the round trip through 48 kHz."""
    if source_path.suffix.lower() != ".wav":
        return "anull"
    try:
        with wave.open(str(source_path), "rb") as source:
            return f"aresample={source.getframerate()},atrim=end_sample={source.getnframes()}"
    except (EOFError, wave.Error):
        # FFmpeg can also decode compressed WAV files with no PCM frame count.
        return "anull"


def _extract_dialogue(decoded: Path, processed: Path) -> None:
    try:
        with wave.open(str(decoded), "rb") as source:
            pcm = source.readframes(source.getnframes())
    except (EOFError, wave.Error) as exc:
        raise AudioProcessingError("Dialogue received invalid WAV data.") from exc
    if not pcm:
        raise AudioProcessingError("Dialogue received an empty audio clip.")
    speech = separate_dialogue(pcm)
    if len(speech) != len(pcm):
        raise AudioProcessingError("Dialogue returned an unexpected number of samples.")

    input_level = _level_dbfs(pcm)
    output_level = _level_dbfs(speech)
    logger.info("Dialogue samples=%d input_dbfs=%.1f output_dbfs=%.1f", len(pcm) // 2, input_level, output_level)
    if output_level <= max(_MIN_DIALOGUE_DBFS, input_level - _MAX_LEVEL_DROP_DB):
        raise NoSpeechDetectedError(t("error.dialogue_near_silent"))

    with wave.open(str(processed), "wb") as target:
        target.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        target.writeframes(speech)


def render_dialogue_audio(
    source_path: Path,
    config: AudioProcessingConfig,
    output_path: Path | None = None,
    on_command: CommandObserver | None = None,
) -> AudioProcessingResult:
    """Run Bandit v2 on mono 48 kHz audio and encode with the shared output policy."""
    if output_path is not None and source_path.resolve() == output_path.resolve():
        raise AudioProcessingError("Dialogue requires a separate output file.")
    ffmpeg = find_ffmpeg(config.ffmpeg_path)
    policy = resolve_output_policy(source_path, config, output_path=output_path)
    with tempfile.TemporaryDirectory(prefix="aqe_dialogue_") as temporary:
        decoded, processed = Path(temporary) / "decoded.wav", Path(temporary) / "speech.wav"
        # Both models use the same mono 48 kHz PCM16 input.
        _run_stage(build_deep_filter_prepare_command(ffmpeg, source_path, decoded), on_command)
        _extract_dialogue(decoded, processed)

        # Stage next to the requested destination so replacement is atomic.
        with tempfile.NamedTemporaryFile(
            prefix="aqe_dialogue_", delete=False,
            dir=output_path.parent if output_path else None,
            suffix=output_path.suffix if output_path else policy.extension,
        ) as temp:
            staged = Path(temp.name)
        completed = False
        try:
            command = build_ffmpeg_command(
                ffmpeg, processed, _source_length_filter(source_path), staged, codec_args_for_output_policy(policy),
            )
            _run_stage(command, on_command)
            duration_ms = probe_duration_ms(staged, config)
            if output_path is not None:
                staged.replace(output_path)
            completed = True
            return AudioProcessingResult(output_path=output_path or staged, command=command, duration_ms=duration_ms)
        finally:
            if not completed:
                staged.unlink(missing_ok=True)
