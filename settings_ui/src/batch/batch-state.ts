import { audioExportFieldSelections, selectedFieldCount } from "./export-state.js";
import {
  BatchOperationName,
  BatchParameterKind,
  BatchParameterName,
  BatchPauseAggressiveness,
  BatchPauseDetectionAlgorithm,
  BatchSurface,
  DenoiseAlgorithm,
  Direction,
  OutputFormat,
} from "$lib/types.js";
import {
  clampPauseSeconds,
  clampPauseThreshold,
  clampDpdfnetAttnLimitDb,
  clampSpeedStep,
  clampVolumeStepDb,
  outputFormatOrDefault,
  pauseDetectionAlgorithmOrDefault,
  type OutputFormatValue,
  type PauseDetectionAlgorithmValue,
} from "$lib/audio-operation-parameters.js";
import {
  clampSizeReductionBitrateKbps,
  clampSizeReductionChannels,
  clampSizeReductionSampleRateHz,
  sizeReductionPreset,
  sizeReductionModeOrDefault,
  type SizeReductionMode as SizeReductionModeValue,
} from "$lib/size-reduction-parameters.js";
import type {
  AudioExportInitialState,
  BatchInitialState,
  BatchOperationOption,
  BatchProcessingPresetOption,
  BatchStartRequest,
} from "$lib/types.js";

import { dereverbValues, type DereverbValues } from "../lib/dereverb-parameters.js";
import { declickValues, type DeclickValues } from "../lib/declick-parameters.js";

export type BatchBundleInitialState = BatchInitialState | AudioExportInitialState;

export interface BatchFormState {
  dereverb: DereverbValues;
  declick: DeclickValues;
  operation: BatchOperationName;
  selectedFields: Record<string, Set<string>>;
  sourceField: string;
  targetField: string;
  presetId: string;
  audioTargetField: string;
  graphTargetField: string;
  speedStep: number;
  volumeStepDb: number;
  pauseAggressiveness: BatchPauseAggressiveness;
  pauseDetectionAlgorithm: BatchPauseDetectionAlgorithm;
  pauseSilencedetectThresholdDb: number;
  pauseSilencedetectMinSilenceSeconds: number;
  pauseSilencedetectMinSpeechSeconds: number;
  pauseSilencedetectPreprocessDenoise: boolean;
  pauseSileroThreshold: number;
  pauseSileroMinSilenceSeconds: number;
  pauseSileroMinSpeechSeconds: number;
  pauseSileroPreprocessDenoise: boolean;
  denoiseAlgorithm: DenoiseAlgorithm;
  dpdfnetAttnLimitDb: number;
  targetFormat: OutputFormatValue;
  sizeReductionMode: SizeReductionModeValue;
  sizeReductionBitrateKbps: number;
  sizeReductionSampleRateHz: number;
  sizeReductionChannels: number;
}

