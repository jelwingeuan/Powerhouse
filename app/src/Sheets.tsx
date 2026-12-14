import { useState, type FormEvent, type ReactNode } from "react";
import { Button, Dialog, FieldError, Form, Heading, Input, Label, Modal, ModalOverlay, Radio, RadioGroup, Text, TextArea, TextField } from "react-aria-components";
import { answerEod, recordFill, recordSkip, type Fill } from "./core";
import type { TodayModel } from "./useToday";

/**
 * The owner's own records: a fill typed after acting in their own broker, a skip, the
 * end-of-day answers. Each goes to the journal through the core and nothing else; a
 * refusal says why and keeps what was typed.
 */

function Sheet({ title, aside, onClose, children }: { title: string; aside?: string; onClose: () => void; children: ReactNode }) {
  return (
    <ModalOverlay className="sheet-under" isOpen onOpenChange={(open) => !open && onClose()} isDismissable>
      <Modal className="sheet">
        <Dialog aria-label={title}>
          <Heading slot="title" className="label">
            {title} {aside && <span className="aside">{aside}</span>}
          </Heading>
          {children}
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}

/** Cancel and the one write; a failure under them, with the core's reason. */
function Foot({ label, busy, why }: { label: string; busy: boolean; why: string | null }) {
  return (
    <>
      <div className="sheet-foot">
        <Button className="action" slot="close">
          Cancel
        </Button>
        <Button className="action primary" type="submit" isPending={busy}>
          {label}
        </Button>
      </div>
      {why && (
        <p className="meta why" role="alert">
          {why}
        </p>
      )}
    </>
  );
}

/** One write from a sheet: busy while it runs, closes on success, a plain reason on failure. */
function useWrite(onDone: (said: string) => void) {
  const [busy, setBusy] = useState(false);
  const [why, setWhy] = useState<string | null>(null);
  const run = async (write: () => Promise<void>, said: string, failed: string) => {
    setBusy(true);
    setWhy(null);
    try {
      await write();
      onDone(said);
    } catch (e) {
      setWhy(`${failed}: ${e}`);
    } finally {
      setBusy(false);
    }
  };
  return { busy, why, run };
}

export const number = (s: string) => (/^\s*\d[\d,]*(\.\d+)?\s*$|^\s*\.\d+\s*$/.test(s) ? Number(s.replace(/[,\s]/g, "")) : NaN);
const pad = (n: number) => String(n).padStart(2, "0");
const localNow = (d = new Date()) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;

/** "2026-12-08 10:42", your local time, to an ISO instant; null if it isn't one or is ahead of now. */
export function fillTime(s: string, now = new Date()): string | null {
  const m = /^\s*(\d{4})-(\d{2})-(\d{2})[ T](\d{1,2}):(\d{2})\s*$/.exec(s);
  if (!m) return null;
  const [y, mo, d, h, mi] = m.slice(1).map(Number);
  const t = new Date(y, mo - 1, d, h, mi);
  if (t.getMonth() !== mo - 1 || t.getDate() !== d || h > 23 || mi > 59 || t.getTime() > now.getTime() + 60_000) return null;
  return t.toISOString();
}

type Field = { value: string; set: (v: string) => void; error?: string };

export function Typed({ label, hint, f, area = false, autoFocus = false, isRequired = false }: { label: string; hint?: string; f: Field; area?: boolean; autoFocus?: boolean; isRequired?: boolean }) {
  return (
    <TextField className="field" value={f.value} onChange={f.set} isInvalid={!!f.error} autoFocus={autoFocus} isRequired={isRequired}>
      <Label>{label}</Label>
      {area ? <TextArea rows={2} /> : <Input inputMode="decimal" />}
      {hint && (
        <Text slot="description" className="meta">
          {hint}
        </Text>
      )}
      <FieldError className="meta why">{f.error}</FieldError>
    </TextField>
  );
}

/**
 * Took it…: an entry or exit fill as the owner typed it, after acting in their own broker.
 * Quantity, price and time are required, fees optional; nothing is filled in for them.
 */
export function TookItSheet({ plan, symbol, side, onClose, onDone }: { plan: string; symbol: string; side: Fill["side"]; onClose: () => void; onDone: (said: string) => void }) {
  const [leg, setLeg] = useState<Fill["kind"]>("entry");
  const [qty, setQty] = useState("");
  const [price, setPrice] = useState("");
  const [at, setAt] = useState("");
  const [fees, setFees] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const { busy, why, run } = useWrite(onDone);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const fill = { kind: leg, side, qty: number(qty), price: number(price), ts: fillTime(at), fees: fees.trim() ? number(fees) : null };
    const errs: Record<string, string> = {};
    if (!(fill.qty > 0)) errs.qty = "Type the quantity, a number above 0.";
    if (!(fill.price > 0)) errs.price = "Type the price, a number above 0.";
    if (!fill.ts) errs.at = "Type the time as 2026-12-08 10:42, not ahead of now.";
    if (fill.fees !== null && !(fill.fees >= 0)) errs.fees = "Fees are a number, 0 or more, or leave it empty.";
    setErrors(errs);
    if (Object.keys(errs).length) return;
    run(() => recordFill(plan, fill as Fill), `${leg === "entry" ? "Entry" : "Exit"} fill journalled: ${fill.qty} at ${fill.price}`, "Not journalled");
  };
  return (
    <Sheet title={`Took it · ${symbol} ${side}`} aside={plan} onClose={onClose}>
      <p className="lead">Record what you did in your own broker. This writes your journal only.</p>
      <Form className="sheet-form" validationBehavior="aria" onSubmit={submit}>
        <RadioGroup className="chips" value={leg} onChange={(v) => setLeg(v as Fill["kind"])} orientation="horizontal">
          <Label>This fill is your</Label>
          <Radio className="chip" value="entry">
            Entry
          </Radio>
          <Radio className="chip" value="exit">
            Exit
          </Radio>
        </RadioGroup>
        <Typed label="Quantity" f={{ value: qty, set: setQty, error: errors.qty }} autoFocus isRequired />
        <Typed label="Price" hint="Per share or unit, as your broker shows it" f={{ value: price, set: setPrice, error: errors.price }} isRequired />
        <TextField className="field" value={at} onChange={setAt} isInvalid={!!errors.at} isRequired>
          <Label>Time</Label>
          <span className="inline">
            <Input placeholder="YYYY-MM-DD HH:MM" />
            <Button className="action" onPress={() => setAt(localNow())}>
              Now
            </Button>
          </span>
          <Text slot="description" className="meta">
            Your local time as YYYY-MM-DD HH:MM, from your broker's record
          </Text>
          <FieldError className="meta why">{errors.at}</FieldError>
        </TextField>
        <Typed label="Fees (optional)" f={{ value: fees, set: setFees, error: errors.fees }} />
        <Foot label="Journal fill" busy={busy} why={why} />
      </Form>
    </Sheet>
  );
}

