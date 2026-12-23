/**
 * GET /analysis/{view}, schema powerhouse.analysis/1 (docs/design/ui-v2/analysis-contract.example.json).
 * Every value is the core's, precomputed with its source and as_of; the app only draws it.
 */

/** A day "2026-11-25", an ISO time, or epoch seconds. */
export type When = string | number;

/** Point flags index Analysis.flags: ok, stale, blind, no data, expired. */
export const FLAG = { ok: 0, stale: 1, blind: 2, noData: 3, expired: 4 } as const;

export type Source = {
  label: string;
  feed: string;
  as_of: string | null;
  received?: string;
  age: string | null;
  limit?: string;
  /** How far the age has run toward stale, 0 to 1, by the source's own rule (trading days). */
  ring?: number;
  state: string;
  since: string | null;
  licence: { personal_ok: boolean; no_train: boolean; purge_on_cancel: boolean };
  expires: string | null;
  note: string | null;
};

export type Series = {
  id: string;
  label: string;
  mark?: string;
  unit?: string;
  precision?: number;
  src: string;
  t?: When[];
  x?: number[];
  y?: string[];
  a?: string[];
  b?: string[];
  v?: (number | string | null)[];
  o?: number[];
  h?: number[];
  l?: number[];
  c?: (number | null)[];
  /** Group size per point: a value under n 30 is never shown. */
  n?: number[];
  cap?: number;
  asof?: When[] | null;
  /** Each point's source key, when the points mix sources. */
  srcs?: string[] | null;
  /** Each point's record, for GET /record/<ref>; null for a bar of moomoo's daily history, which has none. */
  refs?: (string | null)[] | null;
  flag?: number[] | null;
  /** True where the point was worked out from past prices, never called live (the posture view). */
  past?: boolean[] | null;
  /** A histogram's bin width, with its low edges in x. */
  w?: number;
  /** The setup scorecard's 95% bootstrap interval on mean R, per point; null under n 30. */
  lo?: (number | null)[];
  hi?: (number | null)[];
  /** True only from n 30 with the interval's low end above 0. */
  edge?: boolean[];
};

export type Marker = {
  t: When;
  kind: string;
  label: string;
  /** A flip's verdicts, before and after. */
  from?: string;
  to?: string;
  /** What each rule a rule check failed says. */
  failed?: string[];
  src: string;
  asof: When;
  /** null: from moomoo's calendar, which has no record of its own to open. */
  ref: string | null;
  symbols: string[];
  /** An event's reach into your names (the market view's timeline). Plans are plan ids. */
  touches?: { holdings: string[]; plans: string[]; watchlist: string[] };
};

export type ChartState = "ok" | "partial" | "empty" | "hidden" | "stale" | "blind";

export type Chart = {
  id: string;
  title: string;
  /** The finding, in one sentence (17 pt). */
  headline?: string | null;
  kind: string;
  x?: { kind: "day" | "week" | "time"; from: When; to: When; bucket_s?: number };
  y?: { kind: "category"; values: string[] };
  state: ChartState;
  state_text?: string | null;
  n: number;
  series: Series[];
  markers?: Marker[];
  table?: { caption: string };
};

/** One of your plan's levels; invalidation is drawn only when it is a number. */
export type Level = {
  kind: "entry_zone" | "stop" | "target" | "invalidation";
  value?: number | null;
  lo?: number;
  hi?: number;
  text?: string | null;
  label?: string;
  src: string;
  asof: When;
  ref: string;
  /** Stop only: the one level that may turn red. */
  breached?: boolean;
};

/** Stop at 0, target at 1. distance is the core's words ("0.3 ATR"). */
export type PlanRail = { pos: number | null; entry_lo: number; entry_hi: number; atr?: number | null; atr_src?: string; distance?: string | null };

/** Your plan as you wrote it: every field yours, none filled in by the AI. Its source is "plan". */
export type PlanMeta = {
  id: string;
  symbol: string;
  side: string;
  stage?: string | null;
  version: number;
  written: When;
  edited?: number;
  updated?: When;
  expires?: string | null;
  thesis?: string | null;
};

/** Your plan's trigger, judged by code at the trigger bar's close. at, at_ny, price and ref are null unless fired. */
export type Trigger = {
  setup: "orb" | "level";
  status: "waiting" | "fired" | "expired" | "no-data";
  at: string | null;
  /** The same moment in New York, with its offset. */
  at_ny: string | null;
  price: number | null;
  ref: string | null;
  /** The core's plain words, always set. */
  why: string;
};

/** The plan view's desk block: null when the plan has no trigger and no flat_by. ticket is null until it fires. */
export type Desk = { trigger: Trigger | null; flat_by: string | null; ticket: string | null };

/** One of your plan's past sessions under its own rule, as the Time Machine replayed it. */
export type PastEntry = { date: string; time: string; entry: number; stop: number; target: number; outcome: "target" | "stop" | "close"; R: number };

/**
 * The Time Machine view (timemachine/<id>): a simulation from your own recorded bars, never a
 * prediction. The run's fields are set only when state is "ok"; times are ISO UTC.
 */
export type TimeMachine = {
  state: "never" | "refused" | "ok";
  label: string;
  refusal: string | null;
  run: { ref: string; ts: string; plan_version: number } | null;
  plan: { id: string; symbol: string; side: string; version: number; ref: string };
  seed: number | null;
  replays: number | null;
  window: number | null;
  entry: number | null;
  at: string | null;
  verdict?: string;
  notes?: string[];
  stop?: number;
  target?: number;
  until?: string;
  p_target?: number;
  p_stop?: number;
  p_neither?: number;
  avg_R?: number;
  history?: {
    sessions: number;
    triggered: number;
    target: number;
    stop: number;
    close: number;
    avg_R: number | null;
    note: string | null;
    entries: PastEntry[];
  };
  sessions?: { n: number; from: string; to: string; left_out: string[] };
};

/**
 * The me view's row-level records, one column per field (analysis-contract.example.json):
 * your positions, so a brush in one chart can filter the others and the journal list.
 */
export type Rows = {
  id: string[];
  plan_id: (string | null)[];
  symbol: string[];
  setup: (string | null)[];
  /** The skill or screen that found it, as a display label. */
  skill?: (string | null)[];
  screen?: (string | null)[];
  regime: (string | null)[];
  side: string[];
  opened: string[];
  closed: (string | null)[];
  r: (number | null)[];
  mae_r: (number | null)[];
  mfe_r: (number | null)[];
  /** The source key of MAE and MFE (your tape). */
  mae_src?: (string | null)[];
  gate_override: (string | null)[];
  state: string[];
  /** The row's source key ("journal"). */
  src: string[];
  asof: string[];
};

export type Analysis = {
  schema: "powerhouse.analysis/1";
  view: string;
  as_of: string;
  tz?: string;
  range?: { from: string; to: string };
  banner?: string | null;
  disclaimer?: string;
  flags?: string[];
  sources: Record<string, Source>;
  charts?: Chart[];
  explain?: { state: string; text: string | null };
  /** The plan view (plan/<id>) only. */
  plan?: PlanMeta;
  levels?: Level[];
  rail?: PlanRail | null;
  desk?: Desk | null;
  /** The me view only. */
  rows?: Rows;
  /** The timemachine view only. */
  timemachine?: TimeMachine;
};
