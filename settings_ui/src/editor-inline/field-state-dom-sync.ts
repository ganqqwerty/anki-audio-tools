import type { EditorFieldState } from "./field-state.js";
import { controlsForOrd, visualizerForOrd } from "./dom-selectors.js";

export function syncFieldStateToDom(ord: number, state: EditorFieldState): void {
  const visualizer = visualizerForOrd(ord);
  if (!visualizer) return;
  const controls = controlsForOrd(ord);
  if (controls) controls.dataset.aqeSourceFilename = state.sourceFilename;

  visualizer.dataset.graphActive = String(state.graph.active);
  visualizer.dataset.graphBusy = String(state.graph.busy);
  visualizer.dataset.hasTrack = String(state.graph.hasTrack);
  visualizer.dataset.durationMs = String(state.graph.durationMs);
  visualizer.dataset.sourceFilename = state.sourceFilename;
  visualizer.dataset.analyzerName = state.graph.analyzerName;
  visualizer.dataset.anchorMs = String(state.cursor.anchorMs);
  visualizer.dataset.cursorMs = String(state.cursor.ms);
  visualizer.dataset.progressMs = String(state.cursor.progressMs);
  visualizer.dataset.playbackState = state.playback.state;
  visualizer.dataset.playbackEngine = state.playback.engine;
  visualizer.dataset.playbackStartMs = String(state.playback.startMs);
  visualizer.dataset.playbackEndMs = String(state.playback.endMs);
  visualizer.dataset.playbackRegionMode = state.playback.regionMode;
  visualizer.dataset.resumeRequiresRestart = String(state.playback.resumeRequiresRestart);
  visualizer.dataset.repeatEnabled = String(state.playback.repeat);
  visualizer.dataset.progressClockMode = state.playback.clockMode;

  visualizer.dataset.selectionActive = String(state.selection.active);
  visualizer.dataset.selectionDraftActive = String(state.selection.draftActive);
  if (state.selection.startMs === null) {
    delete visualizer.dataset.selectionStartMs;
  } else {
    visualizer.dataset.selectionStartMs = String(state.selection.startMs);
  }
  if (state.selection.endMs === null) {
    delete visualizer.dataset.selectionEndMs;
  } else {
    visualizer.dataset.selectionEndMs = String(state.selection.endMs);
  }
  if (state.selection.draftStartMs === null) {
    delete visualizer.dataset.selectionDraftStartMs;
  } else {
    visualizer.dataset.selectionDraftStartMs = String(state.selection.draftStartMs);
  }
  if (state.selection.draftEndMs === null) {
    delete visualizer.dataset.selectionDraftEndMs;
  } else {
    visualizer.dataset.selectionDraftEndMs = String(state.selection.draftEndMs);
  }
}
