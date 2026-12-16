import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ConnectMoomoo, DONE, NOT_NOW, POLL_MS } from "./ConnectMoomoo";
import { coreGet, grantMoomoo, onOpendProgress, opendAutostart, opendInstall, opendOpen, opendStatus, openOpendDownloadPage } from "./core";

vi.mock("./core", () => ({
  coreGet: vi.fn(),
  opendStatus: vi.fn(),
  opendInstall: vi.fn(),
  opendOpen: vi.fn(),
  opendAutostart: vi.fn(),
  grantMoomoo: vi.fn(),
  onOpendProgress: vi.fn(),
  openOpendDownloadPage: vi.fn(),
}));

const BANNED = /\b(buy|sell|trade|send|execute|place)/i;
const DOWN = { quota: { opend: null, subscription: null, line: "No quota read from OpenD yet" } };
const UP = { quota: { opend: "up", subscription: { used: 12, left: 288 }, line: "OpenD up · push 12 slots used, 288 left · 6 symbols live" } };
/** opend_status's JSON string (the component also takes it parsed). */
const status = (s: object = {}) => JSON.stringify({ installed: false, path: null, version: null, running: false, autostart: false, ...s }) as never;
let progress: (p: unknown) => void = () => {};
const unlisten = vi.fn();

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  vi.mocked(coreGet).mockReset().mockResolvedValue(DOWN);
  vi.mocked(opendStatus).mockReset().mockResolvedValue(status());
  vi.mocked(opendInstall).mockReset();
  vi.mocked(opendOpen).mockReset().mockResolvedValue("" as never);
  vi.mocked(opendAutostart).mockReset().mockResolvedValue("" as never);
  vi.mocked(grantMoomoo).mockReset();
  vi.mocked(openOpendDownloadPage).mockReset().mockResolvedValue(undefined as never);
  vi.mocked(onOpendProgress).mockReset().mockImplementation(((cb: (p: unknown) => void) => ((progress = cb), Promise.resolve(unlisten))) as never);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const button = (name: string | RegExp) => screen.getByRole("button", { name });
const card = async () => (await screen.findByRole("heading", { name: /Connect moomoo/ })).closest("section")!;

test("hidden when quotes are already live; it reads health and nothing else", async () => {
  vi.useFakeTimers();
  vi.mocked(coreGet).mockResolvedValue(UP);
  const { container } = render(<ConnectMoomoo />);
  await act(async () => vi.advanceTimersByTimeAsync(0));
  expect(coreGet).toHaveBeenCalledWith("/analysis/health");
  expect(container.innerHTML).toBe("");
  expect(opendStatus).not.toHaveBeenCalled();
  await act(async () => vi.advanceTimersByTimeAsync(POLL_MS * 2));
  expect(coreGet).toHaveBeenCalledTimes(1); // connected: no more polling
});

