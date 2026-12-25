import { fireEvent, render, screen } from "@testing-library/svelte";
import { expect, it, vi } from "vitest";
import BatchApp from "../src/batch/BatchApp.svelte";
import { FALLBACK_BATCH_INITIAL_STATE } from "../src/batch/batch-state.js";

async function openPicker(groups: { notetype_name: string; fields: string[] }[]) {
  window.__AQE_BATCH_INITIAL_STATE__ = {
    ...FALLBACK_BATCH_INITIAL_STATE,
    note_count: 2,
    field_groups: [{ notetype_name: "Basic", fields: ["Audio", "Text"] }],
    normalization_fields: groups,
  };
  render(BatchApp);
  await fireEvent.change(screen.getByLabelText("Operation"), { target: { value: "normalize_volume" } });
}

it("selects all marked fields and sends only the checked note type and field pairs", async () => {
  await openPicker([
    { notetype_name: "Basic", fields: ["Audio", "Examples"] },
    { notetype_name: "Other", fields: ["Audio"] },
  ]);
  expect(screen.queryByLabelText("Source field")).toBeNull();
  expect(screen.queryByLabelText("Text")).toBeNull();
  expect(screen.getAllByRole("checkbox", { checked: true })).toHaveLength(3);
  const start = screen.getByTestId("batch-start");
  await fireEvent.click(screen.getByText("Clear all"));
  expect(start).toBeDisabled();
  await fireEvent.click(screen.getByText("Select all"));
  expect(start).toBeEnabled();
  await fireEvent.click(screen.getAllByLabelText("Audio")[0]!);
  await fireEvent.change(screen.getByLabelText("Operation"), { target: { value: "volume_up" } });
  expect(screen.getByLabelText("Source field")).toBeVisible();
  await fireEvent.change(screen.getByLabelText("Operation"), { target: { value: "normalize_volume" } });
  await fireEvent.click(start);
  const mock = vi.mocked(globalThis.pycmd!);
  const command = mock.mock.calls.find(([value]) => value.includes('"batch.start"'))![0];
  expect(JSON.parse(command.slice("bridge:".length)).payload.field_selections).toEqual([
    { notetype_name: "Basic", fields: ["Examples"] },
    { notetype_name: "Other", fields: ["Audio"] },
  ]);
});

it("disables Start when the selected notes have no sound markers", async () => {
  await openPicker([]);
  expect(screen.getByText("No sound markers found in the selected notes.")).toBeVisible();
  expect(screen.getByTestId("batch-start")).toBeDisabled();
});
