import {
  exhaustive,
  failedTransition,
  noChange,
  initialHtmlAudioSessionState,
  transitionSourceConfigured,
  transitionMetadataLoaded,
} from "./html-audio-session-machine-helpers.js";
import {
  transitionStartRequested,
  transitionPlayResolved,
  transitionPauseRequested,
  transitionResumeRequested,
  transitionStopRequested,
  transitionBoundaryReached,
} from "./html-audio-session-playback-transitions.js";
import type { HtmlAudioSessionEvent, HtmlAudioSessionState, HtmlAudioSessionTransition } from "./html-audio-session-types.js";

export type { HtmlAudioFailureReason, HtmlAudioSessionEffect, HtmlAudioSessionEvent, HtmlAudioSessionState, HtmlAudioSessionTransition, HtmlAudioSource, HtmlAudioStartRequest } from "./html-audio-session-types.js";

export { initialHtmlAudioSessionState } from "./html-audio-session-machine-helpers.js";

export function transitionHtmlAudioSession(
  state: HtmlAudioSessionState,
  event: HtmlAudioSessionEvent,
): HtmlAudioSessionTransition {
  switch (event.type) {
    case "SourceConfigured":
      return transitionSourceConfigured(state, event);
    case "MetadataLoaded":
      return transitionMetadataLoaded(state, event);
    case "StartRequested":
      return transitionStartRequested(state, event);
    case "PlayResolved":
      return transitionPlayResolved(state, event);
    case "PlayRejected":
      if (state.kind !== "starting" || state.source.sourceFilename !== event.sourceFilename) {
        return noChange(state);
      }
      return failedTransition(state, state.request.cursorMs, event.reason);
    case "SeekFailed":
      if (state.kind === "empty" || state.kind === "failed") {
        return noChange(state);
      }
      return failedTransition(state, event.cursorMs, event.reason);
    case "PauseRequested":
      return transitionPauseRequested(state, event);
    case "ResumeRequested": return transitionResumeRequested(state, event);
    case "StopRequested":
      return transitionStopRequested(state, event);
    case "BoundaryReached": return transitionBoundaryReached(state, event);
    case "AudioError":
      if (state.kind === "empty" || state.kind === "failed") return noChange(state);
      return failedTransition(
        state,
        event.cursorMs,
        event.reason,
        event.mediaErrorCode,
        event.mediaResponseStatus,
      );
    case "RuntimeDisposed":
      if (state.kind === "empty") return noChange(state);
      return {
        state: initialHtmlAudioSessionState(state.ord),
        effects: [
          { type: "ClearAudioSource" },
          { type: "ClearProgressFrame" },
          { type: "ClearMetadataTimer" },
          { type: "PublishPlaybackState", status: "stopped" },
        ],
      };
    case "SourceCleared":
      return {
        state: initialHtmlAudioSessionState(state.ord),
        effects: [
          { type: "ClearAudioSource" },
          { type: "ClearProgressFrame" },
          { type: "ClearMetadataTimer" },
          { type: "PublishPlaybackState", status: "stopped" },
        ],
      };
    case "MetadataTimeout":
      if (state.kind !== "loading") return noChange(state);
      return failedTransition(state, state.cursorMs, "metadata_timeout");
    case "RecoveryClaimed":
      if (state.kind !== "failed" || state.recovery !== "available") return noChange(state);
      return { state: { ...state, recovery: "claimed" }, effects: [] };
    default:
      return exhaustive(event);
  }
}
