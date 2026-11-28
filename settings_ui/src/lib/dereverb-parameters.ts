import { DereverbAlgorithm } from "./types.js";

export interface DereverbValues {
  dereverb_algorithm: DereverbAlgorithm;
  dereverb_mix: number;
  dereverb_taps: number;
  dereverb_delay: number;
  dereverb_iterations: number;
  dereverb_cathar_strength: number;
}

export const DEFAULT_DEREVERB: Readonly<DereverbValues> = {
  dereverb_algorithm: DereverbAlgorithm.NaraWpe,
  dereverb_mix: 0.5,
  dereverb_taps: 10,
  dereverb_delay: 3,
  dereverb_iterations: 3,
  dereverb_cathar_strength: 1,
};

function bounded(value: unknown, fallback: number, min: number, max: number): number {
  return typeof value === "number" && Number.isFinite(value) ? Math.max(min, Math.min(max, value)) : fallback;
}

export function dereverbValues(values: Partial<DereverbValues> = {}): DereverbValues {
  return {
    dereverb_algorithm: Object.values(DereverbAlgorithm).includes(values.dereverb_algorithm as DereverbAlgorithm)
      ? values.dereverb_algorithm! : DEFAULT_DEREVERB.dereverb_algorithm,
    dereverb_mix: bounded(values.dereverb_mix, .5, 0, 1),
    dereverb_taps: Math.trunc(bounded(values.dereverb_taps, 10, 2, 30)),
    dereverb_delay: Math.trunc(bounded(values.dereverb_delay, 3, 1, 10)),
    dereverb_iterations: Math.trunc(bounded(values.dereverb_iterations, 3, 1, 10)),
    dereverb_cathar_strength: bounded(values.dereverb_cathar_strength, 1, 0, 5),
  };
}

export function dereverbEngineLabel(engine: DereverbAlgorithm): string {
  return { nara_wpe: "NARA-WPE", cathar: "Cathar", localvqe: "LocalVQE" }[engine];
}
