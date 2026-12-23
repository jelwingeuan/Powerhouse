import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { answerEod, coreGet, recordFill, recordSkip, stampCopy } from "./core";
import { Journal } from "./Journal";
import { Plan } from "./PlanDetail";
import { fillTime, number, SkipSheet, TookItSheet } from "./Sheets";
import { Today } from "./Today";
import type { Analysis } from "./kit/types";
import type { TodayModel } from "./useToday";
import regular from "./contracts/today.regular.json";
import quietJson from "./contracts/today.quiet.json";
import eodJson from "./contracts/today.eod.json";
import planGolden from "./contracts/analysis.plan.cold.json";

vi.mock("./core", () => ({ serviceStale: () => Promise.resolve(false),
  ack: vi.fn(),
  coreGet: vi.fn(() => new Promise(() => {})),
  stampCopy: vi.fn(),
  recordFill: vi.fn(),
  recordSkip: vi.fn(),
  answerEod: vi.fn(),
}));

const BANNED = /buy|sell|trade|send|execute|place/i;
const model = regular as unknown as TodayModel;
const quiet = quietJson as unknown as TodayModel;
const eodGolden = eodJson as unknown as TodayModel;

/** The core's end-of-day row (entries.sheet_row), as /today carries it from 16:15. */
const eodRow: TodayModel["needs_you"][number] = {
  id: "eod:2026-12-08",
  glyph: "!",
  text: "End of day · Tue 8 Dec · did you enter NVDA? · then 3 questions",
  source: "your journal",
  age: "2m",
  row: "16:15 sheet",
  ack: false,
  sheet: {
    day: "2026-12-08",
    due: "2026-12-08T21:15:00+00:00",
    plans: [{ plan_id: "P-0142", symbol: "NVDA", copied: "2026-12-08T15:42:00+00:00", copied_at: "10:42" }],
    entered: [
      { value: "as_planned", label: "As planned" },
      { value: "changed", label: "Changed" },
      { value: "no", label: "No" },
    ],
    questions: [
      { id: "what", text: "What did you do?" },
      { id: "why", text: "Why?" },
      { id: "feel", text: "How did you feel?" },
    ],
    moods: ["Calm", "Focused", "Rushed", "FOMO", "Frustrated", "Tilted"].map((l) => ({ value: l.toLowerCase(), label: l })),
    answered: [],
  },
};

/** Everything a sheet says, to sighted users and to screen readers. */
const said = (root: Element) =>
  [root.textContent, ...[...root.querySelectorAll("[aria-label],[placeholder]")].flatMap((e) => [e.getAttribute("aria-label"), e.getAttribute("placeholder")])].join("\n");
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

beforeEach(() => {
  for (const f of [stampCopy, recordFill, recordSkip, answerEod]) vi.mocked(f).mockReset().mockResolvedValue(undefined);
});
afterEach(cleanup);

