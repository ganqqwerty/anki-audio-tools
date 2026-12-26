import { dereverbValues } from "../lib/dereverb-parameters.js";
import { declickValues } from "../lib/declick-parameters.js";
import { promoteDereverbDefaults, syncDereverbDefaults } from "./dereverb-split-state.js";
import { promoteDefault, repairNumericDefault, syncUneditedDefault } from "./split-button-default-sync.js";
import type { FieldSplitButtonState, SplitButtonDefaults } from "./types.js";
import type { SplitDefaultSaveRequest } from "./split-default-save-types.js";
import {
  clampRepeatPauseSeconds,
  clampDpdfnetAttnLimitDb,
  clampSpeedStep,
  clampVolumeStepDb,
  outputFormatOrDefault,
} from "../lib/audio-operation-parameters.js";
import {
  clampGraphConnectShortDropoutsMs,
  graphRecordingConditionOrDefault,
  graphSmoothnessOrDefault,
  graphVoiceLockOrDefault,
  graphVoiceRangeOrDefault,
} from "./graph-split-values.js";
import { applyPromotedGraphDefaultsToState } from "./graph-promoted-defaults.js";
import {
  applyPromotedPauseDefaultsToState,
  pauseDefaultValues,
  pauseFieldValuesFromDefaults,
  syncPauseAdvancedDefaults,
} from "./pause-split-state.js";
import {
  applyPromotedSizeReductionDefaultsToState,
  defaultSizeReductionModeFromDefaults,
  sizeReductionAdvancedDefaults,
  syncSizeReductionState,
} from "./size-reduction-split-state.js";
import {
  clampChorusingPauseSeconds,
  clampChorusingRepeatCount,
  splitButtonDefaults,
  fieldStates,
  pitchHumModeOrDefault,
  shareTargetOrDefault,
  clampVoiceRecordingCountdownSeconds,
} from "./split-button-state-defaults.js";
import { updateEditorRuntimeConfig } from "./editor-runtime-config.js";

type CompleteSplitButtonDefaults = Required<SplitButtonDefaults>;
type ShareTarget = FieldSplitButtonState["shareTarget"];
type FieldSplitButtonPauseType = {
  defaultPauseDetectionAlgorithm?: unknown;
  pauseDetectionAlgorithm?: unknown;
  shareTarget?: ShareTarget;
};

function replaceSplitButtonDefaults(values: Partial<CompleteSplitButtonDefaults>): CompleteSplitButtonDefaults {
  const nextDefaults = {
    ...splitButtonDefaults(),
    ...values,
  };
  updateEditorRuntimeConfig({ splitButtonDefaults: nextDefaults });
  return nextDefaults;
}

