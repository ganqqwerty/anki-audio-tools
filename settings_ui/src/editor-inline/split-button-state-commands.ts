import type {
  EditorCommand,
  EditorCommandPayload,
  FieldSplitButtonState,
} from "./types.js";
import type { SplitDefaultSaveRequest } from "./split-default-save-types.js";

function graphSettingsPayload(state: FieldSplitButtonState): NonNullable<EditorCommandPayload["graphSettings"]> {
  return {
    connectShortDropoutsMs: state.graphConnectShortDropoutsMs,
    recordingCondition: state.graphRecordingCondition,
    smoothness: state.graphSmoothness,
    voiceLock: state.graphVoiceLock,
    voiceRange: state.graphVoiceRange,
  };
}

function activePauseOverrides(state: FieldSplitButtonState): NonNullable<EditorCommandPayload["overrides"]> {
  if (state.pauseDetectionAlgorithm === "silero_vad") {
    return {
      pauseAggressiveness: state.pauseAggressiveness,
      pauseDetectionAlgorithm: state.pauseDetectionAlgorithm,
      pauseThreshold: state.pauseSileroThreshold,
      pauseMinSilenceSeconds: state.pauseSileroMinSilenceSeconds,
      pauseMinSpeechSeconds: state.pauseSileroMinSpeechSeconds,
      pausePreprocessDenoise: state.pauseSileroPreprocessDenoise,
    };
  }
  return {
    pauseAggressiveness: state.pauseAggressiveness,
    pauseDetectionAlgorithm: state.pauseDetectionAlgorithm,
    pauseThreshold: state.pauseSilencedetectThresholdDb,
    pauseMinSilenceSeconds: state.pauseSilencedetectMinSilenceSeconds,
    pauseMinSpeechSeconds: state.pauseSilencedetectMinSpeechSeconds,
    pausePreprocessDenoise: state.pauseSilencedetectPreprocessDenoise,
  };
}

export function buildSplitCommandPayloadFromState(
  command: EditorCommand,
  ord: number,
  state: FieldSplitButtonState,
): EditorCommandPayload {
  if (command === "aqe:dereverb") return { command, fieldOrd: ord, overrides: { dereverb: { ...state.dereverb } } };
  if (command === "aqe:volume-up" || command === "aqe:volume-down") {
    return { command, fieldOrd: ord, overrides: { volumeStepDb: state.volumeStepDb } };
  }
  if (command === "aqe:faster" || command === "aqe:slower") {
    return { command, fieldOrd: ord, overrides: { speedStep: state.speedStep } };
  }
  if (command === "aqe:remove-pauses") {
    return {
      command,
      fieldOrd: ord,
      overrides: activePauseOverrides(state),
    };
  }
  if (command === "aqe:convert") {
    return { command, fieldOrd: ord, overrides: { targetFormat: state.outputFormat } };
  }
  if (command === "aqe:reduce-size") {
    return {
      command,
      fieldOrd: ord,
      overrides: {
        sizeReductionMode: state.sizeReductionMode,
        sizeReductionBitrateKbps: state.sizeReductionBitrateKbps,
        sizeReductionSampleRateHz: state.sizeReductionSampleRateHz,
        sizeReductionChannels: state.sizeReductionChannels,
      },
    };
  }
  if (command === "aqe:share" || command === "aqe:share-recording") {
    return { command, fieldOrd: ord, shareTarget: state.shareTarget };
  }
  if (
    command === "aqe:denoise-standard" ||
    command === "aqe:rnnoise" ||
    command === "aqe:dpdfnet" ||
    command === "aqe:voice-only"
  ) {
    const selectedCommand = denoiseCommandFor(state.denoiseAlgorithm);
    const overrides: EditorCommandPayload["overrides"] = { denoiseAlgorithm: state.denoiseAlgorithm };
    if (state.denoiseAlgorithm === "dpdfnet") {
      overrides.dpdfnetAttnLimitDb = state.dpdfnetAttnLimitDb;
    }
    return { command: selectedCommand, fieldOrd: ord, overrides };
  }
  if (command === "aqe:analyze" || command === "aqe:pitch-hum" || command === "aqe:record-voice") {
    const payload: EditorCommandPayload = {
      command,
      fieldOrd: ord,
      graphSettings: graphSettingsPayload(state),
    };
    if (command === "aqe:pitch-hum") {
      payload.overrides = { pitchHumMode: state.pitchHumMode };
    }
    return payload;
  }
  return { command, fieldOrd: ord };
}

