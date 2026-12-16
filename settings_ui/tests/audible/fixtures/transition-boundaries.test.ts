import { expect, it } from "vitest";
import { segmentSourcePositionTrace } from "../support/audio-segments.js";
import { resolveOptions } from "../support/audio-match-engine.js";
import type { SourcePositionTraceSample } from "./audio-oracle-types.js";

function trace(sourceTimeMs: number, confidence: number): SourcePositionTraceSample[] {
  return Array.from({ length: 18 }, (_, index) => ({
    captureTimeMs: index * 10,
    classification: index < 2 ? "silence" : index === 3 ? "unknown" : "content",
    source: "signal", sourceTimeMs: index === 2 ? sourceTimeMs : (index - 4) * 10 + 16,
    confidence: index === 2 ? confidence : 0.96,
    clipped: false, overlap: false, rms: 0.2, secondaryConfidence: 0,
    secondarySource: null, secondarySourceTimeMs: null,
  }));
}

it("separates an ambiguous onset from a genuine 10 ms burst", () => {
  const segments = (start: number, confidence: number) =>
    segmentSourcePositionTrace(trace(start, confidence), 180, resolveOptions({})).map(s => s.kind);
  expect(segments(38, 0.36)).toEqual(["silence", "transition", "transition", "content"]);
  expect(segments(38, 0.95)).toEqual(["silence", "content", "transition", "content"]);
  expect(segments(7000, 0.36)).toEqual(["silence", "content", "transition", "content"]);
});
