import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  disposeEditorRuntime,
  initializeEditorRuntime,
  scan,
} from "../src/editor-inline/runtime.js";
import {
  bridgeCommands,
  muteConsole,
  peekPendingCommandPayload,
  renderFields,
  renderTwoAudioFields,
} from "./editor-inline.integration.helpers.js";

describe("editor inline Voice Only integration", () => {
  let restoreConsole: () => void;

  beforeEach(() => {
    restoreConsole = muteConsole();
    renderFields();
  });

  afterEach(() => {
    disposeEditorRuntime();
    restoreConsole();
    vi.restoreAllMocks();
  });

  it("dispatches Voice Only from the denoise split menu", async () => {
    initializeEditorRuntime({ audioFieldIndices: [0] });
    scan({ audioFieldIndices: [0] });

    document.querySelector<HTMLButtonElement>('[data-testid="aqe-split-0-denoise-standard-menu"]')!.click();
    await Promise.resolve();
    document.querySelector<HTMLButtonElement>('[data-testid="aqe-split-0-denoise-standard-preset-voice_only"]')!.click();
    await Promise.resolve();
    document.querySelector<HTMLButtonElement>('[data-testid="aqe-button-0-denoise-standard"]')!.click();

    expect(bridgeCommands()).toContain("aqe:command-payload");
    expect(peekPendingCommandPayload()).toMatchObject({
      command: "aqe:voice-only",
      fieldOrd: 0,
      overrides: {
        denoiseAlgorithm: "voice_only",
      },
    });
  });

  it("runs Dialogue only on the selected field and keeps Spleeter on the other field", async () => {
    renderTwoAudioFields();
    const config = {
      audioFieldIndices: [0, 1],
      splitButtonDefaults: {
        denoiseAlgorithm: "voice_only" as const,
        pauseAggressiveness: "normal" as const,
        repeatPauseSeconds: 0,
        speedStep: 1.5,
        volumeStepDb: 15,
      },
    };
    initializeEditorRuntime(config);
    scan(config);
    const button = (id: string) => document.querySelector<HTMLButtonElement>(`[data-testid="${id}"]`)!;
    button("aqe-split-1-denoise-standard-menu").click();
    await Promise.resolve();
    const dialogue = button("aqe-split-1-denoise-standard-preset-dialogue");
    expect(dialogue).toHaveTextContent("Dialogue");
    expect(dialogue.getAttribute("data-aqe-tooltip-content")).toContain("Bandit v2");
    expect(dialogue.getAttribute("data-aqe-tooltip-content")).toContain("81 MB");
    dialogue.click();
    await Promise.resolve();
    expect(dialogue).toHaveAttribute("aria-pressed", "true");
    expect(button("aqe-button-1-denoise-standard").getAttribute("data-aqe-tooltip-content")).toContain("Dialogue");
    expect(button("aqe-button-0-denoise-standard").getAttribute("data-aqe-tooltip-content")).toContain("Spleeter");
    button("aqe-split-1-denoise-standard-run").click();
    expect(peekPendingCommandPayload()).toMatchObject({
      command: "aqe:dialogue",
      fieldOrd: 1,
      overrides: { denoiseAlgorithm: "dialogue" },
    });
    expect(peekPendingCommandPayload()?.overrides).not.toHaveProperty("dpdfnetAttnLimitDb");
  });
});