/** Skip…: the plan wasn't taken, with an optional reason. */
export function SkipSheet({ plan, symbol, onClose, onDone }: { plan: string; symbol: string; onClose: () => void; onDone: (said: string) => void }) {
  const [reason, setReason] = useState("");
  const { busy, why, run } = useWrite(onDone);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    run(() => recordSkip(plan, reason.trim() || null), "Skip journalled", "Not journalled");
  };
  return (
    <Sheet title={`Skip · ${symbol}`} aside={plan} onClose={onClose}>
      <Form className="sheet-form" validationBehavior="aria" onSubmit={submit}>
        <Typed label="Why skip? (optional)" f={{ value: reason, set: setReason }} area autoFocus />
        <Foot label="Journal skip" busy={busy} why={why} />
      </Form>
    </Sheet>
  );
}

/** Edit…: plans are written in plans.yaml; the app has no plan editor yet. */
export function EditSheet({ plan, onClose }: { plan: string; onClose: () => void }) {
  const file =
    document.documentElement.dataset.os === "windows"
      ? "C:\\ProgramData\\Powerhouse\\plans.yaml"
      : "/Library/Application Support/Powerhouse/plans.yaml";
  return (
    <Sheet title="Edit your plan" aside={plan} onClose={onClose}>
      <p className="lead">
        Edit {plan} in {file} in a text editor that writes the file directly, such as VS Code or nano, no admin password needed. A changed plan is journalled as a new version, and the earlier one stays as it was.
      </p>
      <div className="sheet-foot">
        <Button className="action" slot="close" autoFocus>
          Close
        </Button>
      </div>
    </Sheet>
  );
}

