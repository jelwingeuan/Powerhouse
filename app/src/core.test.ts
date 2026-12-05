import { invoke } from "@tauri-apps/api/core";
import { expect, test, vi } from "vitest";
import { ack, coreGet, safer } from "./core";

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
