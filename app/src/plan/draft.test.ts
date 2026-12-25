import { expect, test } from "vitest";
import { draftOf, EMPTY, type Typed } from "./draft";

const draft = (t: Partial<Typed>) => draftOf({ ...EMPTY, symbol: "nvda", ...t }, "2026-12-01");
const PRICE = { value: 182.9, text: "182.90", source: "moomoo", age: "15s", ring: 0.2, stale: false, blind: false };

test("the side comes from the stop, and is said in words", () => {
  const long = draft({ lo: "140.5", hi: "141.2", stop: "137.8", target: "146.5" }).plan!;
  expect([long.side, long.words]).toEqual(["LONG", "Long: your stop is below your entry."]);
  expect([long.risk, long.share, long.reward, long.from]).toEqual(["3.40", "2.41%", "1.56 to 1", "141.20"]); // from the zone's far end, as the rule check counts it
  expect(long.fields).toEqual({ symbol: "NVDA", entry: [140.5, 141.2], stop: 137.8, target: 146.5, why: null, expiry: null, setup: null });
  expect(long.row(PRICE)).toMatchObject({ entry: 141.2, zone: { lo: 140.5, hi: 141.2 }, price: PRICE });
  const short = draft({ hi: "250", lo: "252", stop: "258", target: "230", why: " fade ", expiry: "2026-12-10" }).plan!; // either order
  expect([short.side, short.words, short.risk, short.reward, short.from]).toEqual(["SHORT", "Short: your stop is above your entry.", "8.00", "2.50 to 1", "250.00"]);
  expect(short.fields).toMatchObject({ entry: [250, 252], why: "fade", expiry: "2026-12-10" });
  const one = draft({ lo: "0.0012", stop: "0.0011" }).plan!;
  expect([one.risk, one.reward, one.from, one.fields.entry]).toEqual(["0.0001", null, null, [0.0012]]);
});

test("what can't be right is said beside its field, and nothing is drawn from it", () => {
  const inside = draft({ lo: "140", hi: "142", stop: "141" });
  expect([inside.plan, inside.errors]).toEqual([null, { stop: "Your stop is inside your entry zone. A long's stop is below it, a short's above." }]);
  expect(draft({ lo: "140", stop: "140" }).errors.stop).toMatch(/^Your stop is at your entry\./);
  const below = draft({ lo: "140", hi: "142", stop: "138", target: "141" });
  expect(below.errors).toEqual({ target: "This is a long, so its target is above your entry." });
  expect([below.plan!.row(PRICE).target, below.plan!.reward]).toEqual([null, null]);
  expect(draft({ lo: "140", stop: "150", target: "145" }).errors.target).toBe("This is a short, so its target is below your entry.");
  for (const bad of ["abc", "-3", "0", "1.2.3", "1e3"]) expect(draft({ lo: bad, stop: "3" })).toMatchObject({ plan: null, errors: { lo: "That isn't a price. Type a number above 0." } });
  expect(draft({ symbol: "A B" }).errors.symbol).toBeTruthy();
  expect(draft({ expiry: "2026-11-30" }).errors.expiry).toBe("That day has passed.");
  expect(draft({ expiry: "2026-12-01" }).errors).toEqual({});
});

test("a setup is a short name, trimmed; empty is none", () => {
  const named = (setup: string) => draft({ lo: "140", stop: "138", setup });
  expect(named(" first pullback ").plan!.fields.setup).toBe("first pullback");
  expect(named("  ").plan!.fields.setup).toBeNull();
  expect(named(` ${"🙂".repeat(40)} `).errors).toEqual({}); // counted as the file's writer counts
  expect(named("a".repeat(41)).errors).toEqual({ setup: "That's too long. Use at most 40 characters." });
});

test("an empty sheet has nothing wrong yet, only what is still missing: it proposes no level", () => {
  expect(draftOf(EMPTY)).toEqual({ errors: {}, missing: { symbol: "Type the ticker.", lo: "Type your entry.", stop: "Type your stop." }, symbol: "", plan: null });
});
