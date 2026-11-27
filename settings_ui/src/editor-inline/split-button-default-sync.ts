import type { FieldSplitButtonState } from "./types.js";

type EditedKey = {
  [K in keyof FieldSplitButtonState]: FieldSplitButtonState[K] extends boolean ? K : never;
}[keyof FieldSplitButtonState];
type NumberKey = {
  [K in keyof FieldSplitButtonState]: FieldSplitButtonState[K] extends number ? K : never;
}[keyof FieldSplitButtonState];

/** Repair a missing numeric setting before projecting the field controls. */
export function repairNumericDefault(
  state: FieldSplitButtonState,
  key: NumberKey,
  defaultKey: NumberKey,
  value: number,
  editedKey: EditedKey,
): void {
  if (Number.isFinite(state[key])) return;
  state[key] = value;
  state[defaultKey] = value;
  state[editedKey] = false;
}

/** Follow saved defaults only while the field has no local edit. */
export function syncUneditedDefault<K extends keyof FieldSplitButtonState>(
  state: FieldSplitButtonState,
  key: K,
  defaultKey: K,
  value: FieldSplitButtonState[K],
  editedKey: EditedKey,
): void {
  if (state[editedKey] || state[defaultKey] === value) return;
  state[defaultKey] = value;
  state[key] = value;
}

/** Apply a promoted default, preserving local edits in other fields. */
export function promoteDefault<K extends keyof FieldSplitButtonState>(
  state: FieldSplitButtonState,
  key: K,
  defaultKey: K,
  editedKey: EditedKey,
  value: FieldSplitButtonState[K],
  forceCurrentField: boolean,
): void {
  state[defaultKey] = value;
  if (forceCurrentField || !state[editedKey]) state[key] = value;
  if (forceCurrentField) state[editedKey] = false;
}
