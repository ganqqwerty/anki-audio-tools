import { t } from "./i18n.js";
import { DeclickAlgorithm, type Config } from "./types.js";

export type DeclickValues = Pick<Config, "declick_algorithm" | "declick_sensitivity" | "declick_strength" | "declick_max_click_ms">;

export const DEFAULT_DECLICK: Readonly<DeclickValues> = {
  declick_algorithm: DeclickAlgorithm.Speech,
  declick_sensitivity: 50,
  declick_strength: 100,
  declick_max_click_ms: 5,
};

export const SPEECH_PRESETS = {
  gentle: { ...DEFAULT_DECLICK, declick_sensitivity: 30, declick_strength: 65, declick_max_click_ms: 2 },
  dialogue: DEFAULT_DECLICK,
  strong: { ...DEFAULT_DECLICK, declick_sensitivity: 80 },
};

export const DECLICK_ENGINES = [
  DeclickAlgorithm.Speech, DeclickAlgorithm.Decrackle, DeclickAlgorithm.Declicker, DeclickAlgorithm.Izotope,
];

export function declickEngineLabel(engine: DeclickAlgorithm): string {
  return {
    speech: t("declick.engine.speech"),
    decrackle: "Airwindows DeCrackle",
    declicker: "Paradigm E Declicker",
    izotope: "iZotope RX Mouth De-click",
  }[engine];
}

function percentage(value: number | undefined, fallback: number): number {
  return typeof value === "number" && Number.isFinite(value)
    ? Math.max(0, Math.min(100, Math.trunc(value))) : fallback;
}

/** Copy only de-click parameters from the shared operation or settings object. */
export function declickValues(values: Partial<DeclickValues> = {}): DeclickValues {
  const algorithm = values.declick_algorithm;
  const duration = values.declick_max_click_ms;
  return {
    declick_algorithm: algorithm && DECLICK_ENGINES.includes(algorithm) ? algorithm : DEFAULT_DECLICK.declick_algorithm,
    declick_sensitivity: percentage(values.declick_sensitivity, DEFAULT_DECLICK.declick_sensitivity),
    declick_strength: percentage(values.declick_strength, DEFAULT_DECLICK.declick_strength),
    declick_max_click_ms: typeof duration === "number" && Number.isFinite(duration)
      ? Math.max(0.1, Math.min(5, duration)) : DEFAULT_DECLICK.declick_max_click_ms,
  };
}
