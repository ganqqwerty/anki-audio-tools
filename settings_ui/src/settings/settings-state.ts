import { DEFAULT_DEREVERB } from "../lib/dereverb-parameters.js";
import { DEFAULT_DECLICK } from "../lib/declick-parameters.js";
import {
  DenoiseAlgorithm,
  Direction,
  GraphRecordingCondition,
  GraphSmoothness,
  GraphVoiceLock,
  GraphVoiceRange,
  Operation,
  OutputFormat,
  PauseDetectionAlgorithm,
  PauseAggressiveness,
  Phase,
  PitchHumMode,
  ShareTarget,
  VisibleEditorButton,
} from "$lib/types.js";
import { DEFAULT_EDITOR_BUTTON_MODES } from "$lib/editor-toolbar-buttons.js";
import type { Config, InitialState } from "$lib/types.js";

export type SettingsTab = "general" | "presets" | "triggers" | "diagnostics";

export const DEFAULT_VISIBLE_EDITOR_BUTTONS = [
  VisibleEditorButton.AqePlay,
  VisibleEditorButton.AqeAnalyze,
  VisibleEditorButton.AqeShowFile,
  VisibleEditorButton.AqeShare,
  VisibleEditorButton.AqePreset,
  VisibleEditorButton.AqeDenoiseStandard,
  VisibleEditorButton.AqeDereverb,
  VisibleEditorButton.AqeDeclick,
  VisibleEditorButton.AqeRemovePauses,
  VisibleEditorButton.AqeSlower,
  VisibleEditorButton.AqeFaster,
  VisibleEditorButton.AqeVolumeDown,
  VisibleEditorButton.AqeVolumeUp,
  VisibleEditorButton.AqeChorusingNext,
  VisibleEditorButton.AqeChorusingPrevious,
  VisibleEditorButton.AqePitchHum,
  VisibleEditorButton.AqeConvert,
  VisibleEditorButton.AqeReduceSize,
  VisibleEditorButton.AqeDeleteSelection,
  VisibleEditorButton.AqeDeleteREST,
  VisibleEditorButton.AqeUndo,
  VisibleEditorButton.AqeRedo,
  VisibleEditorButton.AqeSettings,
] as const satisfies readonly VisibleEditorButton[];

const DEFAULT_AUDIO_PROCESSING_PRESETS: Config["audio_processing_presets"] = [
  {
    id: "default_clean_shorter_louder",
    name: "Denoise, shorten pauses, normalize volume",
    steps: [
      {
        id: "default_clean_shorter_louder_denoise",
        operation: Operation.Denoise,
        parameters: {
          denoise_algorithm: DenoiseAlgorithm.Standard,
        },
      },
      {
        id: "default_clean_shorter_louder_remove_pauses",
        operation: Operation.RemovePauses,
        parameters: {
          pause_aggressiveness: PauseAggressiveness.Normal,
          pause_detection_algorithm: PauseDetectionAlgorithm.Silencedetect,
          pause_threshold: -45,
          pause_min_silence_seconds: 0.3,
          pause_min_speech_seconds: 0.1,
          pause_preprocess_denoise: true,
        },
      },
      {
        id: "default_clean_shorter_louder_normalize_volume",
        operation: Operation.NormalizeVolume,
        parameters: {},
      },
    ],
    graph: {
      enabled: false,
      parameters: {
        graph_voice_range: GraphVoiceRange.General,
        graph_recording_condition: GraphRecordingCondition.Auto,
        graph_smoothness: GraphSmoothness.VerySmooth,
        graph_connect_short_dropouts_ms: 240,
        graph_voice_lock: GraphVoiceLock.Balanced,
      },
    },
  },
];

export const FALLBACK_INITIAL_STATE: InitialState = {
  config: {
    _config_version: 5,
    ...DEFAULT_DEREVERB,
    ...DEFAULT_DECLICK,
    enabled: true,
    debug_logging: true,
    show_ffmpeg_commands: false,
    enable_reviewer_editor: false,
    repeat_playback_by_default: true,
    repeat_pause_seconds: 0,
    chorusing_pause_seconds: 0,
    chorusing_auto_advance_by_default: false,
    chorusing_auto_advance_repeats: 3,
    chorusing_marker_interval_ms: 500,
    share_target: ShareTarget.Litterbox,
    voice_recording_countdown_seconds: 0,
    show_graph_by_default: true,
    selection_marker_shift_buttons_enabled: false,
    editor_history_size: 100,
    visible_editor_buttons: [...DEFAULT_VISIBLE_EDITOR_BUTTONS],
    editor_button_modes: { ...DEFAULT_EDITOR_BUTTON_MODES },
    graph_voice_range: GraphVoiceRange.General,
    graph_recording_condition: GraphRecordingCondition.Auto,
    graph_smoothness: GraphSmoothness.VerySmooth,
    graph_connect_short_dropouts_ms: 240,
    graph_voice_lock: GraphVoiceLock.Balanced,
    audio_processing_presets: DEFAULT_AUDIO_PROCESSING_PRESETS,
    audio_trigger_rules: [],
    speed_step: 1.5,
    min_speed: 0.2,
    max_speed: 5,
    volume_step_db: 15,
    min_volume_db: -40,
    max_volume_db: 40,
    pause_aggressiveness: PauseAggressiveness.Normal,
    pause_detection_algorithm: PauseDetectionAlgorithm.Silencedetect,
    pause_silencedetect_threshold_db: -45,
    pause_silencedetect_min_silence_seconds: 0.3,
    pause_silencedetect_min_speech_seconds: 0.1,
    pause_silencedetect_preprocess_denoise: true,
    pause_silero_threshold: 0.5,
    pause_silero_min_silence_seconds: 0.45,
    pause_silero_min_speech_seconds: 0.1,
    pause_silero_preprocess_denoise: false,
    output_format: OutputFormat.Source,
    size_reduction_mode: PauseAggressiveness.Normal,
    size_reduction_bitrate_kbps: 64,
    size_reduction_sample_rate_hz: 32000,
    size_reduction_channels: 1,
    ffmpeg_path: "/opt/homebrew/bin/ffmpeg",
    deep_filter_post_filter: true,
    dpdfnet_attn_limit_db: 12,
    denoise_algorithm: DenoiseAlgorithm.Standard,
    pitch_hum_mode: PitchHumMode.Direct,
  },
  version: "",
  addon_dir: "",
  log_file_path: "",
  diagnostics: {
    addon_id: "",
    collection_available: false,
    release_info: {
      commit_hash: "",
      commit_message: "",
    },
    runtime: {
      phase: Phase.Missing,
      runtime_manifest_id: "",
      platform: "",
      runtime_root: "",
      progress: 0,
      message: "",
      error: "",
    },
  },
  triggers: {
    note_types: [],
  },
  locale: "en",
  direction: Direction.LTR,
  messages: {},
};

export function initialSettingsState(): InitialState {
  return globalThis.__INITIAL_STATE__ ?? FALLBACK_INITIAL_STATE;
}

export function cloneConfig(config: Config): Config {
  return structuredClone(config);
}

export function saveConfigPayload(config: Config): Config {
  return { ...config, enabled: true, audio_trigger_rules: config.audio_trigger_rules ?? [] };
}

export function messageFromError(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
