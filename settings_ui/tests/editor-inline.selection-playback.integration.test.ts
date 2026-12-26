import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { disposeEditorRuntime, initializeEditorRuntime, scan } from "../src/editor-inline/runtime.js";
import {
  bridgeCommands,
  clearQueuedAnimationFrames,
  dispatchHandlePointer,
  dispatchGraphPointer,
  dragGraphSelection,
  dragSelectionHandle,
  graphClientX,
  mockAnimationFrames,
  muteConsole,
  prepareHtmlAudio,
  renderFields,
  selectionToolbarButton,
  setFullGraphViewport,
  setRepeatMode,
  setGraphBounds,
  track,
} from "./editor-inline.integration.helpers.js";

describe("editor inline selection playback integration", () => {

let restoreConsole: () => void;

beforeEach(() => {
  restoreConsole = muteConsole();
  renderFields();
});

afterEach(() => {
  disposeEditorRuntime();
  restoreConsole();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

  it("clamps cursor drags to the selected repeat region", async () => {
    initializeEditorRuntime({ audioFieldIndices: [0] });
    scan({ audioFieldIndices: [0] });
    await Promise.resolve();
    window.__aqeSetVisualizer?.(0, track, 100);
    const svg = document.querySelector<SVGSVGElement>('[data-testid="aqe-graph-svg-0"]')!;
    setGraphBounds(svg);
    setFullGraphViewport();
    dragGraphSelection(svg, 0.2, 0.6);
    await setRepeatMode(true);

    dispatchGraphPointer(svg, "pointerdown", graphClientX(svg, 0.5));
    dispatchGraphPointer(svg, "pointermove", graphClientX(svg, 0.9));
    dispatchGraphPointer(svg, "pointerup", graphClientX(svg, 0.9));

    expect(window.__aqeGraphStateForTest?.(0)).toMatchObject({
      cursorMs: 600,
      selectionStartMs: 200,
      selectionEndMs: 600,
      repeatEnabled: true,
    });
    expect(window.__aqeGetCursorIntent?.()).toMatchObject({
      cursorMs: 600,
      previousPlaybackState: "stopped",
      restartPlayback: false,
    });
  });

  it("marks paused cursor drags for playback restart", async () => {
    initializeEditorRuntime({ audioFieldIndices: [0] });
    scan({ audioFieldIndices: [0] });
    await Promise.resolve();
    window.__aqeSetVisualizer?.(0, track, 100);
    prepareHtmlAudio();
    document.querySelector<HTMLButtonElement>('[data-testid="aqe-button-0-play"]')!.click();
    await Promise.resolve();
    document.querySelector<HTMLButtonElement>('[data-testid="aqe-button-0-play"]')!.click();
    const svg = document.querySelector<SVGSVGElement>('[data-testid="aqe-graph-svg-0"]')!;
    setGraphBounds(svg);
    setFullGraphViewport();

    dispatchGraphPointer(svg, "pointerdown", graphClientX(svg, 0.4));
    dispatchGraphPointer(svg, "pointerup", graphClientX(svg, 0.4));

    expect(window.__aqeGraphStateForTest?.(0)).toMatchObject({
      cursorMs: 400,
      playbackState: "paused",
      resumeRequiresRestart: true,
    });
    expect(window.__aqeGetCursorIntent?.()).toMatchObject({
      cursorMs: 400,
      previousPlaybackState: "paused",
      restartPlayback: false,
    });
  });

  it("restarts from a playing cursor drag release and ignores stale playback frames", async () => {
    const frames = mockAnimationFrames();
    let now = 1000;
    vi.spyOn(performance, "now").mockImplementation(() => now);
    initializeEditorRuntime({ audioFieldIndices: [0] });
    scan({ audioFieldIndices: [0] });
    await Promise.resolve();
    window.__aqeSetVisualizer?.(0, track, 0);
    const svg = document.querySelector<SVGSVGElement>('[data-testid="aqe-graph-svg-0"]')!;
    setGraphBounds(svg);
    setFullGraphViewport();
    const audio = prepareHtmlAudio();

    document.querySelector<HTMLButtonElement>('[data-testid="aqe-button-0-play"]')!.click();
    await Promise.resolve();
    await Promise.resolve();
    audio.currentTime = 0.25;
    now = 1250;
    frames.shift()?.(now);
    expect(window.__aqeGraphStateForTest?.(0)?.progressMs).toBe(250);
    const staleFrame = frames.shift();

    dispatchGraphPointer(svg, "pointerdown", graphClientX(svg, 0.75));
    dispatchGraphPointer(svg, "pointermove", graphClientX(svg, 0.75));
    dispatchGraphPointer(svg, "pointerup", graphClientX(svg, 0.75));
    await Promise.resolve();
    await Promise.resolve();
    now = 1300;
    staleFrame?.(now);

    expect(window.__aqeGraphStateForTest?.(0)).toMatchObject({
      cursorMs: 750,
      playbackState: "playing",
      progressMs: 750,
    });

    now = 1350;
    frames.shift()?.(now);
    expect(window.__aqeGraphStateForTest?.(0)?.progressMs).toBe(750);

    audio.currentTime = 0.85;
    now = 1450;
    frames.shift()?.(now);
    expect(window.__aqeGraphStateForTest?.(0)).toMatchObject({
      cursorMs: 750,
      progressMs: 850,
    });
  });

  it("keeps selected repeat playback running across an HTML loop boundary", async () => {
    const frames = mockAnimationFrames();
    initializeEditorRuntime({ audioFieldIndices: [0] });
    scan({ audioFieldIndices: [0] });
    await Promise.resolve();
    window.__aqeSetVisualizer?.(0, track, 100);
    const svg = document.querySelector<SVGSVGElement>('[data-testid="aqe-graph-svg-0"]')!;
    setGraphBounds(svg);
    setFullGraphViewport();
    dragGraphSelection(svg, 0.25, 0.75);
    await setRepeatMode(true);
    clearQueuedAnimationFrames(frames);
    const audio = prepareHtmlAudio();

    document.querySelector<HTMLButtonElement>('[data-testid="aqe-button-0-play"]')!.click();
    await Promise.resolve();
    expect(audio.loop).toBe(false);
    audio.currentTime = 0.76;
    frames.shift()?.(performance.now() + 800);

    expect(window.__aqeGraphStateForTest?.(0)).toMatchObject({
      playbackState: "playing",
      playButtonLabel: "Pause",
      cursorMs: 250,
      playbackStartMs: 250,
      playbackEndMs: 750,
      playbackRegionMode: "selection",
    });
    expect(audio.loop).toBe(false);
    expect(bridgeCommands()).not.toContain("aqe:play-ended");
  });

  it("rearms an exhausted full-source decoder before browser EOF", async () => {
    const frames = mockAnimationFrames();
    initializeEditorRuntime({ audioFieldIndices: [0] });
    scan({ audioFieldIndices: [0] });
    await Promise.resolve();
    window.__aqeSetVisualizer?.(0, track, 0);
    const svg = document.querySelector<SVGSVGElement>('[data-testid="aqe-graph-svg-0"]')!;
    setGraphBounds(svg);
    setFullGraphViewport();
    await setRepeatMode(true);
    clearQueuedAnimationFrames(frames);
    const audio = prepareHtmlAudio();
    const load = vi.fn<() => void>(() => {
      audio.currentTime = 0;
      audio.dispatchEvent(new Event("loadedmetadata"));
    });
    Object.defineProperty(audio, "load", {
      configurable: true,
      value: load,
    });

    document.querySelector<HTMLButtonElement>('[data-testid="aqe-button-0-play"]')!.click();
    await Promise.resolve();
    await Promise.resolve();
    audio.currentTime = 1;
    frames.shift()?.(performance.now() + 970);

    expect(audio.loop).toBe(false);
    expect(load).toHaveBeenCalledTimes(1);
    expect(audio.play).toHaveBeenCalledTimes(2);
    expect(audio.currentTime).toBe(0);
    expect(window.__aqeGraphStateForTest?.(0)).toMatchObject({
      playbackState: "playing",
      cursorMs: 0,
      playbackStartMs: 0,
      playbackEndMs: 1000,
      repeatEnabled: true,
    });
    expect(bridgeCommands()).not.toContain("aqe:play-ended");
  });

  it("plays and pauses selected HTML playback from the floating toolbar", async () => {
    initializeEditorRuntime({ audioFieldIndices: [0] });
    scan({ audioFieldIndices: [0] });
    await Promise.resolve();
    window.__aqeSetVisualizer?.(0, track, 100);
    const svg = document.querySelector<SVGSVGElement>('[data-testid="aqe-graph-svg-0"]')!;
    setGraphBounds(svg);
    setFullGraphViewport();
    dragGraphSelection(svg, 0.2, 0.6);
    prepareHtmlAudio();

    selectionToolbarButton("play").click();
    await Promise.resolve();

    expect(window.__aqeGraphStateForTest?.(0)).toMatchObject({
      playbackState: "playing",
      playbackRegionMode: "selection",
      playbackStartMs: 200,
      playbackEndMs: 600,
      selectionToolbarPlayState: "pause",
      selectionToolbarPlayAriaLabel: "Pause\nPause selection",
    });

    selectionToolbarButton("play").click();
    await Promise.resolve();

    expect(window.__aqeGraphStateForTest?.(0)).toMatchObject({
      playbackState: "paused",
      selectionToolbarPlayState: "play",
      selectionToolbarPlayAriaLabel: "Play\nPlay selection",
    });
  });

  it("stops at the selected boundary after repeat is unchecked during playback", async () => {
    const frames = mockAnimationFrames();
    initializeEditorRuntime({ audioFieldIndices: [0] });
    scan({ audioFieldIndices: [0] });
    await Promise.resolve();
    window.__aqeSetVisualizer?.(0, track, 100);
    const svg = document.querySelector<SVGSVGElement>('[data-testid="aqe-graph-svg-0"]')!;
    setGraphBounds(svg);
    setFullGraphViewport();
    dragGraphSelection(svg, 0.25, 0.75);
    await setRepeatMode(true);
    clearQueuedAnimationFrames(frames);
    const audio = prepareHtmlAudio();

    document.querySelector<HTMLButtonElement>('[data-testid="aqe-button-0-play"]')!.click();
    await Promise.resolve();
    await setRepeatMode(false);
    audio.currentTime = 0.76;
    frames.shift()?.(performance.now() + 800);

    expect(window.__aqeGraphStateForTest?.(0)).toMatchObject({
      playbackState: "stopped",
      playButtonLabel: "Play",
      cursorMs: 250,
      repeatEnabled: false,
    });
    expect(bridgeCommands()).not.toContain("aqe:play-ended");
  });

  it("keeps stopped selections during processing and selects the full graph on successful redraw", async () => {
    initializeEditorRuntime({ audioFieldIndices: [0] });
    scan({ audioFieldIndices: [0] });
    await Promise.resolve();
    window.__aqeSetVisualizer?.(0, track, 100);
    const svg = document.querySelector<SVGSVGElement>('[data-testid="aqe-graph-svg-0"]')!;
    setGraphBounds(svg);
    setFullGraphViewport();
    dragGraphSelection(svg, 0.25, 0.75);
    await setRepeatMode(true);

    document.querySelector<HTMLButtonElement>('[data-testid="aqe-button-0-volume-up"]')!.click();

    expect(window.__aqeGraphStateForTest?.(0)).toMatchObject({
      allButtonsDisabled: true,
      playbackState: "stopped",
      selectionActive: true,
      repeatEnabled: true,
    });

    window.__aqeSetVisualizer?.(0, { ...track, sourceFilename: "processed.mp3" }, 0);

    expect(window.__aqeGraphStateForTest?.(0)).toMatchObject({
      sourceFilename: "processed.mp3",
      selectionActive: true,
      selectionStartMs: 0,
      selectionEndMs: 1000,
      repeatEnabled: true,
      playbackRegionMode: "selection",
      playbackStartMs: 0,
      playbackEndMs: 1000,
    });
  });

  it("freezes active selected playback during resize and restarts from the resized start", async () => {
    const frames = mockAnimationFrames();
    let now = 1000;
    vi.spyOn(performance, "now").mockImplementation(() => now);
    initializeEditorRuntime({ audioFieldIndices: [0] });
    scan({ audioFieldIndices: [0] });
    await Promise.resolve();
    window.__aqeSetVisualizer?.(0, track, 100);
    const svg = document.querySelector<SVGSVGElement>('[data-testid="aqe-graph-svg-0"]')!;
    setGraphBounds(svg);
    setFullGraphViewport();
    dragGraphSelection(svg, 0.25, 0.75);
    const audio = prepareHtmlAudio();

    document.querySelector<HTMLButtonElement>('[data-testid="aqe-button-0-play"]')!.click();
    await Promise.resolve();
    await Promise.resolve();
    audio.currentTime = 0.5;
    now = 1250;
    frames.shift()?.(now);
    const handle = document.querySelector('[data-testid="aqe-selection-resize-end-0"]')!;

    dispatchHandlePointer(handle, "pointerdown", graphClientX(svg, 0.75));
    dispatchHandlePointer(handle, "pointermove", graphClientX(svg, 0.9));

    expect(window.__aqeGraphStateForTest?.(0)).toMatchObject({
      playbackState: "stopped",
      cursorMs: 500,
      selectionDraftActive: true,
      selectionDraftStartMs: 250,
      selectionDraftEndMs: 900,
    });
    expect(audio.pause).toHaveBeenCalled();

    dispatchHandlePointer(handle, "pointerup", graphClientX(svg, 0.9));
    await Promise.resolve();

    expect(window.__aqeGraphStateForTest?.(0)).toMatchObject({
      playbackState: "playing",
      playButtonLabel: "Pause",
      cursorMs: 250,
      selectionStartMs: 250,
      selectionEndMs: 900,
      playbackStartMs: 250,
      playbackEndMs: 900,
      playbackRegionMode: "selection",
    });
    expect(audio.play).toHaveBeenCalledTimes(2);
  });

  it("cancels active resize playback at the interrupted progress", async () => {
    const frames = mockAnimationFrames();
    let now = 1000;
    vi.spyOn(performance, "now").mockImplementation(() => now);
    initializeEditorRuntime({ audioFieldIndices: [0] });
    scan({ audioFieldIndices: [0] });
    await Promise.resolve();
    window.__aqeSetVisualizer?.(0, track, 100);
    const svg = document.querySelector<SVGSVGElement>('[data-testid="aqe-graph-svg-0"]')!;
    setGraphBounds(svg);
    setFullGraphViewport();
    dragGraphSelection(svg, 0.25, 0.75);
    const audio = prepareHtmlAudio();

    document.querySelector<HTMLButtonElement>('[data-testid="aqe-button-0-play"]')!.click();
    await Promise.resolve();
    await Promise.resolve();
    audio.currentTime = 0.5;
    now = 1250;
    frames.shift()?.(now);
    const handle = document.querySelector('[data-testid="aqe-selection-resize-end-0"]')!;

    dispatchHandlePointer(handle, "pointerdown", graphClientX(svg, 0.75));
    dispatchHandlePointer(handle, "pointermove", graphClientX(svg, 0.9));
    window.dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, key: "Escape" }));
    await Promise.resolve();

    expect(window.__aqeGraphStateForTest?.(0)).toMatchObject({
      playbackState: "playing",
      playButtonLabel: "Pause",
      cursorMs: 500,
      selectionStartMs: 250,
      selectionEndMs: 750,
      selectionDraftActive: false,
      playbackStartMs: 500,
      playbackEndMs: 750,
      playbackRegionMode: "selection",
    });
    expect(audio.pause).toHaveBeenCalled();
    expect(audio.play).toHaveBeenCalledTimes(2);
  });

  it("keeps paused playback paused after resize and requires restart from resized start", async () => {
    initializeEditorRuntime({ audioFieldIndices: [0] });
    scan({ audioFieldIndices: [0] });
    await Promise.resolve();
    window.__aqeSetVisualizer?.(0, track, 100);
    const svg = document.querySelector<SVGSVGElement>('[data-testid="aqe-graph-svg-0"]')!;
    setGraphBounds(svg);
    setFullGraphViewport();
    dragGraphSelection(svg, 0.25, 0.75);
    const audio = prepareHtmlAudio();
    document.querySelector<HTMLButtonElement>('[data-testid="aqe-button-0-play"]')!.click();
    await Promise.resolve();
    audio.currentTime = 0.5;
    document.querySelector<HTMLButtonElement>('[data-testid="aqe-button-0-play"]')!.click();

    dragSelectionHandle(svg, "start", 0.1);

    expect(window.__aqeGraphStateForTest?.(0)).toMatchObject({
      playbackState: "paused",
      playButtonLabel: "Play",
      resumeRequiresRestart: true,
      selectionStartMs: 100,
      selectionEndMs: 750,
      playbackStartMs: 100,
      playbackEndMs: 750,
    });

    document.querySelector<HTMLButtonElement>('[data-testid="aqe-button-0-play"]')!.click();
    await Promise.resolve();

    expect(window.__aqeGraphStateForTest?.(0)).toMatchObject({
      playbackState: "playing",
      cursorMs: 100,
      playbackStartMs: 100,
      playbackEndMs: 750,
    });
    expect(audio.play).toHaveBeenCalledTimes(2);
  });

});
