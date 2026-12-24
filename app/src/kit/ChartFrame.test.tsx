import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, test } from "vitest";
import { ChartFrame } from "./ChartFrame";
import { Value } from "./Provenance";
import type { Analysis, Chart } from "./types";

// Every /analysis golden the core writes, read as they are.
const goldens = import.meta.glob("../contracts/analysis.*.json", { eager: true, import: "default" }) as Record<string, Analysis>;

afterEach(cleanup);

/** A small view in the contract's shapes: a dated series with mixed sources, a marker, and grouped buckets. */
const fixture: Analysis = {
  schema: "powerhouse.analysis/1",
  view: "me",
  as_of: "2026-12-01T14:42:00+00:00",
  sources: {
    journal: { label: "your journal", feed: "calls", as_of: "2026-12-01T14:00:00+00:00", age: "42m", state: "ok", since: null, licence: { personal_ok: true, no_train: false, purge_on_cancel: false }, expires: null, note: null },
    fmp_eod: { label: "FMP", feed: "end-of-day bars", as_of: "2026-11-30", age: "17h", state: "ok", since: null, licence: { personal_ok: true, no_train: true, purge_on_cancel: true }, expires: null, note: null },
  },
  charts: [
    {
      id: "me.calibration",
      title: "Stated vs actual",
      headline: "Calls at 70% held 66% of the time",
      kind: "reliability",
      state: "ok",
      n: 479,
      series: [
        { id: "buckets", label: "Posture calls held", mark: "point", unit: "pct", precision: 0, src: "journal", x: [60, 70, 80], v: [61, 66, null], n: [118, 212, 9], flag: [0, 0, 3] },
        { id: "close", label: "Close", mark: "line", unit: "price", precision: 2, src: "fmp_eod", t: ["2026-11-26", "2026-11-28"], v: [139.4, 140.6], srcs: ["fmp_eod", "journal"], asof: null },
      ],
      markers: [{ t: "2026-11-28", kind: "journal", label: "plan written, version 2", src: "journal", asof: "2026-11-28T13:30:00+00:00", ref: "J-1", symbols: [] }],
    },
  ],
};

const rowsOf = (table: HTMLElement) =>
  within(table)
    .getAllByRole("row")
    .slice(1)
    .map((r) => within(r).getAllByRole("cell").map((c) => c.textContent));

function asTable(a: Analysis, chart: Chart) {
  render(
    <ChartFrame analysis={a} chart={chart}>
      <svg />
    </ChartFrame>,
  );
  fireEvent.click(screen.getByRole("button", { name: /^Show as table/ }));
  return screen.getByRole("table");
}

test("the table has Source and Age for every row, and nothing can hide them", () => {
  const table = asTable(fixture, fixture.charts![0]);
  const head = within(table).getAllByRole("columnheader").map((h) => h.textContent);
  expect(head).toEqual(["When", "Series", "Value", "Source", "Age"]);
  const rows = rowsOf(table);
  expect(rows).toHaveLength(6); // 3 buckets, 2 closes, 1 marker
  for (const [, , , source, age] of rows) {
    expect(source).toBeTruthy();
    expect(age).toBeTruthy();
  }
  // The only controls are the toggle and Explain: no column picker, no checkbox.
  expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(["Show as chart", "Explain this chart"]);
  expect(screen.queryByRole("checkbox")).toBeNull();
});

test("each point has its own source and age; a group under n 30 shows no value", () => {
  const rows = rowsOf(asTable(fixture, fixture.charts![0]));
  expect(rows[0]).toEqual(["60", "Posture calls held", "61% · n 118", "your journal", "42m"]);
  expect(rows[2][2]).toBe("hidden · n 9");
  expect(rows[3]).toEqual(["Thu 26 Nov", "Close", "139.40", "FMP", "17h"]);
  expect(rows[4].slice(3)).toEqual(["your journal", "42m"]); // srcs names this point's source
  expect(rows[5]).toEqual(["Sat 28 Nov", "journal", "plan written, version 2", "your journal", "3d"]);
});

test("Explain this chart says AI off, and the caption names each source with its newest value's age", () => {
  const { container } = render(
    <ChartFrame analysis={fixture} chart={fixture.charts![0]}>
      <svg />
    </ChartFrame>,
  );
  expect(screen.getByRole("button", { name: "Explain this chart" }).hasAttribute("disabled")).toBe(true);
  expect(screen.getByText("AI off")).toBeTruthy();
  expect(container.querySelector(".kit-headline")!.textContent).toBe("Calls at 70% held 66% of the time");
  expect(container.querySelector(".kit-sources")!.textContent).toBe("your journal ◔ 3dFMP ◔ 17h");
});

test("holding Alt (Option) shows provenance on every value; Alt-up is swallowed", () => {
  render(<Value text="60%" src="your journal" age="1h" />);
  expect(screen.getByText("60%").textContent).toBe("60%, your journal, 1 hour old"); // read as one
  fireEvent.keyDown(window, { key: "Alt" });
  expect(document.documentElement.classList.contains("prov")).toBe(true);
  expect(fireEvent.keyUp(window, { key: "Alt", cancelable: true })).toBe(false); // default prevented
  expect(document.documentElement.classList.contains("prov")).toBe(false);
});

describe.each(Object.keys(goldens))("%s", (path) => {
  const a = goldens[path];

  test("every value it shows has a source and an age", () => {
    expect(a.schema).toBe("powerhouse.analysis/1");
    for (const chart of a.charts ?? []) {
      for (const s of chart.series) for (const k of s.srcs ?? [s.src]) expect(a.sources[k], `${chart.id} ${k}`).toBeTruthy();
      for (const m of chart.markers ?? []) expect(a.sources[m.src], `${chart.id} ${m.src}`).toBeTruthy();
      if (chart.state === "empty" || chart.state === "hidden") continue; // shows its state text, no values
      for (const [when, , value, source, age] of rowsOf(asTable(a, chart))) {
        expect(value, when!).toBeTruthy();
        expect(source, when!).toBeTruthy();
        expect(age, when!).toMatch(/^\d+[smhd]$|^[a-z]/);
      }
      cleanup();
    }
  }, 20_000); // the market view's tables run to a thousand rows
});
