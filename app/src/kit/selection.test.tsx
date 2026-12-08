import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { selection, useSelection } from "./selection";

afterEach(() => {
  cleanup();
  selection.clear();
});

function Reader({ name }: { name: string }) {
  const { cursor, range } = useSelection();
  return <p data-testid={name}>{`${cursor ?? "none"} ${range ? range.join("-") : "all"}`}</p>;
}

test("two subscribers see the same cursor and range", () => {
  render(
    <>
      <Reader name="a" />
      <Reader name="b" />
    </>,
  );
  act(() => selection.set({ cursor: 1764600000 }));
  act(() => selection.set({ range: [10, 20] }));
  expect(screen.getByTestId("a").textContent).toBe("1764600000 10-20");
  expect(screen.getByTestId("b").textContent).toBe("1764600000 10-20");
});

test("Esc clears the cursor, the range and the picked positions", () => {
  render(<Reader name="a" />);
  act(() => selection.set({ cursor: 5, range: [1, 9], ids: ["E-1"], label: "a bin", from: "me.r_hist" }));
  fireEvent.keyDown(window, { key: "Escape" });
  expect(screen.getByTestId("a").textContent).toBe("none all");
  expect(selection.get()).toEqual({ cursor: null, range: null, ids: null, label: null, from: null });
});
