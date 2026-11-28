import { dereverbValues, type DereverbValues } from "../lib/dereverb-parameters.js";
import type { FieldSplitButtonState } from "./types.js";

export function syncDereverbDefaults(state: FieldSplitButtonState, defaults: DereverbValues): void {
  if (!state.dereverbEdited) state.dereverb = { ...defaults };
  state.defaultDereverb = defaults;
}

export function promoteDereverbDefaults(
  state: FieldSplitButtonState,
  values: DereverbValues | undefined,
  forceCurrentField: boolean,
): void {
  if (values === undefined) return;
  state.defaultDereverb = dereverbValues(values);
  if (forceCurrentField || !state.dereverbEdited) state.dereverb = { ...state.defaultDereverb };
  if (forceCurrentField) state.dereverbEdited = false;
}
