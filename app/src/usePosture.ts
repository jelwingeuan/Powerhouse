import { useEffect, useRef, useState } from "react";
import { coreGet } from "./core";
import type { Analysis } from "./kit/types";
import type { TodayModel } from "./useToday";

const MIN_MS = 60_000;
const RETRY_MS = 3000; // after a failed read, as when the service restarts

export type Posture = { data: Analysis } | { error: string } | null;

/**
 * GET /analysis/posture, kept in memory only. It is read again when /today's verdict or
 * as_of changes, at most once a minute; a change inside the minute is read when it ends.
 */
export const usePosture = (today: TodayModel): Posture => useAnalysis("/analysis/posture", `${today.verdict.text}\n${today.as_of}`);

/** Any analysis view, the same way: read again when `key` changes, at most once a minute. A failed
 *  read is tried again soon, and meanwhile what was read before stays. A change of `rev` is read at
 *  once: the owner changed what the view shows. */
export function useAnalysis(path: string, key: string, rev = ""): Posture {
  const [got, setGot] = useState<Posture>(null);
  const last = useRef(-Infinity);
  const alive = useRef(true);
  const seen = useRef(rev);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    let current = true;
    const read = () => {
      last.current = Date.now();
      coreGet<Analysis>(path).then(
        (data) => alive.current && setGot({ data }),
        (e) => {
          if (!alive.current) return;
          setGot((was) => (was && "data" in was ? was : { error: String(e) }));
          last.current = Date.now() - MIN_MS + RETRY_MS; // a new key needn't wait out the minute either
          if (current) timer = setTimeout(read, RETRY_MS);
        },
      );
    };
    if (seen.current !== rev) last.current = -Infinity;
    seen.current = rev;
    timer = setTimeout(read, Math.max(0, last.current + MIN_MS - Date.now()));
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [path, key, rev]);

  return got;
}