export function getSplitButtonState(ord: number): FieldSplitButtonState {
  const defaults = splitButtonDefaults();
  const defaultGraphConnectShortDropoutsMs = clampGraphConnectShortDropoutsMs(defaults.graphConnectShortDropoutsMs);
  const defaultGraphRecordingCondition = graphRecordingConditionOrDefault(defaults.graphRecordingCondition);
  const defaultGraphSmoothness = graphSmoothnessOrDefault(defaults.graphSmoothness);
  const defaultGraphVoiceLock = graphVoiceLockOrDefault(defaults.graphVoiceLock);
  const defaultGraphVoiceRange = graphVoiceRangeOrDefault(defaults.graphVoiceRange);
  const defaultOutputFormat = outputFormatOrDefault(defaults.outputFormat);
  const defaultSizeReductionMode = defaultSizeReductionModeFromDefaults(defaults);
  const defaultSizeReductionParams = sizeReductionAdvancedDefaults(defaults);
  const defaultVolumeStepDb = clampVolumeStepDb(defaults.volumeStepDb);
  const defaultSpeedStep = clampSpeedStep(defaults.speedStep);
  const defaultRepeatPauseSeconds = clampRepeatPauseSeconds(defaults.repeatPauseSeconds);
  const defaultChorusingPauseSeconds = clampChorusingPauseSeconds(defaults.chorusingPauseSeconds);
  const defaultChorusingAutoAdvance = defaults.chorusingAutoAdvanceByDefault === true;
  const defaultChorusingRepeatCount = clampChorusingRepeatCount(defaults.chorusingAutoAdvanceRepeats);
  const defaultVoiceRecordingCountdownSeconds = clampVoiceRecordingCountdownSeconds(
    defaults.voiceRecordingCountdownSeconds,
  );
  const pauseDefaults = pauseDefaultValues(defaults);
  const defaultPitchHumMode = pitchHumModeOrDefault(defaults.pitchHumMode);
  const defaultDereverb = dereverbValues(defaults.dereverb);
  const defaultDeclick = declickValues(defaults.declick);
  const defaultDenoiseAlgorithm = defaults.denoiseAlgorithm;
  const defaultDpdfnetAttnLimitDb = clampDpdfnetAttnLimitDb(defaults.dpdfnetAttnLimitDb);
  const defaultShareTarget = shareTargetOrDefault(defaults.shareTarget);
  const states = fieldStates();
  const existing = states[ord];
  if (existing) {
    syncDereverbDefaults(existing, defaultDereverb);
    syncUneditedDefault(existing, "declick", "defaultDeclick", defaultDeclick, "declickEdited");
    const runtimeState = existing as FieldSplitButtonState & FieldSplitButtonPauseType;
    repairNumericDefault(existing, "repeatPauseSeconds", "defaultRepeatPauseSeconds", defaultRepeatPauseSeconds, "repeatPauseEdited");
    repairNumericDefault(existing, "chorusingPauseSeconds", "defaultChorusingPauseSeconds", defaultChorusingPauseSeconds, "chorusingEdited");
    repairNumericDefault(existing, "chorusingRepeatCount", "defaultChorusingRepeatCount", defaultChorusingRepeatCount, "chorusingEdited");
    if (typeof existing.chorusingAutoAdvance !== "boolean") {
      existing.chorusingAutoAdvance = defaultChorusingAutoAdvance;
      existing.defaultChorusingAutoAdvance = defaultChorusingAutoAdvance;
      existing.chorusingEdited = false;
    }
    repairNumericDefault(existing, "voiceRecordingCountdownSeconds", "defaultVoiceRecordingCountdownSeconds", defaultVoiceRecordingCountdownSeconds, "voiceRecordingCountdownEdited");
    if (runtimeState.shareTarget !== "catbox" && runtimeState.shareTarget !== "litterbox") {
      runtimeState.shareTarget = defaultShareTarget;
      existing.shareEdited = false;
    }
    syncSizeReductionState(existing, defaultSizeReductionMode, defaultSizeReductionParams);
    if (
      runtimeState.pauseDetectionAlgorithm !== "silencedetect" &&
      runtimeState.pauseDetectionAlgorithm !== "silero_vad"
    ) {
      existing.pauseDetectionAlgorithm = pauseDefaults.defaultPauseDetectionAlgorithm;
      existing.defaultPauseDetectionAlgorithm = pauseDefaults.defaultPauseDetectionAlgorithm;
      existing.pauseEdited = false;
    }
    if (
      runtimeState.defaultPauseDetectionAlgorithm !== "silencedetect" &&
      runtimeState.defaultPauseDetectionAlgorithm !== "silero_vad"
    ) {
      existing.defaultPauseDetectionAlgorithm = pauseDefaults.defaultPauseDetectionAlgorithm;
    }
    syncPauseAdvancedDefaults(existing, pauseDefaults);
    if (!existing.shareEdited && existing.shareTarget !== defaultShareTarget) {
      existing.shareTarget = defaultShareTarget;
    }
    syncUneditedDefault(existing, "volumeStepDb", "defaultVolumeStepDb", defaultVolumeStepDb, "volumeEdited");
    syncUneditedDefault(existing, "speedStep", "defaultSpeedStep", defaultSpeedStep, "speedEdited");
    syncUneditedDefault(existing, "repeatPauseSeconds", "defaultRepeatPauseSeconds", defaultRepeatPauseSeconds, "repeatPauseEdited");
    syncUneditedDefault(existing, "chorusingPauseSeconds", "defaultChorusingPauseSeconds", defaultChorusingPauseSeconds, "chorusingEdited");
    syncUneditedDefault(existing, "chorusingAutoAdvance", "defaultChorusingAutoAdvance", defaultChorusingAutoAdvance, "chorusingEdited");
    syncUneditedDefault(existing, "chorusingRepeatCount", "defaultChorusingRepeatCount", defaultChorusingRepeatCount, "chorusingEdited");
    syncUneditedDefault(existing, "voiceRecordingCountdownSeconds", "defaultVoiceRecordingCountdownSeconds", defaultVoiceRecordingCountdownSeconds, "voiceRecordingCountdownEdited");
    syncUneditedDefault(existing, "pauseAggressiveness", "defaultPauseAggressiveness", pauseDefaults.defaultPauseAggressiveness, "pauseEdited");
    syncUneditedDefault(existing, "pauseDetectionAlgorithm", "defaultPauseDetectionAlgorithm", pauseDefaults.defaultPauseDetectionAlgorithm, "pauseEdited");
    syncUneditedDefault(existing, "outputFormat", "defaultOutputFormat", defaultOutputFormat, "outputFormatEdited");
    syncUneditedDefault(existing, "pitchHumMode", "defaultPitchHumMode", defaultPitchHumMode, "pitchHumEdited");
    syncUneditedDefault(existing, "denoiseAlgorithm", "defaultDenoiseAlgorithm", defaultDenoiseAlgorithm, "denoiseEdited");
    syncUneditedDefault(existing, "dpdfnetAttnLimitDb", "defaultDpdfnetAttnLimitDb", defaultDpdfnetAttnLimitDb, "dpdfnetEdited");
    syncUneditedDefault(existing, "graphVoiceRange", "defaultGraphVoiceRange", defaultGraphVoiceRange, "graphEdited");
    syncUneditedDefault(existing, "graphRecordingCondition", "defaultGraphRecordingCondition", defaultGraphRecordingCondition, "graphEdited");
    syncUneditedDefault(existing, "graphSmoothness", "defaultGraphSmoothness", defaultGraphSmoothness, "graphEdited");
    syncUneditedDefault(existing, "graphConnectShortDropoutsMs", "defaultGraphConnectShortDropoutsMs", defaultGraphConnectShortDropoutsMs, "graphEdited");
    syncUneditedDefault(existing, "graphVoiceLock", "defaultGraphVoiceLock", defaultGraphVoiceLock, "graphEdited");
    return existing;
  }
  const state: FieldSplitButtonState = {
    dereverb: { ...defaultDereverb },
    declick: { ...defaultDeclick },
    defaultDereverb,
    defaultDeclick,
    dereverbEdited: false,
    declickEdited: false,
    chorusingAutoAdvance: defaultChorusingAutoAdvance,
    chorusingEdited: false,
    chorusingPauseSeconds: defaultChorusingPauseSeconds,
    chorusingRepeatCount: defaultChorusingRepeatCount,
    defaultChorusingAutoAdvance: defaultChorusingAutoAdvance,
    defaultChorusingPauseSeconds: defaultChorusingPauseSeconds,
    defaultChorusingRepeatCount: defaultChorusingRepeatCount,
    defaultDenoiseAlgorithm,
    defaultDpdfnetAttnLimitDb,
    defaultGraphConnectShortDropoutsMs,
    defaultGraphRecordingCondition,
    defaultGraphSmoothness,
    defaultGraphVoiceLock,
    defaultGraphVoiceRange,
    defaultOutputFormat,
    defaultSizeReductionMode,
    ...defaultSizeReductionParams,
    ...pauseDefaults,
    defaultPitchHumMode,
    defaultRepeatPauseSeconds,
    defaultVoiceRecordingCountdownSeconds,
    defaultVolumeStepDb,
    defaultSpeedStep,
    denoiseAlgorithm: defaultDenoiseAlgorithm,
    denoiseEdited: false,
    dpdfnetAttnLimitDb: defaultDpdfnetAttnLimitDb,
    dpdfnetEdited: false,
    graphConnectShortDropoutsMs: defaultGraphConnectShortDropoutsMs,
    graphEdited: false,
    graphRecordingCondition: defaultGraphRecordingCondition,
    graphSmoothness: defaultGraphSmoothness,
    graphVoiceLock: defaultGraphVoiceLock,
    graphVoiceRange: defaultGraphVoiceRange,
    outputFormat: defaultOutputFormat,
    outputFormatEdited: false,
    sizeReductionEdited: false,
    sizeReductionMode: defaultSizeReductionMode,
    sizeReductionBitrateKbps: defaultSizeReductionParams.defaultSizeReductionBitrateKbps,
    sizeReductionSampleRateHz: defaultSizeReductionParams.defaultSizeReductionSampleRateHz,
    sizeReductionChannels: defaultSizeReductionParams.defaultSizeReductionChannels,
    ...pauseFieldValuesFromDefaults(pauseDefaults),
    pauseEdited: false,
    pitchHumEdited: false,
    pitchHumMode: defaultPitchHumMode,
    repeatPauseEdited: false,
    repeatPauseSeconds: defaultRepeatPauseSeconds,
    shareEdited: false,
    shareTarget: defaultShareTarget,
    speedEdited: false,
    speedStep: defaultSpeedStep,
    voiceRecordingCountdownEdited: false,
    voiceRecordingCountdownSeconds: defaultVoiceRecordingCountdownSeconds,
    volumeEdited: false,
    volumeStepDb: defaultVolumeStepDb,
  };
  states[ord] = state;
  return state;
}