export const FALLBACK_BATCH_INITIAL_STATE: BatchInitialState = {
  surface: BatchSurface.Operations,
  note_count: 0,
  operations: [
    { operation: BatchOperationName.Dereverb, label: "De-reverb", requires_target_field: false,
      parameter_kind: BatchParameterKind.Dereverb, parameter_name: BatchParameterName.DereverbAlgorithm },
    { operation: BatchOperationName.Declick, label: "Mouth De-click", requires_target_field: false,
      parameter_kind: BatchParameterKind.Declick, parameter_name: BatchParameterName.DeclickAlgorithm },
    {
      operation: BatchOperationName.Graph,
      label: "Graph",
      requires_target_field: true,
      parameter_kind: BatchParameterKind.None,
      parameter_name: BatchParameterName.None,
    },
    {
      operation: BatchOperationName.Convert,
      label: "Convert",
      requires_target_field: false,
      parameter_kind: BatchParameterKind.Format,
      parameter_name: BatchParameterName.TargetFormat,
    },
    {
      operation: BatchOperationName.ReduceSize,
      label: "Compress Audio",
      requires_target_field: false,
      parameter_kind: BatchParameterKind.SizeReduction,
      parameter_name: BatchParameterName.SizeReductionMode,
    },
    {
      operation: BatchOperationName.Denoise,
      label: "Denoise",
      requires_target_field: false,
      parameter_kind: BatchParameterKind.Denoise,
      parameter_name: BatchParameterName.DenoiseAlgorithm,
    },
    {
      operation: BatchOperationName.RemovePauses,
      label: "Shorten Pauses",
      requires_target_field: false,
      parameter_kind: BatchParameterKind.Pause,
      parameter_name: BatchParameterName.PauseAggressiveness,
    },
    {
      operation: BatchOperationName.Slower,
      label: "Slower",
      requires_target_field: false,
      parameter_kind: BatchParameterKind.Speed,
      parameter_name: BatchParameterName.SpeedStep,
    },
    {
      operation: BatchOperationName.Faster,
      label: "Faster",
      requires_target_field: false,
      parameter_kind: BatchParameterKind.Speed,
      parameter_name: BatchParameterName.SpeedStep,
    },
    {
      operation: BatchOperationName.VolumeDown,
      label: "Volume -",
      requires_target_field: false,
      parameter_kind: BatchParameterKind.Volume,
      parameter_name: BatchParameterName.VolumeStepDB,
    },
    {
      operation: BatchOperationName.VolumeUp,
      label: "Volume +",
      requires_target_field: false,
      parameter_kind: BatchParameterKind.Volume,
      parameter_name: BatchParameterName.VolumeStepDB,
    },
    { operation: BatchOperationName.NormalizeVolume, label: "Normalize volume", requires_target_field: false,
      parameter_kind: BatchParameterKind.None, parameter_name: BatchParameterName.None },
  ],
  field_groups: [],
  processing_presets: [],
  defaults: {
    speed_step: 1.5,
    volume_step_db: 15,
    pause_aggressiveness: BatchPauseAggressiveness.Normal,
    pause_detection_algorithm: BatchPauseDetectionAlgorithm.Silencedetect,
    pause_silencedetect_threshold_db: -45,
    pause_silencedetect_min_silence_seconds: 0.3,
    pause_silencedetect_min_speech_seconds: 0.1,
    pause_silencedetect_preprocess_denoise: true,
    pause_silero_threshold: 0.5,
    pause_silero_min_silence_seconds: 0.45,
    pause_silero_min_speech_seconds: 0.1,
    pause_silero_preprocess_denoise: false,
    denoise_algorithm: DenoiseAlgorithm.Standard,
    dpdfnet_attn_limit_db: 12,
    output_format: OutputFormat.Source,
    size_reduction_mode: BatchPauseAggressiveness.Normal,
    size_reduction_bitrate_kbps: 64,
    size_reduction_sample_rate_hz: 32000,
    size_reduction_channels: 1,
  },
  locale: "en",
  direction: Direction.LTR,
  messages: {},
};

export function initialBatchState(): BatchBundleInitialState {
  return globalThis.__AQE_BATCH_INITIAL_STATE__ ?? FALLBACK_BATCH_INITIAL_STATE;
}

