import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import regular from "./contracts/today.regular.json";
import { riskRead, riskSave } from "./core";
import { look, LOOKS } from "./look";
import { Shell } from "./Shell";
import type { TodayModel } from "./useToday";

vi.mock("./core", () => ({
  serviceStale: () => Promise.resolve(false),
  coreGet: vi.fn(() => new Promise(() => {})),
  opendStatus: () => new Promise(() => {}),
  onOpendProgress: () => Promise.resolve(() => {}),
  riskRead: vi.fn(),
  riskSave: vi.fn(),
}));

const base = regular as unknown as TodayModel;
/** The core's words for a plan no size can be worked out for yet. */
const model = {
  ...base,
  needs_you: [{ id: "gate:P-1", glyph: "✕", text: "NVDA · P-1 · sizing gate · set 1R in Settings · +2 more", source: "rule check", age: "20s", row: "J-2", ack: false }],
} as unknown as TodayModel;
const ACCOUNT = "Account size, in US dollars";
const RISK = "Risk per idea, in percent";
const field = (label: string) => screen.getByLabelText(label) as HTMLInputElement;
const type = (label: string, value: string) => fireEvent.change(field(label), { target: { value } });
const press = (name: string) => fireEvent.click([...document.querySelectorAll("button")].find((b) => b.textContent === name)!);

beforeEach(() => {
  vi.mocked(riskRead).mockReset().mockResolvedValue({});
  vi.mocked(riskSave).mockReset().mockResolvedValue();
});
afterEach(() => {
  cleanup();
  look.set("approach");
});

describe.each(LOOKS.map((l) => l.id))("%s", (id) => {
  beforeEach(() => look.set(id));

  test("a plan held back for want of 1R opens Settings, where nothing is filled in or suggested", async () => {
    render(<Shell model={model} />);
    press("Open Settings");
    await waitFor(() => field(ACCOUNT));
    for (const l of [ACCOUNT, RISK]) {
      expect(field(l).value).toBe("");
      expect(field(l).getAttribute("placeholder")).toBeNull();
    }
    type(ACCOUNT, "10,000");
    type(RISK, "0.5%");
    expect(screen.getByText("1R is $50.00: what one idea loses if it exits at its stop")).toBeTruthy();
    press("Save settings");
    expect(riskSave).toHaveBeenCalledWith(10000, 0.5);
    await waitFor(() => expect(screen.getByText("Saved. Your rules check your plans again within a minute.")).toBeTruthy());
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

test("⌘, opens it with what the file says; a wrong number is not saved and says why", async () => {
  vi.mocked(riskRead).mockResolvedValue({ account: "10000.00", percent: "1.0" });
  render(<Shell model={base} />);
  fireEvent.keyDown(window, { key: ",", metaKey: true });
  await waitFor(() => expect(field(ACCOUNT).value).toBe("10000.00"));
  expect(field(RISK).value).toBe("1.0");
  type(ACCOUNT, "0");
  type(RISK, "0,5"); // a comma is no decimal point: 5% would be ten times the risk
  press("Save settings");
  expect(screen.getByText("Type your account size, a number above 0.")).toBeTruthy();
  expect(screen.getByText("Type a percent above 0, up to 100, like 0.5.")).toBeTruthy();
  expect(riskSave).not.toHaveBeenCalled();
});

test("a refusal keeps what was typed; an unreadable file says so and offers no form", async () => {
  vi.mocked(riskSave).mockRejectedValue("this user may not change rules.yaml yet");
  const { unmount } = render(<Shell model={base} />);
  press("Settings");
  await waitFor(() => field(ACCOUNT));
  type(ACCOUNT, "5000");
  type(RISK, "1");
  press("Save settings");
  await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("Not saved: this user may not change rules.yaml yet"));
  expect(field(ACCOUNT).value).toBe("5000");
  unmount();

  vi.mocked(riskRead).mockRejectedValue("rules.yaml has a mistake on line 2");
  render(<Shell model={base} />);
  press("Settings");
  await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("Not opened: rules.yaml has a mistake on line 2."));
  expect(screen.queryByLabelText(ACCOUNT)).toBeNull();
});
