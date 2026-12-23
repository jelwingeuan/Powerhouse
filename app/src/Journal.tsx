import { useEffect, useState } from "react";
import { Label, Radio, RadioGroup } from "react-aria-components";
import { coreGet } from "./core";
import { Disclaimer, Section } from "./today/parts";
import "./pages.css";

/** GET /journal: the newest entries first, every string final from the core. */
export type JournalEntry = { ref: string; kind: string; text: string; source: string; age: string };

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** "NVDA · P-12 · plan written" as its name, plan and words; an end-of-day answer has its day and no plan. */
function partsOf({ kind, text }: JournalEntry) {
  const [about, ...rest] = text.split(" · ");
  const plan = kind === "end of day" ? "" : rest.shift();
  const yours = kind === "end of day" || kind === "skip"; // a dot in them may be your own
  return { about, plan, what: cap(rest.join(yours ? " · " : ", ")) };
}

/** The core gives each row's age, not its time, so a day here is 24 hours back from now. */
const dayOf = (age: string) => (!age.endsWith("d") ? "Last 24 hours" : age === "1d" ? "1 day ago" : `${parseInt(age)} days ago`);

/**
 * Journal: what was journalled (plans, copies, fills, skips, end-of-day answers), by day, each
 * with its source, age and record. A row opens its record in the inspector. Rows are never
 * edited; a correction is a new row.
 */
export function Journal({ asOf }: { asOf: string }) {
  const [got, setGot] = useState<{ entries: JournalEntry[] } | { error: string } | null>(null);
  const [kind, setKind] = useState("");
  useEffect(() => {
    let alive = true;
    coreGet<{ entries: JournalEntry[] }>("/journal").then(
      (r) => alive && setGot({ entries: r.entries ?? [] }),
      (e) => alive && setGot({ error: String(e) }),
    );
    return () => void (alive = false);
  }, [asOf.slice(0, 16)]); // once a minute at most: ages are coarse
  const entries = got && "entries" in got ? got.entries : [];
  const kinds = [...new Set(entries.map((e) => e.kind))];
  const shown = entries.filter((e) => !kinds.includes(kind) || e.kind === kind);
  const days = [...new Set(shown.map((e) => dayOf(e.age)))];
  return (
    <main className="page">
      <header className="top">
        <h1 className="section-title">
          Journal {entries.length > 0 && <span className="n">{entries.length}</span>}
          <span className="sub">Newest first. Rows are never edited: a correction is a new row.</span>
        </h1>
        {kinds.length > 1 && (
          <RadioGroup className="chips" orientation="horizontal" value={kinds.includes(kind) ? kind : ""} onChange={setKind}>
            <Label className="sr-only">Show</Label>
            {["", ...kinds].map((k) => (
              <Radio key={k} className="chip" value={k}>
                {cap(k) || "All"}
              </Radio>
            ))}
          </RadioGroup>
        )}
      </header>
      <div className="board">
        {!got && <p className="empty">Reading your journal…</p>}
        {got && "error" in got && <p className="empty">Journal not read: {got.error}</p>}
        {got && "entries" in got && !entries.length && <p className="empty">Nothing journalled yet. Write a plan, and what you do about it is kept here.</p>}
        {days.map((day) => (
          <Section key={day} title={day} className="day">
            <ul className="rows">
              {shown
                .filter((e) => dayOf(e.age) === day)
                .map((e) => {
                  const { about, plan, what } = partsOf(e);
                  return (
                    <li key={e.ref} className="entry" data-item tabIndex={-1} data-ref={e.ref} data-title={`${cap(e.kind)}, ${about}`}>
                      <span className="kind">{cap(e.kind)}</span>
                      <b>{about}</b>
                      <p>{what}</p>
                      <span className="plan">{plan}</span>
                      <span className="src meta">
                        <span>{e.source}</span> <span className="age">{e.age}</span>
                      </span>
                      <span className="ref meta">{e.ref}</span>
                    </li>
                  );
                })}
            </ul>
          </Section>
        ))}
        <Disclaimer />
      </div>
    </main>
  );
}
