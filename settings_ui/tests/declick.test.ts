import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/svelte";
import App from "../src/App.svelte";
import BatchApp from "../src/batch/BatchApp.svelte";
import { batchStartRequest, FALLBACK_BATCH_INITIAL_STATE, initialFormState, selectedOperation } from "../src/batch/batch-state.js";
import { disposeEditorRuntime, initializeEditorRuntime, scan } from "../src/editor-inline/runtime.js";
import { buildSplitCommandPayload, getSplitButtonState } from "../src/editor-inline/split-button-state.js";
import { DEFAULT_DECLICK, declickValues } from "../src/lib/declick-parameters.js";
import { AudioTriggerRuleOperation, BatchOperationName, DeclickAlgorithm, Operation, type Config, type BatchStartRequest } from "../src/lib/types.js";
import { parametersForOperation } from "../src/settings/preset-settings-helpers.js";
import { FALLBACK_INITIAL_STATE } from "../src/settings/settings-state.js";
import { parametersForTriggerOperation } from "../src/settings/trigger-settings-state.js";
import { consumePendingCommandPayload, muteConsole, renderTwoAudioFields } from "./editor-inline.integration.helpers.js";
import { bridgePayload, setInitialState } from "./settings-app-helpers.js";

describe("mouth de-click parameters", () => {
  it("validates the engine, integer percentages and duration without losing zero values", () => {
    expect(declickValues()).toEqual(DEFAULT_DECLICK);
    expect(declickValues({
      declick_algorithm: "unknown" as DeclickAlgorithm,
      declick_sensitivity: NaN,
      declick_strength: 101,
      declick_max_click_ms: Infinity,
    })).toEqual(DEFAULT_DECLICK);
    expect(declickValues({
      declick_sensitivity: -1,
      declick_strength: 0,
      declick_max_click_ms: 0,
    })).toEqual({ declick_algorithm: "speech", declick_sensitivity: 0, declick_strength: 0, declick_max_click_ms: 0.1 });
    expect(declickValues({ declick_sensitivity: 51.8, declick_max_click_ms: 20 }))
      .toMatchObject({ declick_sensitivity: 51, declick_max_click_ms: 5 });
  });

  it("shares saved defaults across presets, triggers and batch edits, preserving local overrides", () => {
    const saved = declickValues({ declick_algorithm: DeclickAlgorithm.Decrackle, declick_strength: 73 });
    const config = { ...FALLBACK_INITIAL_STATE.config, ...saved };
    expect(parametersForOperation(Operation.Declick, config)).toEqual(saved);
    const overrides = { declick_strength: 30 };
    const trigger = parametersForTriggerOperation(AudioTriggerRuleOperation.Declick, config, overrides);
    expect(trigger).toEqual({ ...saved, ...overrides });

    const state = { ...FALLBACK_BATCH_INITIAL_STATE, defaults: { ...FALLBACK_BATCH_INITIAL_STATE.defaults, ...saved } };
    const form = initialFormState(state);
    expect(form.declick).toEqual(saved);
    form.operation = BatchOperationName.Declick;
    form.sourceField = "Front";
    form.declick.declick_strength = 30;
    expect(batchStartRequest(form, selectedOperation(state, form.operation)).parameters).toEqual(trigger);
    expect(state.defaults.declick_strength).toBe(73);
  });
});

it("saves independent de-click settings for toolbar, preset and trigger", async () => {
  setInitialState();
  render(App);
  await fireEvent.click(screen.getByTestId("settings-declick-preset-strong"));
  await fireEvent.click(screen.getByTestId("settings-tab-presets"));
  await fireEvent.click(screen.getByTestId("preset-add"));
  const operation = within(screen.getByTestId("preset-step-0")).getByRole("combobox");
  await fireEvent.change(operation, { target: { value: Operation.Declick } });
  expect(screen.getByTestId("preset-step-0-declick-sensitivity")).toHaveValue("80");
  await fireEvent.change(screen.getByTestId("preset-step-0-declick-engine"), {
    target: { value: DeclickAlgorithm.Izotope },
  });
  await fireEvent.click(screen.getByTestId("settings-tab-triggers"));
  await fireEvent.click(screen.getByTestId("trigger-add"));
  await fireEvent.change(screen.getByTestId("trigger-operation"), {
    target: { value: AudioTriggerRuleOperation.Declick },
  });
  await fireEvent.click(screen.getByTestId("trigger-declick-preset-gentle"));
  await fireEvent.click(screen.getByRole("button", { name: "Save" }));

  const saved = bridgePayload<Config>("settings.save");
  expect(saved).toMatchObject({ declick_algorithm: "speech", declick_sensitivity: 80 });
  expect(saved.audio_processing_presets[0]?.steps[0]?.parameters)
    .toMatchObject({ declick_algorithm: "izotope", declick_sensitivity: 80 });
  expect(saved.audio_trigger_rules[0]?.parameters)
    .toMatchObject({ declick_algorithm: "speech", declick_sensitivity: 30 });
});