function applyPromotedDefaultsToState(
  state: FieldSplitButtonState,
  defaults: CompleteSplitButtonDefaults,
  values: SplitDefaultSaveRequest["defaults"],
  forceCurrentField: boolean,
): void {
  if (values.volumeStepDb !== undefined) {
    promoteDefault(state, "volumeStepDb", "defaultVolumeStepDb", "volumeEdited", clampVolumeStepDb(defaults.volumeStepDb), forceCurrentField);
  }
  if (values.speedStep !== undefined) {
    promoteDefault(state, "speedStep", "defaultSpeedStep", "speedEdited", clampSpeedStep(defaults.speedStep), forceCurrentField);
  }
  if (values.repeatPauseSeconds !== undefined) {
    promoteDefault(state, "repeatPauseSeconds", "defaultRepeatPauseSeconds", "repeatPauseEdited", clampRepeatPauseSeconds(defaults.repeatPauseSeconds), forceCurrentField);
  }
  if (values.chorusingPauseSeconds !== undefined) {
    promoteDefault(state, "chorusingPauseSeconds", "defaultChorusingPauseSeconds", "chorusingEdited", clampChorusingPauseSeconds(defaults.chorusingPauseSeconds), forceCurrentField);
  }
  if (values.chorusingAutoAdvanceByDefault !== undefined) {
    promoteDefault(state, "chorusingAutoAdvance", "defaultChorusingAutoAdvance", "chorusingEdited", defaults.chorusingAutoAdvanceByDefault === true, forceCurrentField);
  }
  if (values.chorusingAutoAdvanceRepeats !== undefined) {
    promoteDefault(state, "chorusingRepeatCount", "defaultChorusingRepeatCount", "chorusingEdited", clampChorusingRepeatCount(defaults.chorusingAutoAdvanceRepeats), forceCurrentField);
  }
  if (values.voiceRecordingCountdownSeconds !== undefined) {
    promoteDefault(state, "voiceRecordingCountdownSeconds", "defaultVoiceRecordingCountdownSeconds", "voiceRecordingCountdownEdited", clampVoiceRecordingCountdownSeconds(
      defaults.voiceRecordingCountdownSeconds,
    ), forceCurrentField);
  }
  applyPromotedPauseDefaultsToState(state, defaults, values, forceCurrentField);
  promoteDereverbDefaults(state, values.dereverb, forceCurrentField);
  if (values.declick !== undefined) {
    promoteDefault(state, "declick", "defaultDeclick", "declickEdited", declickValues(values.declick), forceCurrentField);
  }
  if (values.denoiseAlgorithm !== undefined) {
    promoteDefault(state, "denoiseAlgorithm", "defaultDenoiseAlgorithm", "denoiseEdited", defaults.denoiseAlgorithm, forceCurrentField);
  }
  if (values.dpdfnetAttnLimitDb !== undefined) {
    promoteDefault(state, "dpdfnetAttnLimitDb", "defaultDpdfnetAttnLimitDb", "dpdfnetEdited", clampDpdfnetAttnLimitDb(defaults.dpdfnetAttnLimitDb), forceCurrentField);
  }
  applyPromotedSizeReductionDefaultsToState(state, defaults, values, forceCurrentField);
  if (values.pitchHumMode !== undefined) {
    promoteDefault(state, "pitchHumMode", "defaultPitchHumMode", "pitchHumEdited", pitchHumModeOrDefault(defaults.pitchHumMode), forceCurrentField);
  }
  if (values.shareTarget !== undefined) {
    const nextShareTarget = shareTargetOrDefault(defaults.shareTarget);
    if (forceCurrentField || !state.shareEdited) state.shareTarget = nextShareTarget;
    if (forceCurrentField) state.shareEdited = false;
  }
  applyPromotedGraphDefaultsToState(state, defaults, values, forceCurrentField);
}

export function promoteSplitDefaultsForField(
  ord: number,
  values: SplitDefaultSaveRequest["defaults"],
): FieldSplitButtonState {
  const splitDefaults = { ...values };
  delete splitDefaults.repeatPlaybackByDefault;
  const nextDefaults = replaceSplitButtonDefaults(splitDefaults);
  for (const [rawOrd, state] of Object.entries(fieldStates())) {
    const forceCurrentField = Number(rawOrd) === ord;
    applyPromotedDefaultsToState(state, nextDefaults, values, forceCurrentField);
  }
  return getSplitButtonState(ord);
}
