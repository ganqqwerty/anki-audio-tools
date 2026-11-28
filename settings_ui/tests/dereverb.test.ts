import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/svelte";
import DereverbFields from "./fixtures/DereverbFieldsHarness.svelte";
import { DEFAULT_DEREVERB, dereverbValues } from "../src/lib/dereverb-parameters.js";
import { DereverbAlgorithm, BatchOperationName } from "../src/lib/types.js";
import { buildSplitCommandPayload, buildSplitDefaultSaveRequest, getSplitButtonState, promoteSplitDefaultsForField } from "../src/editor-inline/split-button-state.js";
import { FALLBACK_BATCH_INITIAL_STATE, initialFormState, batchStartRequest, selectedOperation } from "../src/batch/batch-state.js";

describe("speech de-reverb", () => {
  beforeEach(() => {
    delete window.__AQE_EDITOR_CONFIG__;
    delete window.__aqeSplitButtonStates;
  });

  it("uses natural defaults and rejects non-finite settings", () => {
    expect(dereverbValues()).toEqual(DEFAULT_DEREVERB);
    expect(dereverbValues({ dereverb_mix: NaN, dereverb_taps: 900 }).dereverb_mix).toBe(.5);
    expect(dereverbValues({ dereverb_taps: 900 }).dereverb_taps).toBe(30);
    expect(dereverbValues({ dereverb_mix: 0 }).dereverb_mix).toBe(0);
  });

  it("promotes one field without overwriting another field's local choice", () => {
    const first = getSplitButtonState(0);
    const second = getSplitButtonState(1);
    first.dereverb = dereverbValues({ dereverb_algorithm: DereverbAlgorithm.Cathar, dereverb_mix: .25 });
    first.dereverbEdited = true;
    second.dereverb = dereverbValues({ dereverb_algorithm: DereverbAlgorithm.Localvqe });
    second.dereverbEdited = true;
    getSplitButtonState(2);
    const saved = buildSplitDefaultSaveRequest("aqe:dereverb", 0);
    promoteSplitDefaultsForField(0, saved.defaults);
    expect(getSplitButtonState(1).dereverb.dereverb_algorithm).toBe(DereverbAlgorithm.Localvqe);
    expect(getSplitButtonState(2).dereverb).toEqual(first.dereverb);
    expect(first.dereverbEdited).toBe(false);
    expect(buildSplitCommandPayload("aqe:dereverb", 0).overrides?.dereverb).toEqual(saved.defaults.dereverb);
  });

  it("sends the same parameters through batch and editor", () => {
    const state = FALLBACK_BATCH_INITIAL_STATE;
    const form = initialFormState(state);
    form.operation = BatchOperationName.Dereverb;
    form.sourceField = "Front";
    form.dereverb = dereverbValues({ dereverb_algorithm: DereverbAlgorithm.Cathar, dereverb_cathar_strength: 2 });
    const field = getSplitButtonState(0);
    field.dereverb = form.dereverb;
    field.dereverbEdited = true;
    expect(batchStartRequest(form, selectedOperation(state, form.operation)).parameters)
      .toEqual(buildSplitCommandPayload("aqe:dereverb", 0).overrides?.dereverb);
  });

  it("shows only controls supported by the selected engine", async () => {
    const onChange = vi.fn();
    const view = render(DereverbFields, { values: dereverbValues(), onChange, testPrefix: "test-dereverb" });
    expect(screen.getByTestId("test-dereverb-dereverb_taps")).toBeTruthy();
    await fireEvent.change(screen.getByTestId("test-dereverb-engine"), { target: { value: "cathar" } });
    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ dereverb_algorithm: "cathar" }));
    await view.rerender({ values: dereverbValues({ dereverb_algorithm: DereverbAlgorithm.Cathar }), onChange, testPrefix: "test-dereverb" });
    expect(screen.queryByTestId("test-dereverb-dereverb_taps")).toBeNull();
    expect(screen.getByTestId("test-dereverb-strength")).toBeTruthy();
  });
});