it("shows only the selected effect in batch and submits its settings", async () => {
  window.__AQE_BATCH_INITIAL_STATE__ = {
    ...FALLBACK_BATCH_INITIAL_STATE,
    note_count: 1,
    field_groups: [{ notetype_name: "Basic", fields: ["Audio"] }],
  };
  render(BatchApp);
  expect(screen.getByTestId("batch-dereverb")).toBeInTheDocument();
  await fireEvent.change(screen.getByTestId("batch-operation"), { target: { value: BatchOperationName.Declick } });
  expect(screen.queryByTestId("batch-dereverb")).toBeNull();
  await fireEvent.click(screen.getByTestId("batch-declick-preset-gentle"));
  await fireEvent.click(screen.getByTestId("batch-start"));
  expect(bridgePayload<BatchStartRequest>("batch.start")).toMatchObject({
    operation: "declick",
    source_field: "Audio",
    parameters: { declick_algorithm: "speech", declick_sensitivity: 30, declick_strength: 65, declick_max_click_ms: 2 },
  });
  expect(screen.getByTestId("batch-declick-engine")).toBeDisabled();
  delete window.__AQE_BATCH_INITIAL_STATE__;
});

describe("mouth de-click split button", () => {
  let restoreConsole: () => void;

  beforeEach(() => {
    delete window.__aqeSplitButtonStates;
    restoreConsole = muteConsole();
    renderTwoAudioFields();
    const config = {
      audioFieldIndices: [0, 1],
      splitButtonDefaults: {
        declick: declickValues({ declick_strength: 80 }),
        denoiseAlgorithm: "standard" as const,
        pauseAggressiveness: "normal" as const,
        repeatPauseSeconds: 0,
        speedStep: 1.5,
        volumeStepDb: 15,
      },
    };
    initializeEditorRuntime(config);
    scan(config);
  });

  afterEach(() => {
    disposeEditorRuntime();
    restoreConsole();
    vi.restoreAllMocks();
  });

  it("runs a speech preset from the menu and reuses it on the primary button after busy clears", async () => {
    await fireEvent.click(screen.getByTestId("aqe-split-0-declick-menu"));
    expect(screen.getByTestId("aqe-split-0-declick-strength")).toHaveValue("80");
    await fireEvent.click(screen.getByTestId("aqe-split-0-declick-preset-gentle"));
    expect(screen.getByTestId("aqe-split-0-declick-preset-gentle")).toHaveAttribute("aria-pressed", "true");
    await fireEvent.click(screen.getByTestId("aqe-split-0-declick-run"));
    const payload = consumePendingCommandPayload();
    expect(payload).toMatchObject({
      command: "aqe:declick",
      fieldOrd: 0,
      overrides: { declick: {
        declick_algorithm: "speech", declick_sensitivity: 30, declick_strength: 65, declick_max_click_ms: 2,
      } },
    });
    expect(screen.queryByTestId("aqe-split-0-declick-popover")).toBeNull();
    expect(buildSplitCommandPayload("aqe:declick", 1).overrides?.declick?.declick_strength).toBe(80);
    const primary = screen.getByTestId("aqe-button-0-declick");
    primary.click();
    expect(consumePendingCommandPayload()).toBeNull();
    window.__aqeSetBusy?.(0, false);
    primary.click();
    expect(consumePendingCommandPayload()?.overrides).toEqual(payload?.overrides);
  });

  it("keeps edits in other fields when saving new defaults and shows only supported RX controls", async () => {
    await fireEvent.click(screen.getByTestId("aqe-split-1-declick-menu"));
    await fireEvent.input(screen.getByTestId("aqe-split-1-declick-max-click-ms"), { target: { value: "3.4" } });
    await fireEvent.click(screen.getByTestId("aqe-split-0-declick-menu"));
    const engine = screen.getByTestId("aqe-split-0-declick-engine");
    await fireEvent.change(engine, { target: { value: "declicker" } });
    expect(screen.queryByTestId("aqe-split-0-declick-preset-dialogue")).toBeNull();
    await fireEvent.input(screen.getByTestId("aqe-split-0-declick-sensitivity"), { target: { value: "44" } });
    await fireEvent.change(engine, { target: { value: "izotope" } });
    expect(screen.queryByTestId("aqe-split-0-declick-max-click-ms")).toBeNull();
    expect(screen.getByTestId("aqe-split-0-declick-sensitivity")).toHaveValue("44");
    expect(screen.getByTestId("aqe-split-0-declick")).toHaveTextContent("VST3");
    await fireEvent.change(engine, { target: { value: "decrackle" } });
    expect(screen.getByTestId("aqe-split-0-declick-sensitivity")).toHaveValue("44");
    await fireEvent.click(screen.getByTestId("aqe-split-0-declick-save-default"));
    const saved = window.__aqePopPendingSplitDefaultSaveRequest?.();
    expect(saved?.defaults.declick).toEqual({
      declick_algorithm: "decrackle", declick_sensitivity: 44, declick_strength: 80, declick_max_click_ms: 5,
    });
    expect(getSplitButtonState(1).declick).toMatchObject({ declick_algorithm: "speech", declick_max_click_ms: 3.4 });
    expect(getSplitButtonState(2).declick).toEqual(saved?.defaults.declick);
  });
});
