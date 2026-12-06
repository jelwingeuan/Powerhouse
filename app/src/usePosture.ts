import { useEffect, useRef, useState } from "react";
import { coreGet } from "./core";
import type { Analysis } from "./kit/types";
import type { TodayModel } from "./useToday";

const MIN_MS = 60_000;

export type Posture = { data: Analysis } | { error: string } | null;

/**
 * GET /analysis/posture, kept in memory only. It is read again when /today's verdict or
 * as_of changes, at most once a minute; a change inside the minute is read when it ends.
 */
export const usePosture = (today: TodayModel): Posture => useAnalysis("/analysis/posture", `${today.verdict.text}\n${today.as_of}`);

/** Any analysis view, the same way: read again when `key` changes, at most once a minute. */
export function useAnalysis(path: string, key: string): Posture {
  const [got, setGot] = useState<Posture>(null);
  const last = useRef(-Infinity);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  useEffect(() => {
    const timer = setTimeout(
      () => {
        last.current = Date.now();
        coreGet<Analysis>(path).then(
          (data) => alive.current && setGot({ data }),
          (e) => alive.current && setGot({ error: String(e) }),
        );
      },
      Math.max(0, last.current + MIN_MS - Date.now()),
    );
    return () => clearTimeout(timer);
  }, [path, key]);

  return got;
}
