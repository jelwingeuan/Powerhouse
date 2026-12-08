import { useEffect, useState } from "react";
import { coreGet } from "./core";
import { Disclaimer } from "./Today";

/** GET /journal: the newest entries first, every string final from the core. */
export type JournalEntry = { ref: string; kind: string; text: string; source: string; age: string };

/**
 * Journal: a plain list of what was journalled (plans, copies, fills, skips, end-of-day
 * answers), each with its source and age. A row opens its record in the inspector. Rows are
 * never edited; a correction is a new row.
 */
export function Journal({ asOf }: { asOf: string }) {
  const [got, setGot] = useState<{ entries: JournalEntry[] } | { error: string } | null>(null);
  useEffect(() => {
    let alive = true;
    coreGet<{ entries: JournalEntry[] }>("/journal").then(
      (r) => alive && setGot({ entries: r.entries ?? [] }),
      (e) => alive && setGot({ error: String(e) }),
    );
    return () => void (alive = false);
  }, [asOf.slice(0, 16)]); // once a minute at most: ages are coarse
  return (
    <main className="today">
      <section>
        <h1 className="label">
          Journal
          <span className="aside">newest first · never edited, corrections are new rows</span>
        </h1>
        {!got && <p className="meta">Reading your journal…</p>}
        {got && "error" in got && <p className="kit-blank">Journal not read: {got.error}</p>}
        {got && "entries" in got && !got.entries.length && <p className="kit-blank">Nothing journalled yet.</p>}
        {got && "entries" in got && !!got.entries.length && (
          <ul>
            {got.entries.map((e) => (
              <li key={e.ref} className="row" data-item tabIndex={-1} data-ref={e.ref} data-title={`${e.kind} · ${e.ref}`}>
                <span className="meta kind">{e.kind}</span>
                <span className="text">{e.text}</span>
                <span className="meta">{`${e.source} · ${e.age} · ${e.ref}`}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
      <Disclaimer />
    </main>
  );
}
