"""Typed paths, runtime tools, and diagnostics shared by pause-removal stages."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PauseDetectionRuntime:
    """Native tools selected for one pause-removal run."""

    dpdfnet_path: Path | None = None
    silero_vad_path: Path | None = None
    silero_model_path: Path | None = None


@dataclass(frozen=True)
class PausePipelinePaths:
    """Artifact destinations owned by one pause-removal run."""

    run_dir: Path
    manifest_path: Path
    working_original: Path
    final_copy_path: Path
    analysis_input: Path
    denoised_analysis: Path
    raw_silence_path: Path
    intervals_path: Path
    timeline_path: Path
    filter_script_path: Path


@dataclass(frozen=True)
class PausePipelineJournal:
    """Shared diagnostic records and the callback that persists them."""

    manifest: dict[str, object]
    stages: list[dict[str, object]]
    attempted_commands: list[dict[str, object]]
    artifacts: list[dict[str, object]]
    write_manifest: Callable[[], None]
