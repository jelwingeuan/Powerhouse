import { useEffect, useState, useSyncExternalStore, type FormEvent } from "react";
import { Button, Form } from "react-aria-components";
import { planRead, planRemove, planSave } from "./core";
import { Rail } from "./kit/Rail";
import { Ring } from "./kit/Ring";
import { useLook } from "./look";
import { draftOf, EMPTY, type Typed as Fields } from "./plan/draft";
import { Foot, Sheet, Typed, useWrite } from "./Sheets";
import { Disclaimer } from "./today/parts";
import type { Price, TodayModel } from "./useToday";
import "./plansheet.css";

/** Which plan the sheet is for: a new one, maybe for a name you chose, or one of yours by id. */
type Ask = { symbol?: string; id?: undefined } | { id: string; symbol?: undefined };

let asked: Ask | null = null;
const heard = new Set<() => void>();
const ask = (next: Ask | null) => {
  asked = next;
  heard.forEach((f) => f());
};
/** Opens the sheet from anywhere in the main window. It lives in the Shell, so no change of place,
 *  look or connection takes away what you typed. */
export const planSheet = { open: (a: Ask) => ask(a) };

const PICKED_UP_MS = 65_000; // the core reads plans.yaml once a minute

export function PlanSheet({ model }: { model: TodayModel | null }) {
  const now = useSyncExternalStore(
    (f) => (heard.add(f), () => void heard.delete(f)),
    () => asked,
  );
  const [saved, setSaved] = useState<string | null>(null);
  useEffect(() => {
    if (!saved) return;
    const t = setTimeout(() => setSaved(null), PICKED_UP_MS);
    return () => clearTimeout(t);
  }, [saved]);
  useEffect(() => () => ask(null), []);
  // A new plan's line goes when the plan itself arrives.
  const here = saved !== null && !!model?.closest.some((p) => saved === added(p.plan_id));
  return (
    <>
      {saved && !here && (
        <p className="saved" role="status">
          {saved}
        </p>
      )}
      {now && (
        <Write
          key={now.id ?? now.symbol ?? ""}
          of={now}
          model={model}
          onClose={() => ask(null)}
          onDone={(s) => {
            ask(null);
            setSaved(s);
          }}
        />
      )}
    </>
  );
}

const added = (id: string) => `${id} saved. It shows here within a minute.`;
const NO_PRICE: Price = { value: null, text: "no price yet", source: "", age: "", ring: 1, stale: false, blind: false };

/**
 * Write a plan, or edit one: every level typed by you, none proposed. The rail draws the plan as
 * you type, on the look's own scale, with the live price when the name is followed.
 */
