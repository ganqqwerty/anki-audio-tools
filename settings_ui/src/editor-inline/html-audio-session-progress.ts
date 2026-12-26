import type { HtmlAudioSessionEvent, HtmlAudioSessionState, HtmlAudioStartRequest } from "./html-audio-session-types.js";

type ActiveHtmlAudioSessionState = Extract<HtmlAudioSessionState, { kind: "starting" | "playing" }>;
type BoundaryReachedEvent = Extract<HtmlAudioSessionEvent, { type: "BoundaryReached" }>;

export interface HtmlAudioProgressDecisionInput {
  audioProgressMs: number;
  cursorMs: number;
  endMs: number;
  graphDurationMs: number;
  state: ActiveHtmlAudioSessionState;
}

export type HtmlAudioProgressDecision =
  | { kind: "learner_progress"; progressMs: number; learnerCursorMs: number }
  | { kind: "source_progress"; progressMs: number }
  | { kind: "boundary"; progressMs: number; event: BoundaryReachedEvent };

export function htmlAudioProgressDecision(input: HtmlAudioProgressDecisionInput): HtmlAudioProgressDecision {
  // Media time can stop during startup or buffering while animation frames continue.
  const progressMs = Math.min(input.endMs, Math.max(input.cursorMs, input.audioProgressMs));
  if (input.state.source.kind === "learner_recording") {
    return {
      kind: "learner_progress",
      learnerCursorMs: input.state.source.startCursorMs + progressMs,
      progressMs,
    };
  }
  if (input.audioProgressMs < htmlAudioBoundaryMsForRequest(
    input.state.request,
    input.graphDurationMs,
    input.endMs,
  )) {
    return { kind: "source_progress", progressMs };
  }
  return {
    kind: "boundary",
    progressMs,
    event: boundaryReachedEvent(
      input.state.request,
      input.endMs,
    ),
  };
}

export function htmlAudioBoundaryMsForRequest(
  request: HtmlAudioStartRequest,
  graphDurationMs: number,
  endMs: number,
): number {
  if (
    request.cursorMs <= 0 &&
    request.loop &&
    (request.regionMode === "full" || (graphDurationMs > 0 && request.endMs >= Math.max(0, graphDurationMs - 20)))
  ) {
    return Math.max(0, endMs - 40);
  }
  return endMs;
}

function boundaryReachedEvent(
  request: HtmlAudioStartRequest,
  endMs: number,
): BoundaryReachedEvent {
  return {
    cursorMs: endMs,
    resetCursorMs: request.cursorMs,
    type: "BoundaryReached",
  };
}
