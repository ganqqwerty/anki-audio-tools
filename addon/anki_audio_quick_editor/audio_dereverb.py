"""Non-destructive decode, speech de-reverb, and source-format encoding."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable
from pathlib import Path

from .audio_commands import FFMPEG_RENDER_CHECKS, build_audio_encode_command
from .audio_dereverb_engines import process_dereverb_wav, run_dereverb_stage
from .audio_external import probe_duration_ms
from .audio_output_policy import codec_args_for_output_policy, resolve_output_policy
from .audio_state import AudioProcessingConfig
from .audio_tools import find_ffmpeg
from .audio_types import AudioProcessingResult
from .errors import AudioProcessingError


def render_dereverb_audio(
    source_path: Path,
    config: AudioProcessingConfig,
    output_path: Path | None = None,
    on_command: Callable[[tuple[str, ...]], None] | None = None,
) -> AudioProcessingResult:
    """Reduce room reflections without changing the source file or channel layout."""
    if output_path is not None and source_path.resolve() == output_path.resolve():
        raise AudioProcessingError("De-reverb requires a separate output file.")
    ffmpeg = find_ffmpeg(config.ffmpeg_path)
    policy = resolve_output_policy(source_path, config, output_path=output_path)
    owned_output = output_path is None
    if output_path is None:
        descriptor, filename = tempfile.mkstemp(prefix="aqe_dereverb_", suffix=policy.extension)
        os.close(descriptor)
        output_path = Path(filename)
    completed = False
    try:
        with tempfile.TemporaryDirectory(prefix="aqe_dereverb_") as temporary:
            work = Path(temporary)
            decoded, processed = work / "decoded.wav", work / "processed.wav"
            run_dereverb_stage((str(ffmpeg), "-y", *FFMPEG_RENDER_CHECKS, "-i", str(source_path),
                                "-vn", "-c:a", "pcm_s16le", str(decoded)), on_command)
            process_dereverb_wav(decoded, processed, config.dereverb, ffmpeg, on_command)
            # Place the staged encoding beside the destination for an atomic replacement.
            with tempfile.TemporaryDirectory(prefix=".aqe_dereverb_", dir=output_path.parent) as final_dir:
                encoded = Path(final_dir) / output_path.name
                command = build_audio_encode_command(ffmpeg, processed, encoded, codec_args_for_output_policy(policy))
                run_dereverb_stage(command, on_command)
                duration_ms = probe_duration_ms(encoded, config)
                encoded.replace(output_path)
            completed = True
            return AudioProcessingResult(output_path=output_path, command=command, duration_ms=duration_ms)
    except (ValueError, ArithmeticError) as exc:
        raise AudioProcessingError(f"De-reverb failed: {exc}") from exc
    finally:
        if owned_output and not completed:
            output_path.unlink(missing_ok=True)