describe("Took it", () => {
  const open = () => {
    const onDone = vi.fn();
    render(<TookItSheet plan="P-0142" symbol="NVDA" side="LONG" onClose={() => {}} onDone={onDone} />);
    return onDone;
  };

  test("says it records what you did in your own broker, with labelled fields and no banned word", () => {
    open();
    const dialog = screen.getByRole("dialog");
    expect(dialog.textContent).toContain("Record what you did in your own broker");
    for (const l of ["Quantity", "Price", "Time", "Fees (optional)", "Entry", "Exit"]) expect(screen.getByLabelText(l)).toBeTruthy();
    expect(said(dialog)).not.toMatch(BANNED);
  });

  test("nothing typed: each required field says what it needs, and nothing is journalled", async () => {
    open();
    fireEvent.click(screen.getByRole("button", { name: "Journal fill" }));
    expect(await screen.findByText("Type the quantity, a number above 0.")).toBeTruthy();
    expect(screen.getByText("Type the price, a number above 0.")).toBeTruthy();
    expect(screen.getByText("Type the time as 2026-12-08 10:42, not ahead of now.")).toBeTruthy();
    expect(screen.getByLabelText("Quantity").getAttribute("aria-invalid")).toBe("true");
    type("Quantity", "abc");
    type("Fees (optional)", "-1");
    fireEvent.click(screen.getByRole("button", { name: "Journal fill" }));
    expect(await screen.findByText("Fees are a number, 0 or more, or leave it empty.")).toBeTruthy();
    expect(recordFill).not.toHaveBeenCalled();
  });

  test("an exit fill goes to core_took_it as typed, with the plan's side and the time with its offset", async () => {
    const onDone = open();
    fireEvent.click(screen.getByLabelText("Exit"));
    type("Quantity", "1,200");
    type("Price", "146.5");
    type("Time", "2026-12-01 10:42");
    fireEvent.click(screen.getByRole("button", { name: "Journal fill" }));
    await waitFor(() => expect(onDone).toHaveBeenCalledWith("Exit fill journalled: 1200 at 146.5"));
    expect(recordFill).toHaveBeenCalledWith("P-0142", { kind: "exit", side: "LONG", qty: 1200, price: 146.5, ts: new Date(2026, 11, 1, 10, 42).toISOString(), fees: null });
  });

  test("Now fills the time only when pressed, and a refusal shows the core's reason and keeps the sheet", async () => {
    const onDone = open();
    expect((screen.getByLabelText("Time") as HTMLInputElement).value).toBe("");
    fireEvent.click(screen.getByRole("button", { name: "Now" }));
    expect((screen.getByLabelText("Time") as HTMLInputElement).value).toMatch(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/);
    type("Quantity", "10");
    type("Price", "141.2");
    type("Fees (optional)", "1.5");
    vi.mocked(recordFill).mockRejectedValueOnce("That exits more than was open at that time.");
    fireEvent.click(screen.getByRole("button", { name: "Journal fill" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("Not journalled: That exits more than was open at that time."));
    expect(vi.mocked(recordFill).mock.calls[0][1].fees).toBe(1.5);
    expect(onDone).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  test("a time is local, real and not ahead of now", () => {
    const now = new Date(2026, 11, 8, 12, 0);
    expect(fillTime("2026-12-08 10:42", now)).toBe(new Date(2026, 11, 8, 10, 42).toISOString());
    expect(fillTime("2026-12-08T09:05", now)).toBe(new Date(2026, 11, 8, 9, 5).toISOString());
    for (const bad of ["", "10:42", "2026-02-30 10:00", "2026-12-08 24:00", "2026-12-08 12:30"]) expect(fillTime(bad, now), bad).toBeNull();
  });
});

test("Skip journals an optional reason, empty as none, and says why when refused", async () => {
  const onDone = vi.fn();
  render(<SkipSheet plan="P-0142" symbol="NVDA" onClose={() => {}} onDone={onDone} />);
  expect(said(screen.getByRole("dialog"))).not.toMatch(BANNED);
  fireEvent.click(screen.getByRole("button", { name: "Journal skip" }));
  await waitFor(() => expect(onDone).toHaveBeenCalledWith("Skip journalled"));
  expect(recordSkip).toHaveBeenLastCalledWith("P-0142", null);
  vi.mocked(recordSkip).mockRejectedValueOnce("core not reachable");
  type("Why skip? (optional)", "  earnings too close  ");
  fireEvent.click(screen.getByRole("button", { name: "Journal skip" }));
  await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("Not journalled: core not reachable"));
  expect(recordSkip).toHaveBeenLastCalledWith("P-0142", "earnings too close");
});

describe("the end-of-day sheet", () => {
  test("appears only with the core's end-of-day row: none at 09:42 ET, one at 16:20 ET", () => {
    render(<Today model={quiet} />);
    expect(new Date(quiet.as_of).getUTCHours()).toBe(14); // 09:42 ET
    expect(screen.queryByRole("button", { name: "Answer…" })).toBeNull();
    cleanup();
    render(<Today model={eodGolden} />);
    expect(eodGolden.as_of).toBe("2026-12-01T21:20:00+00:00"); // 16:20 ET
    const answer = screen.getByRole("button", { name: "Answer…" });
    expect(document.getElementById(answer.getAttribute("aria-describedby")!)!.textContent).toBe(eodGolden.needs_you[0].text);
    fireEvent.click(answer);
    expect(screen.getByRole("radiogroup", { name: "You copied NVDA plan text at 10:42 ET. Did you enter it?" })).toBeTruthy();
    cleanup();
    render(<Today model={model} />); // yesterday's sheet stays until answered; the other rows as before
    expect(screen.getAllByRole("button", { name: "Answer…" })).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: "Acknowledge" })).toHaveLength(model.needs_you.filter((n) => n.ack).length);
  });

  test("one tap per copied plan, then the three questions and the mood chips; the answers go to core_eod", async () => {
    render(<Today model={{ ...model, needs_you: [eodRow] }} />);
    fireEvent.click(screen.getByRole("button", { name: "Answer…" }));
    const dialog = screen.getByRole("dialog");
    expect(said(dialog)).not.toMatch(BANNED);
    const entered = screen.getByRole("radiogroup", { name: "You copied NVDA plan text at 10:42 ET. Did you enter it?" });
    expect(within(entered).getAllByRole("radio").map((r) => r.closest("label")!.textContent)).toEqual(["As planned", "Changed", "No"]);
    const moods = screen.getByRole("radiogroup", { name: "3/3 How did you feel?" });
    expect(within(moods).getAllByRole("radio")).toHaveLength(6);
    expect(screen.getByLabelText("1/3 What did you do?")).toBeTruthy();
    expect(screen.getByLabelText("2/3 Why?")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Journal answers" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Answer at least one question.");
    expect(answerEod).not.toHaveBeenCalled();

    fireEvent.click(within(entered).getByLabelText("No"));
    fireEvent.click(within(moods).getByLabelText("FOMO"));
    type("2/3 Why?", "the gap");
    fireEvent.click(screen.getByRole("button", { name: "Journal answers" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toBe("Answers journalled"));
    expect(answerEod).toHaveBeenCalledWith({ day: "2026-12-08", entered: [["P-0142", "no"]], what: null, why: "the gap", feel: "fomo" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  test("questions answered already are left out, and a refusal says why", async () => {
    const row = { ...eodRow, sheet: { ...eodRow.sheet!, plans: [], answered: ["what", "feel"] } };
    render(<Today model={{ ...model, needs_you: [row] }} />);
    fireEvent.click(screen.getByRole("button", { name: "Answer…" }));
    expect(screen.queryByLabelText("1/3 What did you do?")).toBeNull();
    expect(screen.queryByRole("radiogroup")).toBeNull();
    type("2/3 Why?", "late");
    vi.mocked(answerEod).mockRejectedValueOnce("That sheet opens at 16:15 ET.");
    fireEvent.click(screen.getByRole("button", { name: "Journal answers" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("Not journalled: That sheet opens at 16:15 ET."));
  });
});

describe("Plan detail's actions", () => {
  const a = planGolden as unknown as Analysis;
  const writeText = vi.fn();
  beforeEach(() => {
    writeText.mockReset().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
  });

  test("Copy Plan Text ⌘C · Edit… · Took it… · Skip…, in that order", () => {
    render(<Plan a={a} row={null} />);
    const row = document.querySelector(".plan-actions")!;
    expect([...row.querySelectorAll("button")].map((b) => b.textContent)).toEqual(["Copy Plan Text ⌘C", "Edit…", "Took it…", "Skip…"]);
    expect(said(row)).not.toMatch(BANNED);
  });

  test("Copy puts the plan text on the clipboard and stamps the plan; ⌘C does the same", async () => {
    render(<Plan a={a} row={null} />);
    const text = document.querySelector("pre.plantext")!.textContent;
    fireEvent.click(screen.getByRole("button", { name: /^Copy Plan Text/ }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toMatch(/^copied \d{2}:\d{2}$/));
    expect(writeText).toHaveBeenCalledWith(text);
    expect(stampCopy).toHaveBeenCalledWith(a.plan!.id);
    await act(async () => void fireEvent.keyDown(window, { key: "c", metaKey: true }));
    expect(stampCopy).toHaveBeenCalledTimes(2);
  });

  test("a copy that isn't stamped, or isn't copied, says so", async () => {
    render(<Plan a={a} row={null} />);
    vi.mocked(stampCopy).mockRejectedValueOnce("core not reachable");
    fireEvent.click(screen.getByRole("button", { name: /^Copy Plan Text/ }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("Copied, but not stamped: core not reachable"));
    writeText.mockRejectedValueOnce("denied");
    fireEvent.click(screen.getByRole("button", { name: /^Copy Plan Text/ }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("Not copied: denied"));
    expect(stampCopy).toHaveBeenCalledTimes(1);
  });

  test("Took it… opens the fill sheet for this plan, and its result shows under the actions", async () => {
    render(<Plan a={a} row={null} />);
    fireEvent.click(screen.getByRole("button", { name: "Took it…" }));
    type("Quantity", "3");
    type("Price", "60000");
    type("Time", "2026-12-01 10:00");
    fireEvent.click(screen.getByRole("button", { name: "Journal fill" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toBe("Entry fill journalled: 3 at 60000"));
    expect(vi.mocked(recordFill).mock.calls[0][0]).toBe(a.plan!.id);
    expect(vi.mocked(recordFill).mock.calls[0][1].side).toBe(a.plan!.side);
  });
});

describe("the Journal place", () => {
  test("lists entries by day with source and age, each opening its record, all or one kind", async () => {
    vi.mocked(coreGet).mockResolvedValueOnce({
      entries: [
        { ref: "fill:12", kind: "fill", text: "NVDA · P-12 · entry 120 at 141.50 · fees 1.00", source: "you, in the app", age: "2h" },
        { ref: "eod:11", kind: "end of day", text: "Mon 7 Dec · Why? Slow · then fast", source: "you, via Telegram", age: "1d" },
        { ref: "event:3", kind: "skip", text: "MSFT · P-8 · skipped: earnings", source: "you, in the app", age: "3d" },
      ],
    });
    const { container } = render(<Journal asOf="2026-12-08T21:00:00+00:00" />);
    await waitFor(() => expect(container.querySelectorAll("li")).toHaveLength(3));
    expect(coreGet).toHaveBeenCalledWith("/journal");
    const first = container.querySelector("li")!;
    expect(first.getAttribute("data-ref")).toBe("fill:12");
    expect([...first.children].map((c) => c.textContent)).toEqual(["Fill", "NVDA", "Entry 120 at 141.50, fees 1.00", "P-12", "you, in the app 2h", "fill:12"]);
    expect([...container.querySelectorAll("li")][1].querySelector("p")!.textContent).toBe("Why? Slow · then fast"); // your own words, as typed
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["Last 24 hours", "1 day ago", "3 days ago"]);
    expect(said(container)).not.toMatch(BANNED);
    expect(screen.getByText("Analysis and education, not financial advice.")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Skip"));
    expect([...container.querySelectorAll("li")].map((l) => l.dataset.ref)).toEqual(["event:3"]);
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["3 days ago"]);
  });

  test("a failed read says why", async () => {
    vi.mocked(coreGet).mockRejectedValueOnce("not found");
    render(<Journal asOf="" />);
    expect(await screen.findByText("Journal not read: not found")).toBeTruthy();
  });
});

test("a comma groups thousands and never stands for a decimal point", () => {
  for (const [typed, want] of [["1,250.5", 1250.5], ["10,000", 10000], ["12000", 12000], [" .5 ", 0.5], ["0.25", 0.25]] as const) expect(number(typed)).toBe(want);
  for (const typed of ["0,5", "1,5", "0,25", "0,500", "1,00,0", "12,3456", "", " ", ".", "1.", "-1", "1e3"]) expect(number(typed)).toBeNaN();
});
