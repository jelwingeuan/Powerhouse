import { invoke } from "@tauri-apps/api/core";

/**
 * The app's calls to the core, made by the Rust side with the token (lib.rs). Each
 * rejects with a plain reason, e.g. "core not reachable".
 */

/** Reads an analysis view ("/analysis/posture") or a record ("/record/J-2231"); the Rust side refuses any other path. */
export const coreGet = <T>(path: string) => invoke<string>("core_get", { path }).then((body) => JSON.parse(body) as T);

/** Acknowledges a Needs you row ("alert:5"), as a phone ack does. */
export const ack = (rowId: string) => invoke<void>("core_ack", { id: Number(rowId.replace(/^alert:/, "")) });

/** Only ever safer: a pause added, or FULL_STOP. */
export const safer = (to: "PAUSE_ALERTS" | "PAUSE_LLM" | "FULL_STOP") => invoke<void>("core_safer", { to });

export const openMain = () => invoke<void>("open_main");

/** Quits the app; the core and phd keep running. */
export const quit = () => invoke<void>("quit");
