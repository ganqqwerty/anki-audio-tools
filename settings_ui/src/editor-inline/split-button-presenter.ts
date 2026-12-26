import { dereverbEngineLabel, type DereverbValues } from "../lib/dereverb-parameters.js";
import { declickEngineLabel, type DeclickValues } from "../lib/declick-parameters.js";
import { isDenoiseCommand } from "./commands.js";
import { t } from "../lib/i18n.js";
import { formatGraphRecordingCondition, formatGraphSmoothness, formatGraphVoiceLock, formatGraphVoiceRange } from "./graph-split-values.js";
import {
  formatDenoiseAlgorithm,
  formatOutputFormat,
  formatPauseDetectionAlgorithm,
  formatSizeReductionMode,
  formatSpeedStep,
  formatVoiceRecordingCountdownSeconds,
  formatVolumeDb,
} from "./split-button-state.js";
import type { GraphRecordingCondition, GraphSmoothness, GraphVoiceLock, GraphVoiceRange } from "./graph-settings.js";
import type { ButtonSpec, FieldSplitButtonState } from "./types.js";

type DenoiseAlgorithm = FieldSplitButtonState["denoiseAlgorithm"];
type OutputFormatValue = FieldSplitButtonState["outputFormat"];
type PitchHumMode = FieldSplitButtonState["pitchHumMode"];
type ShareTarget = FieldSplitButtonState["shareTarget"];

type SplitButtonValueState = {
  dereverb: DereverbValues;
  declick: DeclickValues;
  denoiseAlgorithm: DenoiseAlgorithm;
  dpdfnetAttnLimitDb: number;
  graphConnectShortDropoutsMs: number;
  graphRecordingCondition: GraphRecordingCondition;
  graphSmoothness: GraphSmoothness;
  graphVoiceLock: GraphVoiceLock;
  graphVoiceRange: GraphVoiceRange;
  outputFormat: OutputFormatValue;
  pauseAggressiveness: FieldSplitButtonState["pauseAggressiveness"];
  pauseDetectionAlgorithm: FieldSplitButtonState["pauseDetectionAlgorithm"];
  pitchHumMode: PitchHumMode;
  shareTarget: ShareTarget;
  sizeReductionMode: FieldSplitButtonState["sizeReductionMode"];
  sizeReductionBitrateKbps: number;
  sizeReductionSampleRateHz: number;
  sizeReductionChannels: number;
  speedStep: number;
  voiceRecordingCountdownSeconds: number;
  volumeStepDb: number;
};

export function graphSummary(state: SplitButtonValueState): string {
  return [
    formatGraphVoiceRange(state.graphVoiceRange),
    formatGraphRecordingCondition(state.graphRecordingCondition),
    formatGraphSmoothness(state.graphSmoothness),
    `${state.graphConnectShortDropoutsMs} ms`,
    formatGraphVoiceLock(state.graphVoiceLock),
  ].join(" · ");
}

export function primaryTitle(
  button: ButtonSpec,
  outputFormat: OutputFormatValue,
  denoiseAlgorithm: DenoiseAlgorithm,
  sizeReductionMode: FieldSplitButtonState["sizeReductionMode"],
): string {
  if (button.command === "aqe:convert") {
    return t("editor.command.convert.title", { format: formatOutputFormat(outputFormat) });
  }
  if (button.command === "aqe:reduce-size") {
    return t("editor.command.reduce_size.title", { level: formatSizeReductionMode(sizeReductionMode) });
  }
  if (!isDenoiseCommand(button.command)) return button.title;
  return t("editor.command.denoise.title", { algorithm: formatDenoiseAlgorithm(denoiseAlgorithm) });
}

export function primaryInitiallyDisabled(command: ButtonSpec["command"]): boolean {
  return (
    command === "aqe:record-voice" ||
    command === "aqe:play-recording" ||
    command === "aqe:share-recording" ||
    command === "aqe:show-recording-file"
  );
}

