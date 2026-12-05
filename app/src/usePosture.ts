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
export function usePosture(today: TodayModel): Posture {
  const [got, setGot] = useState<Posture>(null);
  const last = useRef(-Infinity);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  const key = `${today.verdict.text}\n${today.as_of}`;
  useEffect(() => {
    const timer = setTimeout(
      () => {
        last.current = Date.now();
        coreGet<Analysis>("/analysis/posture").then(
          (data) => alive.current && setGot({ data }),
          (e) => alive.current && setGot({ error: String(e) }),
        );
      },
      Math.max(0, last.current + MIN_MS - Date.now()),
    );
    return () => clearTimeout(timer);
  }, [key]);

  return got;
}
