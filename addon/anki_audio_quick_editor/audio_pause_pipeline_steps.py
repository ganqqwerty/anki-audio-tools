"""Pause-removal render planning and final output stages."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path

from . import audio_pause_pipeline_stage as _stage
from .audio_artifacts import artifact_record
from .audio_commands import (
    build_filter_complex_render_command,
)
from .audio_external import (
    probe_duration_ms,
)
from .audio_pause_pipeline_context import (
    PauseDetectionRuntime,
    PausePipelineJournal,
    PausePipelinePaths,
)
from .audio_pause_pipeline_detection import (
    analysis_source_for_detection,
    detect_silencedetect_pause_intervals,
    detect_silero_pause_intervals,
)
from .audio_pause_settings import (
    active_pause_detection_params,
    seconds_to_pause_ms,
)
from .audio_pipeline import (
    SilenceInterval,
    build_filter_complex_script,
    filter_silence_intervals_by_duration,
    intervals_to_json,
    merge_short_speech_gaps,
    plan_pause_removal_timeline,
    timeline_to_json,
)
from .audio_state import AudioEditState, AudioProcessingConfig
from .audio_types import AudioProcessingResult

_SPEECH_MARGIN_MS = 50


def render_pause_removal_audio(
    state: AudioEditState,
    config: AudioProcessingConfig,
    ffmpeg_path: Path,
    output_path: Path,
    on_command: Callable[[tuple[str, ...]], None] | None,
    *,
    paths: PausePipelinePaths,
    journal: PausePipelineJournal,
    working_duration_ms: int,
    runtime: PauseDetectionRuntime,
    codec_args: tuple[str, ...] = ("-codec:a", "libmp3lame", "-q:a", "4"),
    output_mime_type: str = "audio/mpeg",
) -> AudioProcessingResult:
    """Detect pauses, render the shortened audio, and persist its diagnostics."""
    active_params = active_pause_detection_params(config)
    journal.manifest["pause_detection_parameters"] = {
        "algorithm": config.pause_detection_algorithm,
        "aggressiveness": config.pause_aggressiveness,
        **active_params,
    }
    analysis_source = analysis_source_for_detection(
        config,
        ffmpeg_path,
        paths.working_original,
        paths.denoised_analysis,
        runtime.dpdfnet_path,
        journal.manifest,
        journal.stages,
        journal.attempted_commands,
        journal.artifacts,
        journal.write_manifest,
        on_command,
    )

    if config.pause_detection_algorithm == "silero_vad":
        detected_intervals, detection_cmd = detect_silero_pause_intervals(
            config,
            ffmpeg_path,
            paths.run_dir,
            analysis_source,
            paths.analysis_input,
            working_duration_ms,
            runtime.silero_vad_path,
            runtime.silero_model_path,
            journal.stages,
            journal.attempted_commands,
            journal.artifacts,
            journal.write_manifest,
            on_command,
        )
    else:
        detected_intervals, detection_cmd = detect_silencedetect_pause_intervals(
            config,
            ffmpeg_path,
            analysis_source,
            working_duration_ms,
            paths.raw_silence_path,
            paths.run_dir / "04_detected_pause_intervals.json",
            journal.stages,
            journal.attempted_commands,
            journal.artifacts,
            journal.write_manifest,
            on_command,
        )

    removed_intervals = _removable_pause_intervals(
        detected_intervals,
        working_duration_ms,
        min_silence_seconds=float(active_params["min_silence_seconds"]),
        min_speech_seconds=float(active_params["min_speech_seconds"]),
    )
    _write_pause_interval_artifacts(
        detected_intervals,
        removed_intervals,
        paths.intervals_path,
        journal.manifest,
        journal.artifacts,
    )
    journal.write_manifest()

    _write_pause_timeline_artifacts(
        state,
        working_duration_ms,
        removed_intervals,
        paths.timeline_path,
        paths.filter_script_path,
        journal.manifest,
        journal.artifacts,
    )
    journal.write_manifest()

    render_cmd = build_filter_complex_render_command(
        ffmpeg_path,
        paths.working_original,
        paths.filter_script_path,
        output_path,
        codec_args,
    )
    _stage.run_pipeline_stage(
        "render_final_output",
        render_cmd,
        "Could not start pause-shortened audio rendering.",
        "Could not render pause-shortened audio.",
        journal.stages,
        journal.attempted_commands,
        on_command,
    )
    if output_path.resolve() != paths.final_copy_path.resolve():
        shutil.copyfile(output_path, paths.final_copy_path)
    journal.artifacts.append(artifact_record("final_output", paths.final_copy_path, output_mime_type))
    final_duration_ms = probe_duration_ms(output_path, config)
    journal.manifest["final_output"] = {
        "path": str(output_path),
        "artifact_path": str(paths.final_copy_path),
        "duration_ms": final_duration_ms,
    }
    journal.write_manifest()
    return AudioProcessingResult(
        output_path=output_path,
        command=detection_cmd,
        duration_ms=final_duration_ms,
        artifact_manifest_path=paths.manifest_path,
    )


def _removable_pause_intervals(
    detected_intervals: tuple[SilenceInterval, ...],
    working_duration_ms: int,
    *,
    min_silence_seconds: float,
    min_speech_seconds: float,
) -> tuple[SilenceInterval, ...]:
    merged_intervals = merge_short_speech_gaps(
        detected_intervals,
        working_duration_ms,
        min_speech_ms=seconds_to_pause_ms(min_speech_seconds),
    )
    eligible = filter_silence_intervals_by_duration(
        merged_intervals,
        min_silence_ms=seconds_to_pause_ms(min_silence_seconds),
    )
    cuts: list[SilenceInterval] = []
    for interval in eligible:
        start = interval.start_ms + (_SPEECH_MARGIN_MS if interval.start_ms > 0 else 0)
        end = interval.end_ms - (_SPEECH_MARGIN_MS if interval.end_ms < working_duration_ms else 0)
        if end > start:
            cuts.append(SilenceInterval(start, end, end - start))
    return tuple(cuts)


def _write_pause_interval_artifacts(
    detected_intervals: tuple[SilenceInterval, ...],
    removed_intervals: tuple[SilenceInterval, ...],
    intervals_path: Path,
    manifest: dict[str, object],
    artifacts: list[dict[str, object]],
) -> None:
    detected_json = intervals_to_json(detected_intervals)
    removed_json = intervals_to_json(removed_intervals)
    intervals_path.write_text(
        json.dumps(removed_json, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    manifest["detected_intervals"] = detected_json
    manifest["removed_intervals"] = removed_json
    manifest["silence_intervals"] = removed_json
    artifacts.append(artifact_record("removed_intervals", intervals_path, "application/json"))


def _write_pause_timeline_artifacts(
    state: AudioEditState,
    duration_ms: int,
    silence_intervals: tuple[SilenceInterval, ...],
    timeline_path: Path,
    filter_script_path: Path,
    manifest: dict[str, object],
    artifacts: list[dict[str, object]],
) -> None:
    timeline = plan_pause_removal_timeline(duration_ms, silence_intervals)
    timeline_json = timeline_to_json(timeline)
    timeline_path.write_text(
        json.dumps(timeline_json, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    filter_script_path.write_text(
        build_filter_complex_script(
            timeline,
            duration_ms=duration_ms,
            volume_db=state.volume_db,
            speed=state.speed,
        ),
        encoding="utf-8",
    )
    manifest["timeline"] = timeline_json
    artifacts.extend(
        [
            artifact_record("timeline", timeline_path, "application/json"),
            artifact_record("filter_complex_script", filter_script_path, "text/plain"),
        ]
    )