export function buildSplitDefaultSaveRequestFromState(
  command: EditorCommand,
  ord: number,
  state: FieldSplitButtonState,
): SplitDefaultSaveRequest {
  const request: SplitDefaultSaveRequest = {
    defaults: {},
    fieldOrd: ord,
  };
  if (command === "aqe:volume-up" || command === "aqe:volume-down") {
    request.defaults.volumeStepDb = state.volumeStepDb;
  } else if (command === "aqe:faster" || command === "aqe:slower") {
    request.defaults.speedStep = state.speedStep;
  } else if (command === "aqe:remove-pauses") {
    request.defaults.pauseAggressiveness = state.pauseAggressiveness;
    request.defaults.pauseDetectionAlgorithm = state.pauseDetectionAlgorithm;
    request.defaults.pauseSilencedetectThresholdDb = state.pauseSilencedetectThresholdDb;
    request.defaults.pauseSilencedetectMinSilenceSeconds = state.pauseSilencedetectMinSilenceSeconds;
    request.defaults.pauseSilencedetectMinSpeechSeconds = state.pauseSilencedetectMinSpeechSeconds;
    request.defaults.pauseSilencedetectPreprocessDenoise = state.pauseSilencedetectPreprocessDenoise;
    request.defaults.pauseSileroThreshold = state.pauseSileroThreshold;
    request.defaults.pauseSileroMinSilenceSeconds = state.pauseSileroMinSilenceSeconds;
    request.defaults.pauseSileroMinSpeechSeconds = state.pauseSileroMinSpeechSeconds;
    request.defaults.pauseSileroPreprocessDenoise = state.pauseSileroPreprocessDenoise;
  } else if (
    command === "aqe:denoise-standard" ||
    command === "aqe:rnnoise" ||
    command === "aqe:dpdfnet" ||
    command === "aqe:voice-only"
  ) {
    request.defaults.denoiseAlgorithm = state.denoiseAlgorithm;
    request.defaults.dpdfnetAttnLimitDb = state.dpdfnetAttnLimitDb;
  } else if (command === "aqe:analyze") {
    request.defaults.graphVoiceRange = state.graphVoiceRange;
    request.defaults.graphRecordingCondition = state.graphRecordingCondition;
    request.defaults.graphSmoothness = state.graphSmoothness;
    request.defaults.graphConnectShortDropoutsMs = state.graphConnectShortDropoutsMs;
    request.defaults.graphVoiceLock = state.graphVoiceLock;
  } else if (command === "aqe:pitch-hum") {
    request.defaults.pitchHumMode = state.pitchHumMode;
  } else if (command === "aqe:reduce-size") {
    request.defaults.sizeReductionMode = state.sizeReductionMode;
    request.defaults.sizeReductionBitrateKbps = state.sizeReductionBitrateKbps;
    request.defaults.sizeReductionSampleRateHz = state.sizeReductionSampleRateHz;
    request.defaults.sizeReductionChannels = state.sizeReductionChannels;
  } else if (command === "aqe:share") {
    request.defaults.shareTarget = state.shareTarget;
  } else if (command === "aqe:record-voice") {
    request.defaults.voiceRecordingCountdownSeconds = state.voiceRecordingCountdownSeconds;
  }
  if (command === "aqe:dereverb") request.defaults.dereverb = { ...state.dereverb };
  return request;
}

function denoiseCommandFor(algorithm: FieldSplitButtonState["denoiseAlgorithm"]): EditorCommand {
  switch (algorithm) {
    case "rnnoise": return "aqe:rnnoise";
    case "dpdfnet": return "aqe:dpdfnet";
    case "voice_only": return "aqe:voice-only";
    default: return "aqe:denoise-standard";
  }
}
