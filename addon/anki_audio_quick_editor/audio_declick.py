"""Non-destructive mouth click repair with built-in filters or an installed RX plug-in."""

from __future__ import annotations

import logging
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from .audio_commands import FFMPEG_RENDER_CHECKS, build_audio_encode_command
from .audio_declick_dsp import process_declick
from .audio_declick_settings import DeclickSettings
from .audio_external import (
    probe_duration_ms,
    render_external_error_message,
    run_external_command,
)
from .audio_output_policy import (
    AudioOutputPolicy,
    codec_args_for_output_policy,
    probe_audio_metadata,
    resolve_output_policy_from_metadata,
)
from .audio_state import AudioProcessingConfig
from .audio_tools import find_ffmpeg
from .audio_types import AudioProcessingResult
from .errors import AudioProcessingError
from .i18n import t
from .vendor_runtime import VendorActivationError, activate_vendor

logger = logging.getLogger(__name__)
CommandObserver = Callable[[tuple[str, ...]], None]


def _run_ffmpeg(command: tuple[str, ...], observer: CommandObserver | None) -> None:
    if observer:
        observer(command)
    result = run_external_command(command, "Could not start FFmpeg for Mouth De-click.", timeout_seconds=600)
    if result.returncode:
        raise AudioProcessingError(render_external_error_message(result, "Mouth De-click conversion failed."))


def _run_rx(source: Path, output: Path, rate: int, channels: int, settings: DeclickSettings) -> None:
    try:
        vendor = activate_vendor()
    except VendorActivationError as exc:
        raise AudioProcessingError(t("error.declick_rx")) from exc
    if vendor is None:
        raise AudioProcessingError(t("error.declick_rx"))
    command = (
        sys.executable, "-P", "-S", str(Path(__file__).with_name("audio_declick_rx.py")),
        str(source), str(output), str(rate), str(channels), str(settings.sensitivity), str(settings.strength),
    )
    result = run_external_command(
        command, t("error.declick_rx"), timeout_seconds=90, env={"PYTHONPATH": str(vendor)},
    )
    if result.returncode:
        logger.warning("RX host failed (%s): %s", result.returncode, result.stderr[-500:])
        raise AudioProcessingError(t("error.declick_rx_missing" if result.returncode == 2 else "error.declick_rx"))


def _filter(source: Path, output: Path, rate: int, channels: int, settings: DeclickSettings) -> None:
    import numpy as np

    size = source.stat().st_size
    if not size or size % (4 * channels):
        raise AudioProcessingError("Mouth De-click requires complete audio frames.")
    if settings.algorithm == "izotope":
        _run_rx(source, output, rate, channels, settings)
    else:
        samples = np.fromfile(source, dtype="<f4").reshape(-1, channels).T
        filtered = process_declick(samples.tolist(), rate, settings)
        result = np.asarray(filtered, dtype="<f4")
        if result.shape != samples.shape or not np.isfinite(result).all():
            raise AudioProcessingError("Mouth De-click returned invalid audio.")
        result.T.tofile(output)
    if not output.is_file() or output.stat().st_size != size:
        raise AudioProcessingError("Mouth De-click returned incomplete audio.")
    logger.info("Mouth De-click complete: engine=%s rate=%d channels=%d frames=%d",
                settings.algorithm, rate, channels, size // (4 * channels))


def _encode(
    processed: Path, input_args: tuple[str, ...], policy: AudioOutputPolicy, ffmpeg: Path,
    config: AudioProcessingConfig, output_path: Path | None, on_command: CommandObserver | None,
) -> AudioProcessingResult:
    # Stage beside the destination. Only replace it after probing the encoding.
    with tempfile.NamedTemporaryFile(
        prefix="aqe_declick_", suffix=output_path.suffix if output_path else policy.extension,
        dir=output_path.parent if output_path else None, delete=False,
    ) as temp:
        staged = Path(temp.name)
    completed = False
    try:
        command = build_audio_encode_command(
            ffmpeg, processed, staged, codec_args_for_output_policy(policy), input_args=input_args,
        )
        _run_ffmpeg(command, on_command)
        duration = probe_duration_ms(staged, config)
        if output_path is not None:
            staged.replace(output_path)
        completed = True
        return AudioProcessingResult(output_path=output_path or staged, command=command, duration_ms=duration)
    finally:
        if not completed:
            staged.unlink(missing_ok=True)


def render_declick_audio(
    source_path: Path,
    config: AudioProcessingConfig,
    output_path: Path | None = None,
    on_command: CommandObserver | None = None,
) -> AudioProcessingResult:
    """Repair a mono or stereo clip without changing the source or its timing."""
    if output_path is not None and source_path.resolve() == output_path.resolve():
        raise AudioProcessingError("Mouth De-click requires a separate output file.")
    ffmpeg = find_ffmpeg(config.ffmpeg_path)
    metadata = probe_audio_metadata(source_path, config)
    rate, channels = metadata.sample_rate, metadata.channels
    if rate is None or not 8000 <= rate <= 192000 or channels not in (1, 2):
        raise AudioProcessingError("Mouth De-click requires mono or stereo audio between 8 and 192 kHz.")
    policy = resolve_output_policy_from_metadata(
        probe_audio_metadata(config.preset_source_path, config) if config.preset_source_path else metadata,
        requested_format=config.output_format, output_path=output_path,
    )
    with tempfile.TemporaryDirectory(prefix="aqe_declick_") as work:
        decoded, processed = Path(work) / "decoded.f32le", Path(work) / "processed.f32le"
        _run_ffmpeg((
            str(ffmpeg), "-nostdin", "-v", "error", *FFMPEG_RENDER_CHECKS, "-i", str(source_path),
            "-map", "0:a:0", "-c:a", "pcm_f32le", "-f", "f32le", str(decoded),
        ), on_command)
        try:
            _filter(decoded, processed, rate, channels, config.declick)
        except (ImportError, OSError, ValueError, ArithmeticError) as exc:
            raise AudioProcessingError(f"Mouth De-click failed: {exc}") from exc
        input_args = ("-f", "f32le", "-ar", str(rate), "-ac", str(channels))
        return _encode(processed, input_args, policy, ffmpeg, config, output_path, on_command)
