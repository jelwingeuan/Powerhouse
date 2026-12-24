import { useEffect, useRef, useState } from "react";
import { coreGet } from "./core";
import { inspector, licenceText, useInspected } from "./inspect";
import { when } from "./kit/format";

/** GET /record/<ref>: the raw record (L3). Fields the core adds later are listed as they come. */
type RawRecord = { [k: string]: unknown } & {
  ref?: string;
  source?: string;
  feed?: string;
  as_of?: string | null;
  received_ts?: string | null;
  note?: string | null;
  licence?: { personal_ok: boolean; no_train: boolean; purge_on_cancel: boolean } | null;
  sha256?: string;
};

const KNOWN: [keyof RawRecord & string, string][] = [
  ["source", "Source"],
  ["feed", "Feed"],
  ["as_of", "As of"],
  ["received_ts", "Received"],
  ["licence", "Licence"],
  ["ref", "Record id"],
  ["sha256", "sha256"],
  ["note", "Note"],
];

function recordRows(r: RawRecord, ref: string): [string, string][] {
  const rows: [string, string][] = KNOWN.map(([k, label]) => [
    label,
    k === "licence" ? licenceText(r.licence) : k === "ref" ? String(r.ref ?? ref) : r[k] == null ? "—" : String(r[k]),
  ]);
  for (const [k, v] of Object.entries(r))
    if (!KNOWN.some(([n]) => n === k) && v !== null && typeof v !== "object") rows.push([k.replace(/_/g, " "), String(v)]);
  return rows;
}

const STAMP = /^\d{4}-\d\d-\d\d(T[\d:.]+(Z|[+-][\d:]+))?$/;
/** A machine's date or time as the app writes them, with the zone; its tooltip is the exact one. */
const stamped = (v: string) => {
  const time = STAMP.exec(v);
  return !time ? v : <time title={v}>{time[1] ? `${when(v, "time", "America/New_York")}, New York` : when(v)}</time>;
};

function Rows({ rows }: { rows: [string, string][] }) {
  return (
    <dl className="kv">
      {rows.map(([k, v]) => (
        <div key={k}>
          <dt>{k}</dt>
          <dd>{stamped(v)}</dd>
        </div>
      ))}
    </dl>
  );
}

/**
 * The inspector: the full record of whatever is selected (a marker, a point, an alert row),
 * with its source, as of, received, licence and record id. Closed until something is (shell.css).
 * Opaque, because numbers sit on it.
 */
export function Inspector() {
  const item = useInspected();
  const [rec, setRec] = useState<{ ref: string; rows?: [string, string][]; payload?: unknown; error?: string } | null>(null);
  const ref = item?.ref;
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    setRec(null);
    if (!ref) return;
    let alive = true;
    coreGet<RawRecord>(`/record/${encodeURIComponent(ref)}`).then(
      (r) => alive && setRec({ ref, rows: recordRows(r, ref), payload: r.payload }),
      (e) => alive && setRec({ ref, error: String(e) }),
    );
    return () => void (alive = false);
  }, [ref]);
  return (
    <aside className="inspector" role="complementary" aria-label="Inspector" aria-live="polite">
      {item && (
        <>
          <header>
            <h2 className="section-title">{item.title}</h2>
            <button ref={close} type="button" className="kit-link" onClick={inspector.close}>
              Close
            </button>
          </header>
          <Rows rows={item.rows} />
          {item.links && (
            <ul>
              {item.links.map(({ at, text, open }, i) => (
                <li key={i}>
                  <span className="meta">{at}</span>
                  {/* The list goes as the record comes, so the focus moves to Close first. */}
                  <button type="button" className="kit-link" onClick={() => (close.current?.focus(), open())}>
                    {text}
                  </button>
                </li>
              ))}
            </ul>
          )}
          {ref && (
            <>
              <h3>Record</h3>
              {rec?.rows ? (
                <>
                  <Rows rows={rec.rows} />
                  {rec.payload != null && <pre className="plantext">{JSON.stringify(rec.payload, null, 1)}</pre>}
                </>
              ) : <p className="meta">{rec?.error ? `Record ${ref} not read: ${rec.error}` : `Reading ${ref}…`}</p>}
            </>
          )}
        </>
      )}
    </aside>
  );
}