export function initialFormState(state: BatchInitialState): BatchFormState {
  const firstOperation = state.operations[0]?.operation ?? BatchOperationName.Graph;
  const firstField = state.field_groups[0]?.fields[0] ?? "";
  const firstPreset = state.processing_presets[0]?.id ?? "";
  return {
    dereverb: dereverbValues(state.defaults),
    declick: declickValues(state.defaults),
    operation: firstOperation,
    selectedFields: Object.fromEntries((state.normalization_fields ?? []).map(group => [group.notetype_name, new Set(group.fields)])),
    sourceField: firstField,
    targetField: firstField,
    presetId: firstPreset,
    audioTargetField: firstField,
    graphTargetField: firstField,
    speedStep: state.defaults.speed_step,
    volumeStepDb: state.defaults.volume_step_db,
    pauseAggressiveness: state.defaults.pause_aggressiveness,
    pauseDetectionAlgorithm: state.defaults.pause_detection_algorithm,
    pauseSilencedetectThresholdDb: state.defaults.pause_silencedetect_threshold_db,
    pauseSilencedetectMinSilenceSeconds: state.defaults.pause_silencedetect_min_silence_seconds,
    pauseSilencedetectMinSpeechSeconds: state.defaults.pause_silencedetect_min_speech_seconds,
    pauseSilencedetectPreprocessDenoise: state.defaults.pause_silencedetect_preprocess_denoise,
    pauseSileroThreshold: state.defaults.pause_silero_threshold,
    pauseSileroMinSilenceSeconds: state.defaults.pause_silero_min_silence_seconds,
    pauseSileroMinSpeechSeconds: state.defaults.pause_silero_min_speech_seconds,
    pauseSileroPreprocessDenoise: state.defaults.pause_silero_preprocess_denoise,
    denoiseAlgorithm: state.defaults.denoise_algorithm,
    dpdfnetAttnLimitDb: clampDpdfnetAttnLimitDb(state.defaults.dpdfnet_attn_limit_db),
    targetFormat: outputFormatOrDefault(state.defaults.output_format),
    sizeReductionMode: sizeReductionModeOrDefault(state.defaults.size_reduction_mode),
    sizeReductionBitrateKbps: clampSizeReductionBitrateKbps(
      state.defaults.size_reduction_bitrate_kbps,
    ),
    sizeReductionSampleRateHz: clampSizeReductionSampleRateHz(
      state.defaults.size_reduction_sample_rate_hz,
    ),
    sizeReductionChannels: clampSizeReductionChannels(state.defaults.size_reduction_channels),
  };
}

export function selectedOperation(
  state: BatchInitialState,
  operation: BatchOperationName,
): BatchOperationOption | undefined {
  return state.operations.find((item) => item.operation === operation);
}

export function selectedPreset(
  state: BatchInitialState,
  presetId: string,
): BatchProcessingPresetOption | undefined {
  return state.processing_presets.find((item) => item.id === presetId);
}

export function shouldShowTargetField(operation: BatchOperationOption | undefined): boolean {
  return operation?.requires_target_field === true;
}

export function canStartBatch(
  form: BatchFormState,
  operation: BatchOperationOption | undefined,
  preset: BatchProcessingPresetOption | undefined = undefined,
): boolean {
  if (operation?.operation === BatchOperationName.NormalizeVolume) return selectedFieldCount(form) > 0;
  if (operation === undefined || form.sourceField.length === 0) return false;
  if (operation.parameter_kind === BatchParameterKind.Preset) {
    if (preset === undefined || form.presetId.length === 0) return false;
    if (preset.has_transforms && form.audioTargetField.length === 0) return false;
    if (preset.graph_enabled && form.graphTargetField.length === 0) return false;
    return true;
  }
  if (operation.requires_target_field && form.targetField.length === 0) return false;
  return true;
}

