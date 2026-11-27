import type {
  HtmlAudioFailureReason,
  HtmlAudioSessionEffect,
  HtmlAudioSessionEvent,
  HtmlAudioSessionState,
  HtmlAudioSessionTransition,
} from "./html-audio-session-types.js";

export function failedTransition(
  state: Exclude<HtmlAudioSessionState, { kind: "empty" | "failed" }>,
  cursorMs: number,
  reason: HtmlAudioFailureReason,
  mediaErrorCode: number | null = null,
  mediaResponseStatus: number | null = null,
): HtmlAudioSessionTransition {
  return {
    state: {
      kind: "failed",
      ord: state.ord,
      source: state.source,
      cursorMs,
      reason,
      mediaErrorCode,
      mediaResponseStatus,
      recovery: playbackRecoveryFor(state, reason, mediaErrorCode, mediaResponseStatus)
        ? "available"
        : "none",
    },
    effects: [
      { type: "ClearProgressFrame" },
      { type: "ClearMetadataTimer" },
      { type: "PauseAudio" },
      { type: "PublishPlaybackState", status: "stopped", cursorMs },
      ...playbackFailureStatusEffects(state, reason, mediaErrorCode, mediaResponseStatus),
      {
        type: "LogPlaybackTelemetry",
        event: "playback.html_failed",
        data: {
          mediaErrorCode,
          mediaResponseStatus,
          reason,
          recoveryOffered: playbackRecoveryFor(state, reason, mediaErrorCode, mediaResponseStatus) !== undefined,
          sourceFilename: state.source.sourceFilename,
          sourceKind: state.source.kind,
        },
      },
    ],
  };
}

export function readyFromActive(
  state: Extract<HtmlAudioSessionState, { kind: "starting" | "playing" | "paused" }>,
  cursorMs: number,
): HtmlAudioSessionState {
  return {
    kind: "ready",
    ord: state.ord,
    source: state.source,
    durationMs: state.durationMs,
    cursorMs,
  };
}

export function noChange(state: HtmlAudioSessionState): HtmlAudioSessionTransition {
  return { state, effects: [] };
}

export function sourceReconfigurationEffects(state: HtmlAudioSessionState): HtmlAudioSessionEffect[] {
  switch (state.kind) {
    case "loading":
    case "starting":
    case "playing":
    case "paused":
      return [
        { type: "ClearProgressFrame" },
        { type: "ClearMetadataTimer" },
      ];
    case "empty":
    case "ready":
    case "failed":
      return [];
    default:
      return exhaustive(state);
  }
}

function playbackFailureStatusEffects(
  state: Exclude<HtmlAudioSessionState, { kind: "empty" | "failed" }>,
  reason: HtmlAudioFailureReason,
  mediaErrorCode: number | null,
  mediaResponseStatus: number | null,
): HtmlAudioSessionEffect[] {
  const request = pendingPlaybackRequest(state);
  const recovery = playbackRecoveryFor(state, reason, mediaErrorCode, mediaResponseStatus);
  const passiveFailure = request === null && (reason === "audio_error" || reason === "metadata_timeout")
    ? { preserveStableError: true }
    : {};
  if (reason === "audio_error" && mediaResponseIsMissing(mediaResponseStatus)) {
    return [{
      kind: "error",
      ...passiveFailure,
      statusCode: "AQE-MEDIA-002",
      statusKey: "editor.status.referenced_audio_missing",
      type: "ShowPlaybackStatus",
    }];
  }
  if (request?.source === "post_edit") {
    return [{
      ...(recovery ? { recovery, statusCode: "AQE-PLAYBACK-002" } : {}),
      statusKey: recovery
        ? "editor.status.browser_audio_format_unsupported_after_edit"
        : "editor.status.browser_audio_unavailable",
      type: "ShowPostEditPlaybackWarning",
    }];
  }
  if (state.source.kind === "source" && reason === "audio_error" && (mediaErrorCode === 3 || mediaErrorCode === 4)) {
    return [{
      kind: "error",
      ...passiveFailure,
      ...(recovery ? { recovery } : {}),
      statusCode: "AQE-PLAYBACK-002",
      statusKey: "editor.status.browser_audio_format_unsupported",
      type: "ShowPlaybackStatus",
    }];
  }
  return [{
    ...passiveFailure,
    statusKey: "editor.status.browser_audio_unavailable",
    type: "ShowPlaybackStatus",
  }];
}

