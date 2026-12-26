import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { dispatchHtmlAudioSessionEvent } from "../src/editor-inline/html-audio-session-controller.js";
import { disposeEditorRuntime, initializeEditorRuntime, scan } from "../src/editor-inline/runtime.js";
import { prepareHtmlAudio, renderFields } from "./editor-inline.integration.helpers.js";

describe("WebView play rejections", () => {
  beforeEach(() => {
    vi.spyOn(HTMLMediaElement.prototype, "load").mockImplementation(() => undefined);
    vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => undefined);
    renderFields();
    initializeEditorRuntime({ audioFieldIndices: [0] });
    scan({ audioFieldIndices: [0] });
    dispatchHtmlAudioSessionEvent(0, {
      cursorMs: 0, source: { kind: "source", sourceFilename: "test.wav" }, type: "SourceConfigured",
    });
  });

  afterEach(() => {
    disposeEditorRuntime();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("distinguishes playback blocked by the WebView from an unreadable file", async () => {
    const audio = prepareHtmlAudio();
    audio.play = vi.fn().mockRejectedValue(new DOMException("Denied", "NotAllowedError"));
    startPlayback();
    expect(audio.play).toHaveBeenCalledOnce();
    await vi.waitFor(() => expect(document.querySelector(".aqe-status")).toHaveTextContent(
      "Playback was blocked. Click Play to try again.",
    ));
    expect(document.querySelector(".aqe-error-recovery-action")).toBeNull();
  });

  it.each(["error first", "rejection first"])("retains a missing WAV diagnosis when play rejects (%s)", async (order) => {
    let resolveProbe: (value: { status: number }) => void = () => undefined;
    const fetch = vi.fn(() => new Promise((resolve) => { resolveProbe = resolve; }));
    vi.stubGlobal("fetch", fetch);
    const audio = prepareHtmlAudio();
    audio.play = vi.fn().mockRejectedValue(new DOMException("Missing", "NotSupportedError"));
    Object.defineProperty(audio, "error", { configurable: true, value: { code: 4 } });
    startPlayback();
    expect(audio.play).toHaveBeenCalledOnce();
    if (order === "rejection first") await Promise.resolve();
    audio.dispatchEvent(new Event("error"));
    await Promise.resolve();
    resolveProbe({ status: 404 });
    await vi.waitFor(() => expect(document.querySelector(".aqe-status")).toHaveTextContent("AQE-MEDIA-002"));
    expect(fetch).toHaveBeenCalledOnce();
    expect(document.querySelector(".aqe-error-recovery-action")).toBeNull();
  });

  function startPlayback() {
    dispatchHtmlAudioSessionEvent(0, {
      request: { cursorMs: 0, endMs: 1000, loop: false, ord: 0, regionMode: "full", source: "user" },
      type: "StartRequested",
    });
  }
});
