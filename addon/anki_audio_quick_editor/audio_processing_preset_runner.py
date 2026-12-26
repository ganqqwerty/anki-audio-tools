"""Shared staged execution for processing presets."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Protocol

from .audio_formats import (
    CONCRETE_OUTPUT_FORMATS,
    format_label,
    is_same_visible_format,
    visible_extension,
)
from .audio_operation_params import effective_config_for_operation
from .audio_operations import (
    OP_CONVERT,
    OP_DECLICK,
    OP_DENOISE,
    OP_DEREVERB,
    OP_NORMALIZE_VOLUME,
    OP_REDUCE_SIZE,
    apply_audio_operation,
)
from .audio_processing_presets import (
    AudioProcessingPreset,
    AudioProcessingPresetGraph,
    AudioProcessingPresetStep,
)
from .audio_state import AudioEditState, AudioProcessingConfig
from .errors import AudioAlreadyCompactError


class AudioOutputNameFactory(Protocol):
    """Build the generated audio filename used for one preset step."""

    def __call__(
        self,
        source_filename: str,
        *,
        output_format: str | None = None,
    ) -> str:
        ...


@dataclass(frozen=True)
class ProcessingPresetStepResult:
    """Status for one executed preset step."""

    step_id: str
    operation: str
    status: str
    message: str


@dataclass(frozen=True)
class ProcessingPresetRunResult:
    """Staged outputs produced by a processing preset run."""

    final_audio_path: Path | None
    final_audio_name: str | None
    graph_svg: bytes | None
    graph_name: str | None
    steps: tuple[ProcessingPresetStepResult, ...]
    changed: bool


@dataclass(frozen=True)
class ProcessingPresetRunnerAdapters:
    """Side-effect hooks used by the import-safe preset runner."""

    measure_normalization_gain: Callable[[Path, AudioProcessingConfig], tuple[float, str]]
    render_measured_gain: Callable[[Path, AudioProcessingConfig, float, Path], None]
    make_audio_output_filename: AudioOutputNameFactory
    make_graph_output_filename: Callable[[str], str]
    temp_output_path: Callable[[str], Path]
    render_audio: Callable[[Path, AudioEditState, AudioProcessingConfig, Path, Path | None], None]
    render_converted_audio: Callable[[Path, AudioProcessingConfig, str, Path], None]
    render_size_reduced_audio: Callable[[Path, AudioProcessingConfig, Path], None]
    render_denoise_audio: Callable[[Path, AudioProcessingConfig, Path], None]
    render_declick_audio: Callable[[Path, AudioProcessingConfig, Path], None]
    render_dereverb_audio: Callable[[Path, AudioProcessingConfig, Path], None]
    analyze_prosody: Callable[[Path, AudioProcessingConfig], Any]
    render_graph_svg: Callable[[Any], bytes]


def run_processing_preset(
    preset: AudioProcessingPreset,
    *,
    source_path: Path,
    source_filename: str,
    config: AudioProcessingConfig,
    adapters: ProcessingPresetRunnerAdapters,
    artifact_root: Path | None = None,
    render_graph: bool = True,
) -> ProcessingPresetRunResult:
    """Run ``preset`` against one source file and return staged outputs."""
    run = _PresetRun(source_path, source_filename, config, adapters, artifact_root)
    final_path = None
    try:
        for index, step in enumerate(preset.steps):
            run.apply(step, last=index == len(preset.steps) - 1)
        run.finish_encoding()
        graph_svg: bytes | None = None
        graph_name: str | None = None
        if preset.graph.enabled and render_graph:
            graph_config = _graph_config(config, preset.graph)
            track = adapters.analyze_prosody(run.current_path, graph_config)
            graph_svg = adapters.render_graph_svg(track)
            graph_name = adapters.make_graph_output_filename(run.current_filename)

        if run.current_path != source_path:
            final_path = run.current_path
        return ProcessingPresetRunResult(
            final_audio_path=final_path,
            final_audio_name=run.current_filename if final_path else None,
            graph_svg=graph_svg,
            graph_name=graph_name,
            steps=tuple(run.steps),
            changed=final_path is not None or graph_svg is not None,
        )
    finally:
        run.cleanup(keep=final_path)


class _PresetRun:
    """Keep the intended media name independent of the PCM used between edits."""

    def __init__(
        self,
        source_path: Path,
        source_filename: str,
        config: AudioProcessingConfig,
        adapters: ProcessingPresetRunnerAdapters,
        artifact_root: Path | None,
    ) -> None:
        self.source_filename = source_filename
        self.current_path = source_path
        self.current_filename = source_filename
        self.config = replace(config, output_format="source", preset_source_path=source_path)
        self.default_format = config.output_format
        self.adapters = adapters
        self.artifact_root = artifact_root
        self.steps: list[ProcessingPresetStepResult] = []
        self.owned_paths: list[Path] = []

    def apply(self, step: AudioProcessingPresetStep, *, last: bool) -> None:
        """Apply one transform, deferring compression until the target is known."""
        if step.operation == OP_CONVERT:
            self._select_format(step)
            return
        config = effective_config_for_operation(step.operation, self.config, step.parameters)
        gain = 0.0
        if step.operation == OP_NORMALIZE_VOLUME:
            gain, reason = self.adapters.measure_normalization_gain(self.current_path, config)
            if not gain:
                self.steps.append(ProcessingPresetStepResult(step.id, step.operation, "skipped", reason))
                return

        name = _step_output_name(step.operation, self.source_filename, self.current_filename, self.adapters)
        working_name = name if last or step.operation == OP_REDUCE_SIZE else Path(name).with_suffix(".wav").name
        path = self._temp_path(working_name)
        try:
            self._render(step.operation, config, path, gain)
        except AudioAlreadyCompactError as exc:
            if step.operation != OP_REDUCE_SIZE:
                raise
            self.steps.append(ProcessingPresetStepResult(step.id, step.operation, "skipped", str(exc)))
            return
        if step.operation == OP_REDUCE_SIZE:
            # Smaller must produce and compare an actual MP3 before subsequent edits.
            self.config = replace(self.config, preset_source_path=path)
        self.current_path = path
        self.current_filename = name
        message = f"rendered {working_name}"
        if gain:
            message += f" ({gain:+.2f} dB)"
        self.steps.append(ProcessingPresetStepResult(step.id, step.operation, "rendered", message))

    def _render(self, operation: str, config: AudioProcessingConfig, path: Path, gain: float) -> None:
        if operation == OP_DECLICK:
            self.adapters.render_declick_audio(self.current_path, config, path)
        elif operation == OP_DEREVERB:
            self.adapters.render_dereverb_audio(self.current_path, config, path)
        elif operation == OP_DENOISE:
            self.adapters.render_denoise_audio(self.current_path, config, path)
        elif operation == OP_REDUCE_SIZE:
            self.adapters.render_size_reduced_audio(self.current_path, config, path)
        elif operation == OP_NORMALIZE_VOLUME:
            self.adapters.render_measured_gain(self.current_path, config, gain, path)
        else:
            state = apply_audio_operation(operation, AudioEditState(source_file=self.current_filename), config)
            self.adapters.render_audio(self.current_path, state, config, path, self.artifact_root)

    def _select_format(self, step: AudioProcessingPresetStep) -> None:
        target = step.parameters.target_format or self.default_format
        if is_same_visible_format(self.current_filename, target):
            message = f"already in {format_label(target)} format"
            self.steps.append(ProcessingPresetStepResult(step.id, step.operation, "skipped", message))
            return
        self.current_filename = self.adapters.make_audio_output_filename(self.source_filename, output_format=target)
        message = f"selected {format_label(target)} output"
        self.steps.append(ProcessingPresetStepResult(step.id, step.operation, "rendered", message))

    def finish_encoding(self) -> None:
        """Materialize a pending conversion or a PCM stage followed by a skipped step."""
        if self.current_filename in (self.source_filename, self.current_path.name):
            return
        output = self._temp_path(self.current_filename)
        target = visible_extension(self.current_filename)
        if target is not None and target in CONCRETE_OUTPUT_FORMATS:
            self.adapters.render_converted_audio(self.current_path, self.config, target, output)
        else:
            state = AudioEditState(source_file=self.current_filename)
            self.adapters.render_audio(self.current_path, state, self.config, output, self.artifact_root)
        self.current_path = output

    def _temp_path(self, name: str) -> Path:
        path = self.adapters.temp_output_path(name)
        self.owned_paths.append(path)
        return path

    def cleanup(self, *, keep: Path | None) -> None:
        """Leave only the successful output for the caller to publish."""
        for path in self.owned_paths:
            if path != keep:
                _remove_temp_parent(path)


def _step_output_name(
    operation: str,
    source_filename: str,
    current_filename: str,
    adapters: ProcessingPresetRunnerAdapters,
) -> str:
    if operation == OP_REDUCE_SIZE:
        return adapters.make_audio_output_filename(source_filename, output_format="mp3")
    current_format = visible_extension(current_filename)
    if current_format in CONCRETE_OUTPUT_FORMATS:
        return adapters.make_audio_output_filename(source_filename, output_format=current_format)
    return adapters.make_audio_output_filename(source_filename)


def _graph_config(
    config: AudioProcessingConfig,
    graph: AudioProcessingPresetGraph,
) -> AudioProcessingConfig:
    parameters = graph.parameters
    return replace(
        config,
        graph_voice_range=parameters.graph_voice_range,
        graph_recording_condition=parameters.graph_recording_condition,
        graph_smoothness=parameters.graph_smoothness,
        graph_connect_short_dropouts_ms=parameters.graph_connect_short_dropouts_ms,
        graph_voice_lock=parameters.graph_voice_lock,
    )


def _remove_temp_parent(path: Path) -> None:
    shutil.rmtree(path.parent, ignore_errors=True)