function playbackRecoveryFor(
  state: Exclude<HtmlAudioSessionState, { kind: "empty" | "failed" }>,
  reason: HtmlAudioFailureReason,
  mediaErrorCode: number | null,
  mediaResponseStatus: number | null,
) {
  if (state.source.kind !== "source" || reason !== "audio_error") return undefined;
  if (mediaResponseIsMissing(mediaResponseStatus)) return undefined;
  if (mediaErrorCode !== 3 && mediaErrorCode !== 4) return undefined;
  if (/\.mp3(?:[\s.]*)$/i.test(state.source.sourceFilename)) return undefined;
  return {
    fieldOrd: state.ord,
    kind: "convert_to_mp3" as const,
    sourceFilename: state.source.sourceFilename,
  };
}

function mediaResponseIsMissing(status: number | null): boolean {
  return status === 404 || status === 410;
}

export function exhaustive(value: never): never {
  throw new Error(`Unhandled html audio session case: ${JSON.stringify(value)}`);
}

const METADATA_TIMEOUT_MS = 5000;

export function initialHtmlAudioSessionState(ord: number): HtmlAudioSessionState {
  return { kind: "empty", ord, cursorMs: 0 };
}

export function transitionSourceConfigured(
  state: HtmlAudioSessionState,
  event: Extract<HtmlAudioSessionEvent, { type: "SourceConfigured" }>,
): HtmlAudioSessionTransition {
  if (!event.replace && sameConfiguredSource(state, event.source)) return noChange(state);
  return {
    state: {
      kind: "loading",
      ord: state.ord,
      source: event.source,
      cursorMs: event.cursorMs,
      pendingStart: null,
    },
    effects: [
      ...sourceReconfigurationEffects(state),
      { type: "ConfigureAudioSource", sourceFilename: event.source.sourceFilename },
      { type: "StartMetadataTimer", timeoutMs: METADATA_TIMEOUT_MS },
      { type: "PublishPlaybackState", status: "stopped" },
    ],
  };
}

export function transitionMetadataLoaded(
  state: HtmlAudioSessionState,
  event: Extract<HtmlAudioSessionEvent, { type: "MetadataLoaded" }>,
): HtmlAudioSessionTransition {
  if (state.kind !== "loading") {
    return noChange(state);
  }
  if (state.pendingStart !== null) {
    return {
      state: {
        kind: "starting",
        ord: state.ord,
        source: state.source,
        request: state.pendingStart,
        durationMs: event.durationMs,
      },
      effects: [
        { type: "ClearMetadataTimer" },
        { type: "SeekAudio", cursorMs: state.pendingStart.cursorMs },
        { type: "PlayAudio" },
      ],
    };
  }
  return {
    state: {
      kind: "ready",
      ord: state.ord,
      source: state.source,
      durationMs: event.durationMs,
      cursorMs: state.cursorMs,
    },
    effects: [
      { type: "ClearMetadataTimer" },
      { type: "PublishPlaybackState", status: "stopped" },
    ],
  };
}

function sameConfiguredSource(
  state: HtmlAudioSessionState,
  source: Extract<HtmlAudioSessionEvent, { type: "SourceConfigured" }>["source"],
): boolean {
  if (state.kind === "empty" || state.kind === "failed") return false;
  if (state.source.kind !== source.kind) return false;
  if (state.source.sourceFilename !== source.sourceFilename) return false;
  return state.source.kind !== "learner_recording"
    || (source.kind === "learner_recording" && state.source.attemptId === source.attemptId);
}

function pendingPlaybackRequest(state: Exclude<HtmlAudioSessionState, { kind: "empty" | "failed" }>) {
  if ("request" in state) return state.request;
  if (state.kind === "loading") return state.pendingStart;
  return null;
}
