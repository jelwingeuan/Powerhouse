import { invoke } from "@tauri-apps/api/core";
import { expect, test, vi } from "vitest";
import { ack, answerEod, coreGet, rate, recordFill, recordSkip, safer, stampCopy } from "./core";

vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));

test("a row id becomes the outbox id, and Full Stop asks the core to go safer", async () => {
  await ack("alert:5");
  expect(invoke).toHaveBeenLastCalledWith("core_ack", { id: 5 });
  await safer("FULL_STOP");
  expect(invoke).toHaveBeenLastCalledWith("core_safer", { to: "FULL_STOP" });
});

test("an analysis view is read through the Rust side and parsed", async () => {
  vi.mocked(invoke).mockResolvedValueOnce('{"view":"posture"}');
  expect(await coreGet("/analysis/posture")).toEqual({ view: "posture" });
  expect(invoke).toHaveBeenLastCalledWith("core_get", { path: "/analysis/posture" });
});

test("the owner's writes go to their own commands with what was typed", async () => {
  await stampCopy("P-0142");
  expect(invoke).toHaveBeenLastCalledWith("core_copy", { plan: "P-0142" });
  const fill = { kind: "exit", side: "LONG", qty: 120, price: 146.5, ts: "2026-12-08T15:42:00.000Z", fees: null } as const;
  await recordFill("P-0142", fill);
  expect(invoke).toHaveBeenLastCalledWith("core_took_it", { plan: "P-0142", ...fill });
  await recordSkip("P-0142", null);
  expect(invoke).toHaveBeenLastCalledWith("core_skip", { plan: "P-0142", reason: null });
  const a = { day: "2026-12-08", entered: [["P-0142", "no"]] as [string, string][], what: null, why: "late", feel: "calm" };
  await answerEod(a);
  expect(invoke).toHaveBeenLastCalledWith("core_eod", a);
});

test("a rating goes to core_rate with the outbox id", async () => {
  await rate("alert:7", "noise");
  expect(invoke).toHaveBeenLastCalledWith("core_rate", { id: 7, rating: "noise" });
});
