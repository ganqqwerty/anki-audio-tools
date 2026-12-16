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

it("keeps an unrelated position or a confident burst at a loop boundary", () => {
  const middle = (position: number, confidence: number) => {
    const samples = trace(0, 1).map((sample, index) => ({
      ...sample, classification: "content" as const,
      sourceTimeMs: index === 9 ? position : index < 9 ? 4400 + index * 10 : 4000 + (index - 10) * 10,
      confidence: index === 9 ? confidence : 0.99,
    }));
    return segmentSourcePositionTrace(samples, 180, resolveOptions({}))[1]?.kind;
  };
  expect(middle(4440, 0.6)).toBe("transition");
  expect(middle(4440, 0.95)).toBe("content");
  expect(middle(7000, 0.6)).toBe("content");
});
