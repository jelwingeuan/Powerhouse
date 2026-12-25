import { useEffect, useState, useSyncExternalStore, type FormEvent } from "react";
import { Button, Form, Label, Radio, RadioGroup } from "react-aria-components";
import { riskRead, riskSave } from "./core";
import { fmt } from "./kit/format";
import { look, LOOKS, useLook, type Look } from "./look";
import { Foot, number, Sheet, Typed, useWrite } from "./Sheets";
import { Disclaimer } from "./today/parts";
import "./plansheet.css";

let isOpen = false;
const heard = new Set<() => void>();
const set = (next: boolean) => {
  isOpen = next;
  heard.forEach((f) => f());
};
/** Opens Settings from anywhere in the main window; the sheet lives in the Shell. */
export const settings = { open: () => set(true) };

const SAID_MS = 6000;

export function SettingsSheet() {
  const now = useSyncExternalStore(
    (f) => (heard.add(f), () => void heard.delete(f)),
    () => isOpen,
  );
  const [saved, setSaved] = useState<string | null>(null);
  useEffect(() => {
    if (!saved) return;
    const t = setTimeout(() => setSaved(null), SAID_MS);
    return () => clearTimeout(t);
  }, [saved]);
  useEffect(() => () => set(false), []);
  return (
    <>
      {saved && (
        <p className="saved" role="status">
          {saved}
        </p>
      )}
      {now && (
        <Risk
          onClose={() => set(false)}
          onDone={(s) => {
            set(false);
            setSaved(s);
          }}
        />
      )}
    </>
  );
}

/** The two looks. A pick shows at once and saves itself, so it is no part of the form. */
const LookChoice = () => (
  <RadioGroup className="chips" orientation="horizontal" value={useLook()} onChange={(v) => look.set(v as Look)}>
    <Label>Look</Label>
    {LOOKS.map((l) => (
      <Radio key={l.id} className="chip" value={l.id}>
        {l.name}
      </Radio>
    ))}
  </RadioGroup>
);

/** The two numbers the sizing rule needs, typed by you: none is filled in or suggested. */
function Risk({ onClose, onDone }: { onClose: () => void; onDone: (said: string) => void }) {
  const [typed, setTyped] = useState<{ account: string; percent: string } | null>(null);
  const [unread, setUnread] = useState<string | null>(null);
  const [tried, setTried] = useState(false);
  const { busy, why, run } = useWrite(onDone);
  useEffect(() => {
    let open = true;
    riskRead().then(
      ({ account = "", percent = "" }) => open && setTyped({ account, percent }),
      (e) => open && setUnread(String(e)),
    );
    return () => void (open = false);
  }, []);
  if (!typed)
    return (
      <Sheet title="Settings" onClose={onClose}>
        <LookChoice />
        <p className="lead" role={unread ? "alert" : "status"}>
          {unread ? `Not opened: ${unread}.` : "Reading your settings…"}
        </p>
        <div className="sheet-foot">
          <Button className="action" slot="close" autoFocus>
            Close
          </Button>
        </div>
      </Sheet>
    );

  const account = number(typed.account);
  const percent = number(typed.percent.replace("%", ""));
  const ok = { account: account > 0, percent: percent > 0 && percent <= 100 };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setTried(true);
    if (ok.account && ok.percent) run(() => riskSave(account, percent), "Saved. Your rules check your plans again within a minute.", "Not saved");
  };
  return (
    <Sheet title="Settings" onClose={onClose}>
      <LookChoice />
      <p className="lead">Your rules size each plan from these two numbers. They stay in a file on this computer.</p>
      <Form className="sheet-form" validationBehavior="aria" onSubmit={submit}>
        <Typed
          label="Account size, in US dollars"
          hint="A Hong Kong plan is sized in Hong Kong dollars from it"
          f={{ value: typed.account, set: (v) => setTyped({ ...typed, account: v }), error: tried && !ok.account ? "Type your account size, a number above 0." : undefined }}
          autoFocus
          isRequired
        />
        <Typed
          label="Risk per idea, in percent"
          hint={ok.account && ok.percent ? `1R is ${fmt((account * percent) / 100, "usd", 2)}: what one idea loses if it exits at its stop` : "The part of the account one idea loses if it exits at its stop: your 1R"}
          f={{ value: typed.percent, set: (v) => setTyped({ ...typed, percent: v }), error: tried && !ok.percent ? "Type a percent above 0, up to 100, like 0.5." : undefined }}
          isRequired
        />
        <Foot label="Save settings" busy={busy} why={why} />
      </Form>
      <Disclaimer />
    </Sheet>
  );
}
