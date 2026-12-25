import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import type { Analysis } from "./kit/types";

/**
 * The app's calls to the core, made by the Rust side with the token (lib.rs). Each
 * rejects with a plain reason, e.g. "core not reachable".
 */

/** Reads an analysis view ("/analysis/posture") or a record ("/record/J-2231"); the Rust side refuses any other path. */
export const coreGet = <T>(path: string) => invoke<string>("core_get", { path }).then((body) => JSON.parse(body) as T);

/** Acknowledges a Needs you row ("alert:5"), as a phone ack does. */
export const ack = (rowId: string) => invoke<void>("core_ack", { id: Number(rowId.replace(/^alert:/, "")) });

/** Rates a P1 or P2 alert ("alert:5") Useful or Noise; the Sunday review reports the ratio per watcher. */
export const rate = (rowId: string, rating: "useful" | "noise") => invoke<void>("core_rate", { id: Number(rowId.replace(/^alert:/, "")), rating });

/** Only ever safer: a pause added, or FULL_STOP. */
export const safer = (to: "PAUSE_ALERTS" | "PAUSE_LLM" | "FULL_STOP") => invoke<void>("core_safer", { to });

/** Stamps a plan as copied. Copying is not taking it: the 16:15 sheet asks "Did you enter it?". */
export const stampCopy = (plan: string) => invoke<void>("core_copy", { plan });

/** One fill the owner typed after acting in their own broker. ts: ISO time with its offset. */
export type Fill = { kind: "entry" | "exit"; side: "LONG" | "SHORT"; qty: number; price: number; ts: string; fees: number | null };
export const recordFill = (plan: string, f: Fill) => invoke<void>("core_took_it", { plan, ...f });

/** Replays your plan from its fired trigger on your own recorded bars (POST /timemachine/{id}):
 *  the Time Machine view after the run, refused or not, or the core's reason. */
export const runTimeMachine = (plan: string) => invoke<string>("core_timemachine", { plan }).then((body) => JSON.parse(body) as Analysis);

/** A practice write (POST /practice, /practice/{session}/fill, /practice/fill/{id}/correct):
 *  journal rows about a replay of a past session, sent nowhere else. The core's JSON, or its reason. */
export const practice = <T>(path: string, body: object) => invoke<string>("core_practice", { path, body: JSON.stringify(body) }).then((r) => JSON.parse(r) as T);

export const recordSkip = (plan: string, reason: string | null) => invoke<void>("core_skip", { plan, reason });

/** The end-of-day sheet's answers, the label of record. Unanswered ones are left out. */
export type EodAnswers = { day: string; entered: [string, string][]; what: string | null; why: string | null; feel: string | null };
export const answerEod = (a: EodAnswers) => invoke<void>("core_eod", a);

/** One plan in plans.yaml, its words and numbers as the file has them (main window only, as the two below). */
export type PlanText = { symbol?: string; entry: string[]; stop?: string; target?: string; why?: string; expiry?: string; setup?: string };
export const planRead = (id: string) => invoke<string>("plan_read", { id }).then((body) => JSON.parse(body) as PlanText);

/** A plan as the owner typed it. entry: one price, or the zone's two. expiry: YYYY-MM-DD. */
export type PlanFields = { symbol: string; entry: number[]; stop: number; target: number | null; why: string | null; expiry: string | null; setup: string | null };
/** Writes the owner's plan into plans.yaml: a new one when id is null, else over that one. Its id, or a plain reason with nothing changed. */
export const planSave = (id: string | null, p: PlanFields) => invoke<string>("plan_save", { id, ...p });
/** Takes a plan out of plans.yaml; the journal keeps its history. */
export const planRemove = (id: string) => invoke<string>("plan_remove", { id });

/** The account size and risk per idea in rules.yaml, as the file has them (main window only, as the next). */
export type RiskText = { account?: string; percent?: string };
export const riskRead = () => invoke<string>("risk_read").then((body) => JSON.parse(body) as RiskText);
/** Writes both into rules.yaml, or a plain reason with nothing changed. */
export const riskSave = (account: number, percent: number) => invoke<void>("risk_save", { account, percent });

export const openMain = () => invoke<void>("open_main");

/** Quits the app; the core and phd keep running. */
export const quit = () => invoke<void>("quit");

/** Sets up the background service with ph install, after the system's own admin prompt (main window only):
 *  ph's last line, or a plain reason ("cancelled" when the prompt was dismissed). */
export const installService = () => invoke<string>("install_service");

/** True when the background service is another version than this app (a DMG update leaves it as it was). */
export const serviceStale = () => invoke<boolean>("service_stale");

/** OpenD, moomoo's own quote gateway, on this computer. running: its API answers on 127.0.0.1:11111. */
export type OpendStatus = { installed: boolean; path: string | null; version: string | null; running: boolean; autostart: boolean };
export type OpendProgress = { step: "download" | "verify" | "install"; pct: number | null };

/** The OpenD commands are main window only; each rejects with a plain reason. */
export const opendStatus = () => invoke<string>("opend_status").then((body) => JSON.parse(body) as OpendStatus);

/** Downloads OpenD from moomoo's official link, checks moomoo's signature and installs it for this user: the installed version. */
export const opendInstall = () => invoke<string>("opend_install");

/** Opens OpenD's own window, where the owner signs in. */
export const opendOpen = () => invoke<string>("opend_open");

/** Opens OpenD at login (a per-user login item), or stops doing so. */
export const opendAutostart = (on: boolean) => invoke<string>("opend_autostart", { on });

/** Opens moomoo's own OpenD download page in the default browser: the way out when an error starts "download page:". */
export const openOpendDownloadPage = () => invoke<string>("opend_download_page");

/** Grants the moomoo exception with ph, after one admin prompt: ph's last line, or "cancelled". */
export const grantMoomoo = () => invoke<string>("grant_moomoo");

/** Progress of opendInstall; resolves to the function that stops listening. */
export const onOpendProgress = (f: (p: OpendProgress) => void) => listen<OpendProgress>("opend-progress", (e) => f(e.payload));
