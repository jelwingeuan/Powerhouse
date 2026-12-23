import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { Events, reportDay } from "./Events";
import { needOf } from "./today/words";
import type { TodayModel } from "./useToday";
import quiet from "./contracts/today.quiet.json";
import regular from "./contracts/today.regular.json";

vi.mock("./core", () => ({}));
const model = regular as unknown as TodayModel;
afterEach(cleanup);

const heads = () => screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);

test("today's events and the reports that hold a plan back, by day, each with where it's from", () => {
  const onPlan = vi.fn();
  render(<Events model={{ ...model, events: [{ at: "14:00", text: "Fed minutes" }] }} onPlan={onPlan} />);
  expect(heads()).toEqual(["Tue 1 DecToday", "Thu 3 Dec", "Where the dates come from"]);
  expect(screen.getByRole("region", { name: "Tue 1 Dec" }).textContent).toContain("14:00Fed minutes");
  const row = screen.getByRole("region", { name: "Thu 3 Dec" });
  expect(row.textContent).toContain("TSLA Reports Thu 03 Dec, 2 trading days");
  expect(row.querySelector(".src")!.textContent).toContain("rule check 30m");
  fireEvent.click(screen.getByRole("button", { name: "Open plan" }));
  expect(onPlan).toHaveBeenCalledWith("P-14", expect.any(Boolean));
  expect(screen.getByText("Analysis and education, not financial advice.")).toBeTruthy();
});

test("nothing ahead: it says so, where a date would come from, and what to do", () => {
  render(<Events model={quiet as unknown as TodayModel} onPlan={() => {}} />);
  expect(screen.getByText("No event ahead that Powerhouse knows of.")).toBeTruthy();
  expect(heads()).toEqual(["Where the dates come from"]);
  expect(document.body.textContent).toContain("check those dates yourself");
});

test("a report's day is the next one with that date, over a new year too; other gates have none", () => {
  const gate = (what: string) => needOf({ id: "gate:P-14", glyph: "!", text: `TSLA · P-14 · earnings gate · ${what}`, source: "rule check", age: "1m", row: "rules", ack: false } as TodayModel["needs_you"][number]);
  const day = (iso: string) => Date.parse(iso) / 1000;
  expect(reportDay(gate("reports Thu 03 Dec · 2 trading days"), day("2026-12-01"))).toBe(day("2026-12-03"));
  expect(reportDay(gate("reports Tue 05 Jan · 3 trading days"), day("2026-12-30"))).toBe(day("2027-01-05"));
  expect(reportDay(gate("no price"), day("2026-12-01"))).toBeNull();
});
