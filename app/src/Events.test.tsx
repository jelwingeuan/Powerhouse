import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { coreGet } from "./core";
import { Events, factsOf, reportDay } from "./Events";
import { needOf } from "./today/words";
import type { TodayModel } from "./useToday";
import marketCold from "./contracts/analysis.market.cold.json";
import marketQuiet from "./contracts/analysis.market.quiet.json";
import market from "./contracts/analysis.market.regular.json";
import quiet from "./contracts/today.quiet.json";
import regular from "./contracts/today.regular.json";

vi.mock("./core", () => ({ coreGet: vi.fn() }));
const model = regular as unknown as TodayModel;
beforeEach(() => void vi.mocked(coreGet).mockReset().mockResolvedValue(market));
afterEach(cleanup);

const heads = () => screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);

const row = (day: string, name: string) => [...screen.getByRole("region", { name: day }).querySelectorAll("li")].find((l) => l.querySelector("b")?.textContent === name)!;

test("today's events and your names' earnings dates, by day, each with where it's from", async () => {
  const onPlan = vi.fn();
  render(<Events model={{ ...model, events: [{ at: "14:00", text: "Fed minutes" }] }} onPlan={onPlan} />);
  expect(await screen.findByText("4 earnings dates ahead, 2 on your plans.")).toBeTruthy();
  expect(coreGet).toHaveBeenCalledWith("/analysis/market");
  expect(heads()).toEqual(["Tue 1 DecToday", "Wed 2 DecTomorrow", "Thu 3 Dec", "Thu 10 Dec", "Where the dates come from"]);
  expect(screen.getByRole("region", { name: "Tue 1 Dec" }).textContent).toContain("14:00Fed minutes");
  expect(row("Wed 2 Dec", "CRWD").textContent).toBe("EarningsCRWD After the closeFinnhub 9h");
  const held = row("Thu 3 Dec", "TSLA");
  expect(held.textContent).toContain("TSLA Holds your plan P-14 back");
  expect(held.querySelector(".src")!.textContent).toContain("rule check 30m");
  fireEvent.click(held.querySelector("button")!);
  expect(onPlan).toHaveBeenCalledWith("P-14", expect.any(Boolean));
  expect(row("Thu 10 Dec", "NVDA").textContent).toContain("After the close, on your plan P-0301");
  fireEvent.click(screen.getByRole("button", { name: "Open plan P-0301, NVDA" }));
  expect(onPlan).toHaveBeenCalledWith("P-0301", expect.any(Boolean));
  expect(row("Thu 10 Dec", "NVDA").dataset.ref).toMatch(/^tape:finnhub/); // its record opens in the inspector
  expect(screen.getByText("Analysis and education, not financial advice.")).toBeTruthy();
});

test("a date in both the calendar and a rule check is one row", async () => {
  const m = structuredClone(market);
  const chart = m.charts.find((c) => c.id === "market.events")!;
  Object.assign(chart.markers![1], { label: "TSLA earnings, before the open", symbols: ["TSLA"] });
  vi.mocked(coreGet).mockResolvedValue(m);
  render(<Events model={model} onPlan={() => {}} />);
  expect(await screen.findByText("3 earnings dates ahead, 2 on your plans.")).toBeTruthy();
  expect(screen.getByRole("region", { name: "Thu 3 Dec" }).querySelectorAll("li")).toHaveLength(1);
  expect(row("Thu 3 Dec", "TSLA").textContent).toContain("Before the open, holds your plan P-14 back");
});

test("nothing ahead: it says so only once the calendar was read, and what to do", async () => {
  vi.mocked(coreGet).mockResolvedValue(marketQuiet);
  render(<Events model={quiet as unknown as TodayModel} onPlan={() => {}} />);
  expect(screen.getByText("Reading the earnings dates…")).toBeTruthy();
  expect(document.body.textContent).not.toMatch(/No earnings/);
  expect(await screen.findByText("No earnings dates for your names in the next 2 weeks.")).toBeTruthy();
  expect(heads()).toEqual(["Where the dates come from"]);
  expect(document.body.textContent).toContain("check those dates yourself");
  cleanup();
  vi.mocked(coreGet).mockResolvedValue(marketCold);
  render(<Events model={quiet as unknown as TodayModel} onPlan={() => {}} />);
  expect(await screen.findByText("Earnings dates come once moomoo OpenD is signed in.")).toBeTruthy();
  cleanup();
  vi.mocked(coreGet).mockRejectedValue("core not reachable");
  render(<Events model={quiet as unknown as TodayModel} onPlan={() => {}} />);
  expect(await screen.findByText(/^Earnings dates not read: core not reachable\./)).toBeTruthy();
});

test("an old calendar and one that isn't in yet are said beside the count", () => {
  const said = "Stale · calendar from Fri 27 Nov · 3 earnings dates in the next 2 weeks, 1 touching your plans · HK dates aren't in yet";
  expect(factsOf(said, true)).toBe("Stale, calendar from Fri 27 Nov. HK dates aren't in yet.");
  expect(factsOf(null, false)).toBe("");
});

test("a report's day is the next one with that date, over a new year too; one that is over, and other gates, have none", () => {
  const gate = (what: string) => needOf({ id: "gate:P-14", glyph: "!", text: `TSLA · P-14 · earnings gate · ${what}`, source: "rule check", age: "1m", row: "rules", ack: false } as TodayModel["needs_you"][number]);
  const day = (iso: string) => Date.parse(iso) / 1000;
  expect(reportDay(gate("reports Thu 03 Dec · 2 trading days"), day("2026-12-01"))).toBe(day("2026-12-03"));
  expect(reportDay(gate("reports Thu 03 Dec · 0 trading days"), day("2026-12-03"))).toBe(day("2026-12-03"));
  expect(reportDay(gate("reports Thu 03 Dec · 0 trading days"), day("2026-12-04"))).toBeNull(); // not next year's
  expect(reportDay(gate("reports Thu 31 Dec · 0 trading days"), day("2027-01-01"))).toBeNull();
  expect(reportDay(gate("reports Tue 05 Jan · 3 trading days"), day("2026-12-30"))).toBe(day("2027-01-05"));
  expect(reportDay(gate("no price"), day("2026-12-01"))).toBeNull();
});

test("two plans held by one report are two rows and one date, whichever of its gates each failed first", async () => {
  const m = structuredClone(model);
  const held = m.needs_you.find((n) => n.id === "gate:P-14")!;
  const earnings = "earnings gate · reports Thu 03 Dec · 2 trading days";
  m.needs_you.push({ ...held, id: "gate:P-15", text: "TSLA · P-15 · sizing gate · set 1R in Settings · +1 more", failed: ["sizing gate · set 1R in Settings", earnings] });
  render(<Events model={m} onPlan={() => {}} />);
  expect(await screen.findByText("4 earnings dates ahead, 2 on your plans.")).toBeTruthy();
  const rows = [...screen.getByRole("region", { name: "Thu 3 Dec" }).querySelectorAll("li > p")].map((p) => p.textContent!).filter((t) => t.startsWith("TSLA"));
  expect(rows).toEqual(["TSLA Holds your plan P-14 back", "TSLA Holds your plan P-15 back"]);
  expect(screen.getByRole("button", { name: "Open plan P-15, TSLA" })).toBeTruthy(); // not Settings, which can't lift it
});
