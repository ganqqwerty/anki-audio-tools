"""Run configured trigger rules in order with explicit ownership of outputs."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from .audio_processing_presets import AudioProcessingPreset
from .audio_state import AudioProcessingConfig
from .trigger_executor import run_trigger_job
from .trigger_jobs import TriggerExecutionResult, TriggerJob, trigger_source_filename
from .trigger_result_application import complete_trigger_job
from .trigger_state import release_trigger


def run_trigger_sequence(
    col: Any,
    jobs: list[TriggerJob],
    *,
    presets: tuple[AudioProcessingPreset, ...],
    media_dir: Path,
    config: AudioProcessingConfig,
    artifact_root: Path,
) -> list[TriggerExecutionResult]:
    """Allow each rule to consume only a known predecessor's applied output."""
    owned = {job.rule.source_field: job.input_filename for job in jobs}
    executions: list[TriggerExecutionResult] = []
    try:
        for original in jobs:
            job = replace(original, input_filename=owned[original.rule.source_field])
            execution = run_trigger_job(
                col, job, presets=presets, media_dir=media_dir,
                config=config, artifact_root=artifact_root,
            )
            source_changes = _adopt_outputs(execution, owned)
            complete_trigger_job(job, execution.result, source_changes=source_changes)
            executions.append(execution)
    finally:
        for job in jobs:
            release_trigger(job.state_path, job.state_key, job.generation_token)
    return executions


def _adopt_outputs(
    execution: TriggerExecutionResult, owned: dict[str, str],
) -> dict[str, tuple[str | None, str]]:
    changes: dict[str, tuple[str | None, str]] = {}
    result = execution.result
    if result.written:
        updates = result.field_updates or {}
        if result.target_field is not None and result.target_html is not None:
            updates = {**updates, result.target_field: result.target_html}
        for field, html in updates.items():
            filename = trigger_source_filename(html) if html else None
            if field is not None and filename is not None:
                previous = owned.get(field)
                owned[field] = filename
                changes[field] = (previous, filename)

    return changes
