"""Dispatch trigger jobs through Anki's background task manager."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from .audio_processing_presets import AudioProcessingPreset
from .audio_state import AudioProcessingConfig
from .batch_operation_types import BatchNoteResult
from .diagnostics_runtime import capture_exception, record_breadcrumb
from .trigger_jobs import TriggerExecutionResult, TriggerJob
from .trigger_result_application import complete_trigger_job, publish_trigger_changes
from .trigger_sequence import run_trigger_sequence
from .trigger_state import TriggerStateStore, release_trigger, trigger_state_lock

logger = logging.getLogger(__name__)


def dispatch_trigger_jobs(
    mw: Any,
    jobs: list[TriggerJob],
    *,
    presets: tuple[AudioProcessingPreset, ...],
    media_dir: Path,
    config: AudioProcessingConfig,
    artifact_root: Path,
) -> None:
    """Schedule one ordered rule sequence on the collection worker."""
    job = jobs[0]
    record_breadcrumb(
        "trigger.scheduled",
        source="trigger",
        operation="trigger.schedule",
        context={"note_id": job.note_id, "rule_id": job.rule.id},
    )

    def task() -> list[TriggerExecutionResult]:
        return run_trigger_sequence(
            mw.col,
            jobs,
            presets=presets,
            media_dir=media_dir,
            config=config,
            artifact_root=artifact_root,
        )

    def done(future: Any) -> None:
        try:
            executions = future.result()
        except Exception as exc:
            result = BatchNoteResult(job.note_id, "failed", str(exc) or "trigger failed")
            for pending in jobs:
                with trigger_state_lock:
                    entry = TriggerStateStore.load(pending.state_path).get(pending.state_key)
                    if entry is not None and entry.status == "running":
                        complete_trigger_job(pending, result)
                release_trigger(pending.state_path, pending.state_key, pending.generation_token)
            executions = []
            capture_exception(
                "trigger.worker",
                exc,
                operation="trigger.worker",
                user_message=result.message,
                context={"note_id": job.note_id, "rule_id": job.rule.id},
                log=logger,
            )
        for execution in executions:
            publish_trigger_changes(mw, execution.changes)

    mw.taskman.run_in_background(task, done, uses_collection=True)


def dispatch_trigger_job(
    mw: Any,
    job: TriggerJob,
    *,
    presets: tuple[AudioProcessingPreset, ...],
    media_dir: Path,
    config: AudioProcessingConfig,
    artifact_root: Path,
) -> None:
    """Dispatch a single job through the same ordered execution path."""
    dispatch_trigger_jobs(mw, [job], presets=presets, media_dir=media_dir,
                          config=config, artifact_root=artifact_root)
