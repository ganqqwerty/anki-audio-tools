import { fireEvent, render, screen, within } from "@testing-library/svelte";
import { expect, it } from "vitest";
import defaults from "../../addon/anki_audio_quick_editor/config.json";
import App from "../src/App.svelte";
import { Operation, type Config } from "../src/lib/types.js";
import { FALLBACK_INITIAL_STATE } from "../src/settings/settings-state.js";
import { bridgePayload } from "./settings-app-helpers";

it("saves Dialogue as a preset step independently from the toolbar default", async () => {
  render(App);
  await fireEvent.click(screen.getByTestId("denoise-algorithm-voice_only"));
  await fireEvent.click(screen.getByTestId("settings-tab-presets"));
  await fireEvent.click(screen.getByTestId("preset-step-0-denoise-dialogue"));
  await fireEvent.click(screen.getByRole("button", { name: "Save" }));
  const saved = bridgePayload<Config>("settings.save");
  expect(saved.denoise_algorithm).toBe("voice_only");
  expect(saved.audio_processing_presets[0]?.steps[0]?.parameters).toEqual({ denoise_algorithm: "dialogue" });
});

it("saves measured normalization without carrying over manual gain", async () => {
  expect(FALLBACK_INITIAL_STATE.config.audio_processing_presets).toEqual(defaults.audio_processing_presets);
  render(App);
  await fireEvent.click(screen.getByTestId("settings-tab-presets"));
  const step = within(screen.getByTestId("preset-step-2"));
  const operation = step.getByRole("combobox");
  expect(operation).toHaveDisplayValue("Normalize volume");
  await fireEvent.change(operation, { target: { value: Operation.VolumeUp } });
  expect(step.getByRole("spinbutton")).toHaveValue(defaults.volume_step_db);
  await fireEvent.change(operation, { target: { value: Operation.NormalizeVolume } });
  expect(step.queryByRole("spinbutton")).toBeNull();
  await fireEvent.click(screen.getByRole("button", { name: "Save" }));
  const saved = bridgePayload<Config>("settings.save");
  expect(saved.audio_processing_presets).toEqual(defaults.audio_processing_presets);
  expect(saved.volume_step_db).toBe(defaults.volume_step_db);
});
