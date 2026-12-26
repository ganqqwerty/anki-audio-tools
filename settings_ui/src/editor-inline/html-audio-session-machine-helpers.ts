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
  const status = playbackFailureStatus(state, reason, mediaErrorCode, mediaResponseStatus);
  return {
    state: {
      kind: "failed",
      ord: state.ord,
      source: state.source,
      cursorMs,
      reason,
      mediaErrorCode,
      mediaResponseStatus,
      recovery: status.recovery ? "available" : "none",
    },
    effects: [
      { type: "ClearProgressFrame" },
      { type: "ClearMetadataTimer" },
      { type: "PauseAudio" },
      { type: "PublishPlaybackState", status: "stopped", cursorMs },
      status,
      {
        type: "LogPlaybackTelemetry",
        event: "playback.html_failed",
        data: {
          mediaErrorCode,
          mediaResponseStatus,
          reason,
          recoveryOffered: status.recovery !== undefined,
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

function playbackFailureStatus(
  state: Exclude<HtmlAudioSessionState, { kind: "empty" | "failed" }>,
  reason: HtmlAudioFailureReason,
  mediaErrorCode: number | null,
  mediaResponseStatus: number | null,
): Extract<HtmlAudioSessionEffect, { type: "ShowPlaybackStatus" | "ShowPostEditPlaybackWarning" }> {
  const request = pendingPlaybackRequest(state);
  const postEdit = request?.source === "post_edit";
  const passive = request === null && (reason === "audio_error" || reason === "metadata_timeout")
    ? { preserveStableError: true }
    : {};
  if (reason === "audio_error" && (mediaResponseStatus === 404 || mediaResponseStatus === 410)) {
    return {
      type: "ShowPlaybackStatus",
      kind: "error",
      ...passive,
      statusCode: "AQE-MEDIA-002",
      statusKey: "editor.status.referenced_audio_missing",
    };
  }
  if (reason === "audio_play_blocked") {
    return postEdit
      ? { type: "ShowPostEditPlaybackWarning", statusKey: "editor.status.browser_autoplay_blocked" }
      : { type: "ShowPlaybackStatus", statusKey: "editor.status.browser_playback_blocked" };
  }
  const mediaPresent = mediaResponseStatus !== null && mediaResponseStatus >= 200 && mediaResponseStatus < 300;
  if (state.source.kind === "source" && reason === "audio_error" && mediaPresent
    && (mediaErrorCode === 3 || mediaErrorCode === 4)) {
    const formatError = {
      statusCode: "AQE-PLAYBACK-002",
      ...conversionFor(state.ord, state.source.sourceFilename),
    };
    if (postEdit) {
      return {
        type: "ShowPostEditPlaybackWarning",
        statusKey: "editor.status.browser_audio_format_unsupported_after_edit",
        ...formatError,
      };
    }
    return {
      type: "ShowPlaybackStatus",
      kind: "error",
      statusKey: "editor.status.browser_audio_format_unsupported",
      ...passive,
      ...formatError,
    };
  }
  return {
    type: postEdit ? "ShowPostEditPlaybackWarning" : "ShowPlaybackStatus",
    statusKey: "editor.status.browser_audio_unavailable",
    ...passive,
  };
}

function conversionFor(fieldOrd: number, sourceFilename: string) {
  if (/\.mp3(?:[\s.]*)$/i.test(sourceFilename)) return {};
  return { recovery: { fieldOrd, kind: "convert_to_mp3" as const, sourceFilename } };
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
