import { initialHtmlAudioSessionState, noChange, readyFromActive } from "./html-audio-session-machine-helpers.js";
import { htmlAudioLoopStartMs } from "./html-audio-session-request.js";
import type { HtmlAudioSessionEvent, HtmlAudioSessionState, HtmlAudioSessionTransition } from "./html-audio-session-types.js";

export function transitionStartRequested(
  state: HtmlAudioSessionState,
  event: Extract<HtmlAudioSessionEvent, { type: "StartRequested" }>,
): HtmlAudioSessionTransition {
  if (state.kind === "loading") {
    return {
      state: {
        ...state,
        pendingStart: event.request,
      },
      effects: [
        { type: "PublishPlaybackState", status: "stopped" },
        {
          type: "LogPlaybackTelemetry",
          event: "html_audio_start_deferred_until_metadata",
          data: { ord: state.ord, sourceKind: state.source.kind },
        },
      ],
    };
  }
  if (
    state.kind === "starting" ||
    state.kind === "playing" ||
    state.kind === "paused"
  ) {
    return {
      state: {
        kind: "starting",
        ord: state.ord,
        source: state.source,
        request: event.request,
        durationMs: state.durationMs,
      },
      effects: [
        { type: "ClearProgressFrame" },
        { type: "SeekAudio", cursorMs: event.request.cursorMs },
        { type: "PlayAudio" },
      ],
    };
  }
  if (state.kind !== "ready") {
    return noChange(state);
  }
  return {
    state: {
      kind: "starting",
      ord: state.ord,
      source: state.source,
      request: event.request,
      durationMs: state.durationMs,
    },
    effects: [
      ...(state.mediaExhausted ? [{ type: "ReloadAudioSource" } as const] : []),
      { type: "SeekAudio", cursorMs: event.request.cursorMs },
      { type: "PlayAudio" },
    ],
  };
}

export function transitionPlayResolved(
  state: HtmlAudioSessionState,
  event: Extract<HtmlAudioSessionEvent, { type: "PlayResolved" }>,
): HtmlAudioSessionTransition {
  if (state.kind !== "starting" || state.source.sourceFilename !== event.sourceFilename) {
    return noChange(state);
  }
  return {
    state: {
      kind: "playing",
      ord: state.ord,
      source: state.source,
      request: state.request,
      durationMs: state.durationMs,
      startedAtMs: event.nowMs,
    },
    effects: [
      { type: "StartProgressFrame", cursorMs: state.request.cursorMs, endMs: state.request.endMs },
      { type: "PublishPlaybackState", status: "playing" },
    ],
  };
}

export function transitionPauseRequested(
  state: HtmlAudioSessionState,
  event: Extract<HtmlAudioSessionEvent, { type: "PauseRequested" }>,
): HtmlAudioSessionTransition {
  if (state.kind === "loading") {
    return { state: initialHtmlAudioSessionState(state.ord), effects: [
      { type: "PauseAudio" }, { type: "ClearProgressFrame" }, { type: "ClearMetadataTimer" },
    ] };
  }
  if (state.kind === "ready") {
    return { state, effects: [{ type: "PauseAudio" }, { type: "ClearProgressFrame" }] };
  }
  if (state.kind !== "starting" && state.kind !== "playing") return noChange(state);
  return {
    state: {
      kind: "paused",
      ord: state.ord,
      source: state.source,
      request: state.request,
      durationMs: state.durationMs,
      pausedAtMs: event.cursorMs,
    },
    effects: [
      { type: "PauseAudio" },
      { type: "ClearProgressFrame" },
      { type: "PublishPlaybackState", status: "paused", cursorMs: event.cursorMs },
    ],
  };
}

export function transitionResumeRequested(
  state: HtmlAudioSessionState,
  _event: Extract<HtmlAudioSessionEvent, { type: "ResumeRequested" }>,
): HtmlAudioSessionTransition {
  if (state.kind !== "paused") return noChange(state);
  const resumeRequest = { ...state.request, cursorMs: state.pausedAtMs };
  return {
    state: {
      kind: "starting",
      ord: state.ord,
      source: state.source,
      request: resumeRequest,
      durationMs: state.durationMs,
    },
    effects: [
      { type: "SeekAudio", cursorMs: state.pausedAtMs },
      { type: "PlayAudio" },
    ],
  };
}

export function transitionStopRequested(
  state: HtmlAudioSessionState,
  event: Extract<HtmlAudioSessionEvent, { type: "StopRequested" }>,
): HtmlAudioSessionTransition {
  if (state.kind === "loading") {
    return { state: initialHtmlAudioSessionState(state.ord), effects: [
      { type: "PauseAudio" }, { type: "ClearProgressFrame" },
      { type: "ClearMetadataTimer" }, { type: "PublishPlaybackState", status: "stopped", cursorMs: event.cursorMs },
    ] };
  }
  if (state.kind === "ready") {
    return { state, effects: [
      { type: "PauseAudio" }, { type: "ClearProgressFrame" },
      { type: "PublishPlaybackState", status: "stopped", cursorMs: event.cursorMs },
    ] };
  }
  if (state.kind !== "starting" && state.kind !== "playing" && state.kind !== "paused") {
    return noChange(state);
  }
  return {
    state: readyFromActive(state, event.cursorMs),
    effects: [
      { type: "PauseAudio" },
      { type: "ClearProgressFrame" },
      { type: "PublishPlaybackState", status: "stopped", cursorMs: event.cursorMs },
    ],
  };
}

export function transitionBoundaryReached(
  state: HtmlAudioSessionState,
  event: Extract<HtmlAudioSessionEvent, { type: "BoundaryReached" }>,
): HtmlAudioSessionTransition {
  if (state.kind !== "starting" && state.kind !== "playing") return noChange(state);
  const resetCursorMs = event.resetCursorMs ?? htmlAudioLoopStartMs(state.request);
  const mediaExhausted = event.cursorMs >= state.durationMs;
  return {
    state: {
      ...readyFromActive(state, resetCursorMs),
      ...(mediaExhausted ? { mediaExhausted: true as const } : {}),
    },
    effects: [
      { type: "PauseAudio" },
      { type: "ClearProgressFrame" },
      { request: state.request, type: "ReportPassCompleted" },
      { cursorMs: resetCursorMs, type: "CompletePlayback" },
    ],
  };
}