function Write({ of, model, onClose, onDone }: { of: Ask; model: TodayModel | null; onClose: () => void; onDone: (said: string) => void }) {
  const { id } = of;
  const [typed, setTyped] = useState<Fields | null>(id ? null : { ...EMPTY, symbol: of.symbol ?? "" });
  const [unread, setUnread] = useState<string | null>(null);
  const [typing, setTyping] = useState<keyof Fields | null>(null); // its error waits for a pause
  const [tried, setTried] = useState(false);
  const [sure, setSure] = useState(false); // Remove… was pressed
  const { busy, why, run } = useWrite(onDone);
  useEffect(() => {
    if (!id) return;
    let open = true;
    planRead(id).then(
      ({ entry: [lo = "", hi = ""], symbol = "", stop = "", target = "", why = "", expiry = "", setup = "" }) => open && setTyped({ symbol, lo, hi, stop, target, why, expiry, setup }),
      (e) => open && setUnread(String(e)),
    );
    return () => void (open = false);
  }, [id]);
  useEffect(() => {
    const t = setTimeout(() => setTyping(null), 700);
    return () => clearTimeout(t);
  }, [typed]);

  const title = id ? "Edit your plan" : "Write a plan";
  if (!typed)
    return (
      <Sheet title={title} aside={id} onClose={onClose}>
        <p className="lead" role={unread ? "alert" : "status"}>
          {unread ? `Not opened: ${unread}.` : `Reading ${id}…`}
        </p>
        <div className="sheet-foot">
          <Button className="action" slot="close" autoFocus>
            Close
          </Button>
        </div>
      </Sheet>
    );

  const { errors, missing, symbol, plan } = draftOf(typed);
  const field = (k: keyof Fields) => ({
    value: typed[k],
    set: (v: string) => {
      setTyping(k);
      setTyped({ ...typed, [k]: v });
    },
    error: (typing === k ? undefined : errors[k]) ?? (tried ? missing[k] : undefined),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setTyping(null);
    setTried(true);
    if (!plan || Object.keys({ ...errors, ...missing }).length) return;
    run(() => planSave(id ?? null, plan.fields), (saved) => (id ? `${saved} changed. Your rules check it again within a minute.` : added(saved)), "Not saved");
  };
  const known = model && [...(model.watch ?? []), ...model.closest].find((x) => x.symbol === symbol);
  return (
    <Sheet title={title} aside={id} wide onClose={onClose}>
      <p className="lead">Every level is yours. Powerhouse checks them against your rules and never suggests one.</p>
      <Form className="sheet-form plan-form" validationBehavior="aria" onSubmit={submit}>
        <div className="which">
          <Typed label="Symbol" f={field("symbol")} autoFocus={!typed.symbol} isRequired />
          {known && <Now of={known} />}
        </div>
        <div className="levels">
          <Typed label="Entry" f={field("lo")} autoFocus={!!typed.symbol} isRequired />
          <Typed label="To (optional)" f={field("hi")} />
          <Typed label="Stop" f={field("stop")} isRequired />
          <Typed label="Target (optional)" f={field("target")} />
        </div>
        <Preview plan={plan} price={known?.price ?? NO_PRICE} />
        <div className="rest">
          <Typed label="Why (optional)" f={field("why")} area />
          <Typed label="Last day (optional)" hint="Left empty, 10 trading days" f={field("expiry")} date />
          <Typed label="Setup (optional)" hint="A short name like breakout. Analysis groups your results by it." f={field("setup")} />
        </div>
        {sure ? (
          <div className="sheet-foot sure">
            <p>Remove {id} from your plans? Your journal keeps its history.</p>
            <Button className="action" autoFocus onPress={() => setSure(false)}>
              Keep it
            </Button>
            <Button className="action primary" isPending={busy} onPress={() => run(() => planRemove(id!), `${id} removed. It leaves this screen within a minute.`, "Not removed")}>
              Remove plan
            </Button>
            {why && (
              <p className="meta why" role="alert">
                {why}
              </p>
            )}
          </div>
        ) : (
          <Foot label={id ? "Save changes" : "Save plan"} busy={busy} why={why}>
            {id && (
              <Button className="action remove" onPress={() => setSure(true)}>
                Remove…
              </Button>
            )}
          </Foot>
        )}
      </Form>
      <Disclaimer />
    </Sheet>
  );
}

/** The name's last price, as Today has it. */
const Now = ({ of }: { of: { price: Price; name?: string } }) => (
  <p className="now">
    {of.name && <span>{of.name}</span>}
    <b className={of.price.value === null ? "none" : undefined}>{of.price.text}</b>
    <span className="meta">
      {of.price.source} <Ring fill={of.price.ring} blind={of.price.blind} /> {of.price.age}
    </span>
  </p>
);

/** The plan so far: its rail, the side in words and what a share risks. */
function Preview({ plan, price }: { plan: ReturnType<typeof draftOf>["plan"]; price: Price }) {
  const look = useLook();
  if (!plan) return <p className="preview none">Your plan draws itself here once you've typed an entry and a stop.</p>;
  return (
    <div className="preview">
      <Rail row={plan.row(price)} scale={look === "gauge" ? "plan" : "approach"} aside={price.source ? undefined : { node: <></>, width: 0 }} />
      <p>{plan.words}</p>
      <dl>
        <div>
          <dt>Risk per share</dt>
          <dd>
            <b>{plan.risk}</b> <span>{plan.share} of {plan.from ? `${plan.from}, your zone's far end` : "your entry"}</span>
          </dd>
        </div>
        <div>
          <dt>Reward to risk</dt>
          <dd>{plan.reward ? <b>{plan.reward}</b> : "No target yet"}</dd>
        </div>
      </dl>
    </div>
  );
}
