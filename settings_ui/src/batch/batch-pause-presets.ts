import { pausePreset } from "../lib/audio-operation-parameters.js";
import type { BatchPauseAggressiveness } from "../lib/types.js";
import { activeBatchPauseAlgorithm, type BatchFormState } from "./batch-state.js";

export function applyBatchPausePreset(form: BatchFormState, value: BatchPauseAggressiveness): void {
  const algorithm = activeBatchPauseAlgorithm(form);
  const preset = pausePreset(algorithm, value);
  form.pauseAggressiveness = value;
  if (algorithm === "silero_vad") {
    form.pauseSileroThreshold = preset.threshold;
    form.pauseSileroMinSilenceSeconds = preset.minSilenceSeconds;
    form.pauseSileroMinSpeechSeconds = preset.minSpeechSeconds;
    form.pauseSileroPreprocessDenoise = preset.preprocessDenoise;
    return;
  }
  form.pauseSilencedetectThresholdDb = preset.threshold;
  form.pauseSilencedetectMinSilenceSeconds = preset.minSilenceSeconds;
  form.pauseSilencedetectMinSpeechSeconds = preset.minSpeechSeconds;
  form.pauseSilencedetectPreprocessDenoise = preset.preprocessDenoise;
}