export function primaryDisabledReason(command: ButtonSpec["command"]): string | undefined {
  if (command === "aqe:record-voice") return t("editor.command.record_voice.disabled_title");
  if (command === "aqe:play-recording") return t("editor.command.play_recording.disabled_title");
  if (command === "aqe:share-recording") return t("editor.command.share_recording.disabled_title");
  if (command === "aqe:show-recording-file") return t("editor.command.show_recording_file.disabled_title");
  return undefined;
}

function groupedSpeedValueLabel(speedStep: number): string {
  return formatSpeedStep(speedStep, "aqe:faster");
}

function denoiseValueLabel(denoiseAlgorithm: DenoiseAlgorithm, dpdfnetAttnLimitDb: number): string {
  if (denoiseAlgorithm !== "dpdfnet") {
    return formatDenoiseAlgorithm(denoiseAlgorithm);
  }
  let aggressivenessKey = "normal";
  if (dpdfnetAttnLimitDb === 6) aggressivenessKey = "gentle";
  if (dpdfnetAttnLimitDb === 18) aggressivenessKey = "aggressive";
  const strength = t(`settings.pause_aggressiveness.${aggressivenessKey}`);
  return `${formatDenoiseAlgorithm(denoiseAlgorithm)} (${strength})`;
}

export function currentValueLabel(
  button: ButtonSpec,
  groupSlug: "speed" | "volume" | undefined,
  state: SplitButtonValueState,
): string {
  if (button.command === "aqe:declick") return `${declickEngineLabel(state.declick.declick_algorithm)} · ${state.declick.declick_strength}%`;
  if (button.command === "aqe:dereverb") return `${dereverbEngineLabel(state.dereverb.dereverb_algorithm)} · ${Math.round(state.dereverb.dereverb_mix * 100)}%`;
  if (groupSlug === "volume") return formatVolumeDb(state.volumeStepDb);
  if (groupSlug === "speed") return groupedSpeedValueLabel(state.speedStep);
  if (button.command === "aqe:volume-up" || button.command === "aqe:volume-down") return formatVolumeDb(state.volumeStepDb);
  if (button.command === "aqe:faster" || button.command === "aqe:slower") return formatSpeedStep(state.speedStep, button.command);
  if (button.command === "aqe:remove-pauses") {
    const level = pauseStrengthLabel(state.pauseAggressiveness);
    return `${level} · ${formatPauseDetectionAlgorithm(state.pauseDetectionAlgorithm)}`;
  }
  if (button.command === "aqe:convert") return formatOutputFormat(state.outputFormat);
  if (button.command === "aqe:reduce-size") return formatSizeReductionMode(state.sizeReductionMode);
  if (button.command === "aqe:share") {
    return shareTargetLabel(state.shareTarget);
  }
  if (button.command === "aqe:pitch-hum") {
    return state.pitchHumMode === "pitch_tier" ? t("editor.pitch_hum.mode.pitch_tier") : t("editor.pitch_hum.mode.direct");
  }
  if (isDenoiseCommand(button.command)) {
    return denoiseValueLabel(state.denoiseAlgorithm, state.dpdfnetAttnLimitDb);
  }
  if (button.command === "aqe:analyze") return graphSummary(state);
  if (button.command === "aqe:record-voice") {
    return formatVoiceRecordingCountdownSeconds(state.voiceRecordingCountdownSeconds);
  }
  return "";
}

function pauseStrengthLabel(strength: FieldSplitButtonState["pauseAggressiveness"]): string {
  if (strength === "aggressive") return t("settings.pause_aggressiveness.aggressive");
  if (strength === "gentle") return t("settings.pause_aggressiveness.gentle");
  return t("settings.pause_aggressiveness.normal");
}

function shareTargetLabel(target: ShareTarget): string {
  return target === "litterbox" ? t("editor.share.target.litterbox") : t("editor.share.target.catbox");
}