test("Get OpenD shows download, verify and install, then the version", async () => {
  let done!: (v: string) => void;
  vi.mocked(opendInstall).mockReturnValue(new Promise((r) => (done = r)));
  render(<ConnectMoomoo />);
  const c = await card();
  expect(c.textContent).toContain("From moomoo's own site, checked against moomoo's signature");
  expect((button("Open OpenD") as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(button("Get OpenD"));
  act(() => progress({ payload: { step: "download", pct: 42 } }));
  expect(screen.getByRole("progressbar").getAttribute("aria-valuetext")).toBe("Downloading from moomoo 42%");
  act(() => progress({ step: "verify", pct: null }));
  expect(screen.getByRole("progressbar").textContent).toBe("Checking moomoo's signature…");
  act(() => progress({ payload: { step: "install", pct: null } }));
  expect(screen.getByRole("progressbar").textContent).toBe("Installing…");
  await act(async () => done("9.4.5408"));
  expect(screen.getByText("OpenD 9.4.5408 is installed.")).toBeTruthy();
  expect(screen.getByRole("img", { name: "Step 1, done" })).toBeTruthy();
  expect(screen.queryByRole("progressbar")).toBeNull();
  expect(screen.queryByRole("button", { name: "Get OpenD" })).toBeNull();
  await waitFor(() => expect(unlisten).toHaveBeenCalled());
  expect((button("Open OpenD") as HTMLButtonElement).disabled).toBe(false);
});

test("Get OpenD that fails says why and can run again", async () => {
  vi.mocked(opendInstall).mockRejectedValue("moomoo's signature did not check out, so the download was deleted.");
  render(<ConnectMoomoo />);
  await card();
  fireEvent.click(button("Get OpenD"));
  expect(await screen.findByRole("alert")).toHaveProperty("textContent", "OpenD not installed: moomoo's signature did not check out, so the download was deleted.");
  expect(screen.getByRole("img", { name: "Step 1, not done" })).toBeTruthy();
  expect((button("Get OpenD") as HTMLButtonElement).disabled).toBe(false);
  expect(screen.queryByRole("button", { name: "Open moomoo's download page" })).toBeNull();
});

test("moomoo's site refusing the download sends you to its download page, then Check again", async () => {
  vi.mocked(opendInstall).mockRejectedValue("download page: moomoo's site refused the download.");
  render(<ConnectMoomoo />);
  await card();
  fireEvent.click(button("Get OpenD"));
  const why = "OpenD not installed: moomoo's site refused the download. Install it from moomoo's download page, then press Check again.";
  expect(await screen.findByRole("alert")).toHaveProperty("textContent", why);
  fireEvent.click(button("Open moomoo's download page"));
  expect(openOpendDownloadPage).toHaveBeenCalledTimes(1);
  const reads = vi.mocked(opendStatus).mock.calls.length;
  fireEvent.click(button("Check again"));
  expect(await screen.findByText("OpenD isn't installed yet. Install it from moomoo's download page, then press Check again.")).toBeTruthy();
  expect(opendStatus).toHaveBeenCalledTimes(reads + 1);
  vi.mocked(opendStatus).mockResolvedValue(status({ installed: true, version: "9.4.5408", path: "x" }));
  fireEvent.click(button("Check again"));
  expect(await screen.findByText("OpenD 9.4.5408 is installed.")).toBeTruthy();
  expect(screen.getByRole("img", { name: "Step 1, done" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Open moomoo's download page" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Check again" })).toBeNull();
});

test("moomoo's download link answering 403 is the same refusal", async () => {
  vi.mocked(opendInstall).mockRejectedValue("moomoo's download link answered 403, not a download");
  render(<ConnectMoomoo />);
  await card();
  fireEvent.click(button("Get OpenD"));
  expect(await screen.findByRole("alert")).toHaveProperty(
    "textContent",
    "OpenD not installed: moomoo's download link answered 403, not a download. Install it from moomoo's download page, then press Check again.",
  );
  expect(button("Check again")).toBeTruthy();
});

test("an installed OpenD skips step 1; Open OpenD opens it and says where you sign in", async () => {
  vi.mocked(opendStatus).mockResolvedValue(status({ installed: true, version: "9.4.5408", path: "x" }));
  render(<ConnectMoomoo />);
  expect(await screen.findByText("OpenD 9.4.5408 is installed.")).toBeTruthy();
  expect(screen.getByText("You sign in inside OpenD's own window. Powerhouse never sees your password.")).toBeTruthy();
  fireEvent.click(button("Open OpenD"));
  expect(await screen.findByText("OpenD is open. Sign in there, then come back.")).toBeTruthy();
  expect(opendOpen).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("img", { name: "Step 2, done" })).toBeTruthy();
});

test("Open OpenD that fails says why", async () => {
  vi.mocked(opendStatus).mockResolvedValue(status({ installed: true }));
  vi.mocked(opendOpen).mockRejectedValue("OpenD isn't installed.");
  render(<ConnectMoomoo />);
  await screen.findByText("OpenD is installed.");
  fireEvent.click(button("Open OpenD"));
  expect(await screen.findByRole("alert")).toHaveProperty("textContent", "OpenD not opened: OpenD isn't installed.");
});

test("Allow asks for the admin password once and shows ph's line; a closed prompt is a calm retry; a failure says why", async () => {
  vi.mocked(opendStatus).mockResolvedValue(status({ installed: true, running: true }));
  vi.mocked(grantMoomoo).mockRejectedValueOnce("cancelled").mockRejectedValueOnce("ph not found beside the app").mockResolvedValueOnce("moomoo granted");
  render(<ConnectMoomoo />);
  await screen.findByText("OpenD is installed.");
  expect(screen.getByText("Asks for your Mac admin password once.")).toBeTruthy();
  fireEvent.click(button("Allow…"));
  const calm = await screen.findByText("The admin prompt was closed, so nothing changed. Allow again when you're ready.");
  expect(calm.getAttribute("role")).toBe("status");
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByRole("img", { name: "Step 3, to do" })).toBeTruthy();
  fireEvent.click(button("Allow…"));
  expect(await screen.findByRole("alert")).toHaveProperty("textContent", "Not allowed: ph not found beside the app");
  fireEvent.click(button("Allow…"));
  expect(await screen.findByText("moomoo granted")).toBeTruthy();
  expect(screen.getByRole("img", { name: "Step 3, done" })).toBeTruthy();
  expect(grantMoomoo).toHaveBeenCalledTimes(3);
});

test("on Windows it names Windows", async () => {
  document.documentElement.dataset.os = "windows";
  render(<ConnectMoomoo />);
  expect(await screen.findByText("Asks for your Windows admin password once.")).toBeTruthy();
  delete document.documentElement.dataset.os;
});

test("the check comes once health reads OpenD up with a subscription, right after Allow; OpenD then opens at login, with a switch to undo", async () => {
  vi.useFakeTimers();
  vi.mocked(opendStatus).mockResolvedValue(status({ installed: true, running: true }));
  vi.mocked(grantMoomoo).mockResolvedValue("moomoo granted");
  vi.mocked(coreGet)
    .mockResolvedValueOnce(DOWN)
    .mockResolvedValueOnce({ quota: { ...UP.quota, subscription: null, line: "OpenD up · 0 symbols live" } })
    .mockResolvedValue(UP);
  const { container } = render(<ConnectMoomoo />);
  await act(async () => vi.advanceTimersByTimeAsync(0));
  expect(screen.getByText("No quota read from OpenD yet")).toBeTruthy();
  await act(async () => void fireEvent.click(button("Allow…")));
  expect(screen.getByText("moomoo granted")).toBeTruthy();
  await act(async () => vi.advanceTimersByTimeAsync(POLL_MS));
  expect(screen.queryByText("Connected: HK and US quotes live")).toBeNull(); // up, no subscription read back yet
  expect(opendAutostart).not.toHaveBeenCalled();
  await act(async () => vi.advanceTimersByTimeAsync(POLL_MS));
  expect(screen.getByText("Connected: HK and US quotes live")).toBeTruthy();
  expect(localStorage.getItem(DONE)).toBe("1");
  expect(screen.getByText(UP.quota.line)).toBeTruthy();
  expect(screen.getByRole("img", { name: "Step 4, done" })).toBeTruthy();
  expect(opendAutostart).toHaveBeenCalledWith(true);
  expect(screen.getByText("OpenD now opens when you log in.")).toBeTruthy();
  const sw = screen.getByRole("switch", { name: "Open OpenD at login" }) as HTMLInputElement;
  expect(sw.checked).toBe(true);
  await act(async () => void fireEvent.click(sw));
  expect(opendAutostart).toHaveBeenLastCalledWith(false);
  expect(screen.getByText("OpenD no longer opens at login.")).toBeTruthy();
  expect(sw.checked).toBe(false);
  const reads = vi.mocked(coreGet).mock.calls.length;
  await act(async () => vi.advanceTimersByTimeAsync(POLL_MS * 3));
  expect(coreGet).toHaveBeenCalledTimes(reads); // connected: polling stops
  expect(opendAutostart).toHaveBeenCalledTimes(2); // switched off stays off
  expect(container.textContent).not.toMatch(BANNED);
  await act(async () => void fireEvent.click(button("Close")));
  expect(container.innerHTML).toBe("");
  expect(localStorage.getItem(NOT_NOW)).toBeNull();
});

test("once connected the card never shows again; Health carries it", async () => {
  vi.mocked(coreGet).mockResolvedValue(UP);
  const first = render(<ConnectMoomoo />);
  await waitFor(() => expect(localStorage.getItem(DONE)).toBe("1"));
  first.unmount();
  vi.mocked(coreGet).mockClear().mockResolvedValue(DOWN);
  const again = render(<ConnectMoomoo />);
  await act(async () => {});
  expect(again.container.innerHTML).toBe("");
  expect(coreGet).not.toHaveBeenCalled();
});

test("connected without this card's Allow: the switch shows the login item and nothing turns it on", async () => {
  vi.mocked(coreGet).mockResolvedValueOnce(DOWN).mockResolvedValue(UP);
  vi.useFakeTimers();
  render(<ConnectMoomoo />);
  await act(async () => vi.advanceTimersByTimeAsync(0));
  await act(async () => vi.advanceTimersByTimeAsync(POLL_MS));
  const sw = screen.getByRole("switch", { name: "Open OpenD at login" }) as HTMLInputElement;
  expect(sw.checked).toBe(false);
  expect(opendAutostart).not.toHaveBeenCalled();
});

test("already opening at login: Allow leaves it alone and the switch is on", async () => {
  vi.mocked(opendStatus).mockResolvedValue(status({ installed: true, running: true, autostart: true }));
  vi.mocked(grantMoomoo).mockResolvedValue("moomoo granted");
  vi.mocked(coreGet).mockResolvedValueOnce(DOWN).mockResolvedValue(UP);
  vi.useFakeTimers();
  render(<ConnectMoomoo />);
  await act(async () => vi.advanceTimersByTimeAsync(0));
  await act(async () => void fireEvent.click(button("Allow…")));
  await act(async () => vi.advanceTimersByTimeAsync(POLL_MS));
  expect((screen.getByRole("switch", { name: "Open OpenD at login" }) as HTMLInputElement).checked).toBe(true);
  expect(opendAutostart).not.toHaveBeenCalled();
});

test("switched off before Allow, Allow never turns it back on", async () => {
  vi.mocked(opendStatus).mockResolvedValue(status({ installed: true, running: true }));
  vi.mocked(grantMoomoo).mockResolvedValue("moomoo granted");
  vi.mocked(coreGet).mockResolvedValueOnce(DOWN).mockResolvedValue(UP);
  vi.useFakeTimers();
  render(<ConnectMoomoo />);
  await act(async () => vi.advanceTimersByTimeAsync(0));
  await act(async () => vi.advanceTimersByTimeAsync(POLL_MS));
  const sw = screen.getByRole("switch", { name: "Open OpenD at login" }) as HTMLInputElement;
  await act(async () => void fireEvent.click(sw));
  await act(async () => void fireEvent.click(sw));
  expect(vi.mocked(opendAutostart).mock.calls).toEqual([[true], [false]]);
  await act(async () => void fireEvent.click(button("Allow…")));
  expect(screen.getByText("moomoo granted")).toBeTruthy();
  expect(vi.mocked(opendAutostart).mock.calls).toEqual([[true], [false]]);
  expect(sw.checked).toBe(false);
});

test("Not now hides the card and is remembered", async () => {
  const { container, unmount } = render(<ConnectMoomoo />);
  await card();
  fireEvent.click(button("Not now"));
  expect(container.innerHTML).toBe("");
  expect(localStorage.getItem(NOT_NOW)).toBe("1");
  unmount();
  vi.mocked(coreGet).mockClear();
  const again = render(<ConnectMoomoo />);
  await act(async () => {});
  expect(again.container.innerHTML).toBe("");
  expect(coreGet).not.toHaveBeenCalled();
});

test("a health read that fails shows the card with the reason", async () => {
  vi.mocked(coreGet).mockRejectedValue("core not reachable");
  render(<ConnectMoomoo />);
  expect(await screen.findByText("Health not read: core not reachable")).toBeTruthy();
});

test("a core too old for the health view says Allow updates it", async () => {
  vi.mocked(coreGet).mockRejectedValue("not found");
  render(<ConnectMoomoo />);
  expect(await screen.findByText(/older than this app\. Allow… updates it/)).toBeTruthy();
});

test("Allow restarts the core, which remounts the card: the step stays done and OpenD opens at login once live", async () => {
  vi.mocked(opendStatus).mockResolvedValue(status({ installed: true, running: true }));
  vi.mocked(grantMoomoo).mockResolvedValue("exception moomoo granted" as never);
  const first = render(<ConnectMoomoo />);
  await card();
  await waitFor(() => expect((button("Allow…") as HTMLButtonElement).disabled).toBe(false));
  await act(async () => void fireEvent.click(button("Allow…")));
  first.unmount();

  vi.useFakeTimers();
  vi.mocked(coreGet).mockResolvedValue({ ...DOWN, feeds: [{ feed: "Coinbase" }, { feed: "moomoo" }] });
  render(<ConnectMoomoo />);
  await act(async () => vi.advanceTimersByTimeAsync(0));
  expect(screen.getByRole("img", { name: "Step 3, done" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Allow…" })).toBeNull();
  expect(opendAutostart).not.toHaveBeenCalled();
  vi.mocked(coreGet).mockResolvedValue(UP);
  await act(async () => vi.advanceTimersByTimeAsync(POLL_MS));
  expect(opendAutostart).toHaveBeenCalledWith(true);
});
