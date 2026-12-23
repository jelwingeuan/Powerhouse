import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ALLOWED } from "./ConnectMoomoo";
import starting from "./contracts/today.starting.json";
import { opendAutostart, opendStatus } from "./core";
import { Setup } from "./Setup";
import type { TodayModel } from "./useToday";

vi.mock("./core", () => ({ opendAutostart: vi.fn(), opendStatus: vi.fn(), opendOpen: vi.fn(), openOpendDownloadPage: vi.fn() }));

const model = starting as unknown as TodayModel;
const status = { installed: true, path: null, version: "9.4", running: true, autostart: false };

beforeEach(() => {
  sessionStorage.clear();
  vi.mocked(opendAutostart).mockReset().mockResolvedValue("");
  vi.mocked(opendStatus).mockReset().mockResolvedValue(status);
});
afterEach(cleanup);

test("right after Allow, OpenD opens at login, once, and Undo turns it off", async () => {
  sessionStorage.setItem(ALLOWED, "1");
  render(<Setup model={model} />);
  await screen.findByText("OpenD now opens when you log in.");
  fireEvent.click(screen.getByRole("button", { name: "Undo" }));
  await screen.findByText("OpenD no longer opens at login.");
  expect(vi.mocked(opendAutostart).mock.calls).toEqual([[true], [false]]);
  cleanup();
  render(<Setup model={model} />);
  expect(opendStatus).toHaveBeenCalledTimes(1); // your choice stands
});

test("without a fresh Allow, or when OpenD already opens at login, nothing is changed", async () => {
  render(<Setup model={model} />);
  expect(opendStatus).not.toHaveBeenCalled();
  cleanup();
  sessionStorage.setItem(ALLOWED, "1");
  vi.mocked(opendStatus).mockResolvedValue({ ...status, autostart: true });
  render(<Setup model={model} />);
  await waitFor(() => expect(opendStatus).toHaveBeenCalledTimes(1));
  expect(opendAutostart).not.toHaveBeenCalled();
});