export function batchStartRequest(
  form: BatchFormState,
  operation: BatchOperationOption | undefined,
  preset: BatchProcessingPresetOption | undefined = undefined,
): BatchStartRequest {
  if (form.operation === BatchOperationName.NormalizeVolume) {
    return { operation: form.operation, source_field: "", parameters: {}, field_selections: audioExportFieldSelections(form) };
  }
  const request: BatchStartRequest = {
    operation: form.operation,
    source_field: form.sourceField,
    target_field: operation?.requires_target_field === true ? form.targetField : null,
    parameters: {},
  };
  if (operation?.parameter_name === BatchParameterName.PresetID) {
    request.preset_id = form.presetId;
    request.audio_target_field = preset?.has_transforms === true ? form.audioTargetField : null;
    request.graph_target_field = preset?.graph_enabled === true ? form.graphTargetField : null;
    return request;
  }
  if (operation?.parameter_name === BatchParameterName.SpeedStep) {
    request.parameters.speed_step = clampSpeedStep(form.speedStep);
  }
  if (operation?.parameter_name === BatchParameterName.VolumeStepDB) {
    request.parameters.volume_step_db = clampVolumeStepDb(form.volumeStepDb);
  }
  if (operation?.parameter_name === BatchParameterName.PauseAggressiveness) {
    const pauseParams = activeBatchPauseParams(form);
    request.parameters.pause_aggressiveness = form.pauseAggressiveness;
    request.parameters.pause_detection_algorithm = form.pauseDetectionAlgorithm;
    request.parameters.pause_threshold = pauseParams.threshold;
    request.parameters.pause_min_silence_seconds = pauseParams.minSilenceSeconds;
    request.parameters.pause_min_speech_seconds = pauseParams.minSpeechSeconds;
    request.parameters.pause_preprocess_denoise = pauseParams.preprocessDenoise;
  }
  if (operation?.parameter_kind === BatchParameterKind.Dereverb) request.parameters = dereverbValues(form.dereverb);
  if (operation?.parameter_kind === BatchParameterKind.Declick) request.parameters = declickValues(form.declick);
  if (operation?.parameter_name === BatchParameterName.DenoiseAlgorithm) {
    request.parameters.denoise_algorithm = form.denoiseAlgorithm;
    if (form.denoiseAlgorithm === DenoiseAlgorithm.Dpdfnet) {
      request.parameters.dpdfnet_attn_limit_db = clampDpdfnetAttnLimitDb(form.dpdfnetAttnLimitDb);
    }
  }
  if (operation?.parameter_name === BatchParameterName.TargetFormat) {
    request.parameters.target_format = outputFormatOrDefault(form.targetFormat) as OutputFormat;
  }
  if (operation?.parameter_name === BatchParameterName.SizeReductionMode) {
    request.parameters.size_reduction_mode = sizeReductionModeOrDefault(
      form.sizeReductionMode,
    ) as BatchPauseAggressiveness;
    request.parameters.size_reduction_bitrate_kbps = clampSizeReductionBitrateKbps(
      form.sizeReductionBitrateKbps,
    );
    request.parameters.size_reduction_sample_rate_hz = clampSizeReductionSampleRateHz(
      form.sizeReductionSampleRateHz,
    );
    request.parameters.size_reduction_channels = clampSizeReductionChannels(
      form.sizeReductionChannels,
    );
  }
  return request;
}

export function applyBatchSizeReductionPreset(form: BatchFormState, value: SizeReductionModeValue): void {
  const preset = sizeReductionPreset(value);
  form.sizeReductionMode = value;
  form.sizeReductionBitrateKbps = preset.bitrateKbps;
  form.sizeReductionSampleRateHz = preset.sampleRateHz;
  form.sizeReductionChannels = preset.channels;
}

export function activeBatchPauseAlgorithm(form: BatchFormState): PauseDetectionAlgorithmValue {
  return pauseDetectionAlgorithmOrDefault(form.pauseDetectionAlgorithm);
}

export function activeBatchPauseParams(form: BatchFormState): {
  threshold: number;
  minSilenceSeconds: number;
  minSpeechSeconds: number;
  preprocessDenoise: boolean;
} {
  const algorithm = activeBatchPauseAlgorithm(form);
  if (algorithm === "silero_vad") {
    return {
      threshold: clampPauseThreshold(algorithm, form.pauseSileroThreshold),
      minSilenceSeconds: clampPauseSeconds(form.pauseSileroMinSilenceSeconds),
      minSpeechSeconds: clampPauseSeconds(form.pauseSileroMinSpeechSeconds),
      preprocessDenoise: form.pauseSileroPreprocessDenoise,
    };
  }
  return {
    threshold: clampPauseThreshold(algorithm, form.pauseSilencedetectThresholdDb),
    minSilenceSeconds: clampPauseSeconds(form.pauseSilencedetectMinSilenceSeconds),
    minSpeechSeconds: clampPauseSeconds(form.pauseSilencedetectMinSpeechSeconds),
    preprocessDenoise: form.pauseSilencedetectPreprocessDenoise,
  };
}

declare global {
  interface Window {
    __AQE_BATCH_INITIAL_STATE__?: BatchBundleInitialState;
  }
}