export type EodRow = TodayModel["needs_you"][number];

/**
 * The 16:15 end-of-day sheet, the label of record: "Did you enter it?" for each copied plan
 * in one tap, then the questions not answered yet, in the core's words. Opened from its
 * Needs you row only. Any answer may be left for later; the row stays until all are given.
 */
export function EodSheet({ row, onClose, onDone }: { row: EodRow; onClose: () => void; onDone: (said: string) => void }) {
  const sheet = row.sheet!;
  const [entered, setEntered] = useState<Record<string, string>>({});
  const [typed, setTyped] = useState<Record<string, string>>({});
  const [feel, setFeel] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const write = useWrite(onDone);
  const open = sheet.questions.filter((q) => !sheet.answered.includes(q.id));
  const n = (id: string) => `${sheet.questions.findIndex((q) => q.id === id) + 1}/${sheet.questions.length}`;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const text = (k: string) => typed[k]?.trim() || null;
    const a = { day: sheet.day, entered: Object.entries(entered), what: text("what"), why: text("why"), feel };
    if (!a.entered.length && !a.what && !a.why && !a.feel) return setError("Answer at least one question.");
    setError(null);
    write.run(() => answerEod(a), "Answers journalled", "Not journalled");
  };
  return (
    <Sheet title={`End of day · ${sheet.day}`} aside="the label of record" onClose={onClose}>
      <Form className="sheet-form" validationBehavior="aria" onSubmit={submit}>
        {sheet.plans.map((p) => (
          <RadioGroup
            key={p.plan_id}
            className="chips"
            orientation="horizontal"
            value={entered[p.plan_id] ?? null}
            onChange={(v) => setEntered((s) => ({ ...s, [p.plan_id]: v }))}
          >
            <Label>{`You copied ${p.symbol} plan text at ${p.copied_at} ET. Did you enter it?`}</Label>
            {sheet.entered.map((c) => (
              <Radio key={c.value} className="chip" value={c.value}>
                {c.label}
              </Radio>
            ))}
          </RadioGroup>
        ))}
        {open.map((q, i) =>
          q.id === "feel" ? (
            <RadioGroup key={q.id} className="chips mood" orientation="horizontal" value={feel} onChange={setFeel}>
              <Label>{`${n(q.id)} ${q.text}`}</Label>
              {sheet.moods.map((m) => (
                <Radio key={m.value} className="chip" value={m.value}>
                  {m.label}
                </Radio>
              ))}
            </RadioGroup>
          ) : (
            <Typed
              key={q.id}
              label={`${n(q.id)} ${q.text}`}
              f={{ value: typed[q.id] ?? "", set: (v) => setTyped((s) => ({ ...s, [q.id]: v })) }}
              area
              autoFocus={!sheet.plans.length && i === 0}
            />
          ),
        )}
        {error && (
          <p className="meta why" role="alert">
            {error}
          </p>
        )}
        <Foot label="Journal answers" busy={write.busy} why={write.why} />
      </Form>
    </Sheet>
  );
}
