import { invoke } from "@tauri-apps/api/core";
import { expect, test, vi } from "vitest";
import { ack, safer } from "./core";

vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));

test("a row id becomes the outbox id, and Full Stop asks the core to go safer", async () => {
  await ack("alert:5");
  expect(invoke).toHaveBeenLastCalledWith("core_ack", { id: 5 });
  await safer("FULL_STOP");
  expect(invoke).toHaveBeenLastCalledWith("core_safer", { to: "FULL_STOP" });
});
