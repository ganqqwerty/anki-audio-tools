import { DEFAULT_DEREVERB } from "../src/lib/dereverb-parameters.js";
import { DEFAULT_DECLICK } from "../src/lib/declick-parameters.js";
/**
 * Tests for src/settings/async-jobs.ts
 *
 * Verifies that startAsyncOp:
 *  - sends the correct settings.async bridge command
 *  - returns a Promise that resolves when onAsyncDone fires with ok=true
 *  - returns a Promise that rejects when onAsyncDone fires with ok=false
 *  - calls the progress callback on onAsyncProgress
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { DEFAULT_EDITOR_BUTTON_MODES } from "../src/lib/editor-toolbar-buttons.js";
import {
  _clearPendingForTest,
  handleAsyncDone,
  handleAsyncProgress,
  startAsyncOp,
} from "../src/settings/async-jobs.js";
import {
  DenoiseAlgorithm,
  GraphRecordingCondition,
  GraphSmoothness,
  GraphVoiceLock,
  GraphVoiceRange,
  OutputFormat,
  PauseAggressiveness,
  PauseDetectionAlgorithm,
  PitchHumMode,
  ShareTarget,
  VisibleEditorButton,
} from "../src/lib/types.js";

const pycmd = (globalThis as unknown as Record<string, ReturnType<typeof vi.fn>>)["pycmd"]!;
const config = {
  _config_version: 2,
    ...DEFAULT_DEREVERB,
    ...DEFAULT_DECLICK,
  enabled: true,
  debug_logging: true,
  show_ffmpeg_commands: false,
  enable_reviewer_editor: true,
  repeat_playback_by_default: true,
  repeat_pause_seconds: 0,
  chorusing_pause_seconds: 0,
  chorusing_auto_advance_by_default: false,
  chorusing_auto_advance_repeats: 3,
  chorusing_marker_interval_ms: 500,
  voice_recording_countdown_seconds: 0,
  share_target: ShareTarget.Litterbox,
  show_graph_by_default: true,
  selection_marker_shift_buttons_enabled: false,
  editor_history_size: 100,
  visible_editor_buttons: [
    VisibleEditorButton.AqePlay,
    VisibleEditorButton.AqeAnalyze,
    VisibleEditorButton.AqeChorusingNext,
    VisibleEditorButton.AqeChorusingPrevious,
    VisibleEditorButton.AqeShowFile,
    VisibleEditorButton.AqeShare,
    VisibleEditorButton.AqePreset,
    VisibleEditorButton.AqeReduceSize,
    VisibleEditorButton.AqeRemovePauses,
    VisibleEditorButton.AqeDenoiseStandard,
    VisibleEditorButton.AqeSlower,
    VisibleEditorButton.AqeFaster,
    VisibleEditorButton.AqeDeleteSelection,
    VisibleEditorButton.AqeDeleteREST,
    VisibleEditorButton.AqeUndo,
    VisibleEditorButton.AqeRedo,
    VisibleEditorButton.AqeSettings,
  ],
  editor_button_modes: { ...DEFAULT_EDITOR_BUTTON_MODES },
  graph_voice_range: GraphVoiceRange.General,
  graph_recording_condition: GraphRecordingCondition.Auto,
  graph_smoothness: GraphSmoothness.VerySmooth,
  graph_connect_short_dropouts_ms: 240,
  graph_voice_lock: GraphVoiceLock.Balanced,
  audio_processing_presets: [],
  audio_trigger_rules: [],
  speed_step: 1.5,
  min_speed: 0.2,
  max_speed: 5.0,
  volume_step_db: 15.0,
  min_volume_db: -40.0,
  max_volume_db: 40.0,
  pause_silencedetect_threshold_db: -45,
  pause_silencedetect_min_silence_seconds: 0.3,
  pause_silencedetect_min_speech_seconds: 0.1,
  pause_silencedetect_preprocess_denoise: true,
  pause_silero_threshold: 0.5,
  pause_silero_min_silence_seconds: 0.45,
  pause_silero_min_speech_seconds: 0.1,
  pause_silero_preprocess_denoise: false,
  output_format: OutputFormat.Mp3,
  size_reduction_mode: PauseAggressiveness.Normal,
  size_reduction_bitrate_kbps: 64,
  size_reduction_sample_rate_hz: 32000,
  size_reduction_channels: 1,
  ffmpeg_path: "/opt/homebrew/bin/ffmpeg",
  deep_filter_post_filter: true,
  dpdfnet_attn_limit_db: 12.0,
  denoise_algorithm: DenoiseAlgorithm.Standard,
  pitch_hum_mode: PitchHumMode.Direct,
  pause_aggressiveness: PauseAggressiveness.Normal,
  pause_detection_algorithm: PauseDetectionAlgorithm.Silencedetect,
};

afterEach(() => {
  _clearPendingForTest();
});

function asyncCommandAt(index: number): { id: string; op: string; payload: unknown } {
  const command = pycmd.mock.calls[index]?.[0] ?? "";
  const envelope = JSON.parse(String(command).slice("bridge:".length)) as {
    command: string;
    payload: { id: string; op: string; payload: unknown };
  };
  expect(envelope.command).toBe("settings.async");
  return envelope.payload;
}

describe("startAsyncOp", () => {
  it("calls pycmd with settings.async containing op and payload", () => {
    void startAsyncOp("health_check", { config });
    const call = pycmd.mock.calls[0]?.[0] ?? "";
    expect(call).toMatch(/^bridge:/);
    const parsed = asyncCommandAt(0);
    expect(parsed.op).toBe("health_check");
    expect(parsed.payload).toEqual({ config });
  });

  it("generates a unique id for each call", () => {
    void startAsyncOp("health_check", { config });
    void startAsyncOp("support_report", { config });
    const id1 = asyncCommandAt(0).id;
    const id2 = asyncCommandAt(1).id;
    expect(id1).not.toBe(id2);
  });

  it("promise resolves with result when onAsyncDone fires ok=true", async () => {
    const promise = startAsyncOp("health_check", { config });
    const id = asyncCommandAt(0).id;

    handleAsyncDone({
      id,
      ok: true,
      result: {
        collection_available: true,
        deck_count: 1,
        note_type_count: 2,
        card_count: 3,
      },
    });

    const result = await promise;
    expect(result.card_count).toBe(3);
  });

  it("promise rejects with error when onAsyncDone fires ok=false", async () => {
    const promise = startAsyncOp("health_check", { config });
    const id = asyncCommandAt(0).id;

    handleAsyncDone({ id, ok: false, error: "API timeout" });

    await expect(promise).rejects.toMatchObject({
      code: "AQE-FRONTEND-002",
      message: "API timeout",
    });
  });

  it("rejects with structured backend user errors", async () => {
    const promise = startAsyncOp("health_check", { config });
    const id = asyncCommandAt(0).id;

    handleAsyncDone({
      id,
      ok: false,
      error: "Invalid settings payload",
      user_error: { code: "AQE-SETTINGS-001", message: "Invalid settings payload" },
    });

    await expect(promise).rejects.toMatchObject({
      code: "AQE-SETTINGS-001",
      message: "Invalid settings payload",
    });
  });

  it("calls onProgress callback with pct and message", () => {
    const onProgress = vi.fn();
    void startAsyncOp("show_log_file", {}, onProgress);
    const id = asyncCommandAt(0).id;

    handleAsyncProgress({ id, progress: 50, message: "Fetching…" });
    expect(onProgress).toHaveBeenCalledWith(50, "Fetching…");
  });

  it("ignores onAsyncDone for unknown job ids", () => {
    expect(() => {
      handleAsyncDone({ id: "unknown-id", ok: true, result: {} });
    }).not.toThrow();
  });

  it("cleans up pending map after resolution", async () => {
    const promise = startAsyncOp("support_report", { config });
    const id = asyncCommandAt(0).id;

    handleAsyncDone({ id, ok: true, result: { reportFilePath: "/tmp/support-report.txt" } });
    await promise;

    // A second done with the same ID should be silently ignored
    expect(() => {
      handleAsyncDone({ id, ok: false, error: "late" });
    }).not.toThrow();
  });

  it("rejects when an async result payload does not match the operation", async () => {
    const promise = startAsyncOp("show_log_file", {});
    const id = asyncCommandAt(0).id;

    handleAsyncDone({ id, ok: true, result: { reportFilePath: "/tmp/support-report.txt" } });

    await expect(promise).rejects.toMatchObject({
      code: "AQE-FRONTEND-001",
      message: "Invalid async result payload for show_log_file",
    });
  });
});

describe("handleAsyncProgress", () => {
  it("silently ignores unknown job ids", () => {
    expect(() => {
      handleAsyncProgress({ id: "no-such-id", progress: 10, message: "x" });
    }).not.toThrow();
  });
});
