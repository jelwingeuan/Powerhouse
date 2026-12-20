import { describe, expect, test } from "vitest";
import regular from "../contracts/today.regular.json";
import { across, dialOf, flagOf, labelsOf, marksOf, read, say, upright, type Label, type RailRow, type Scale } from "./railmath";

const [NVDA, BTC, ETH, TSLA] = regular.closest as RailRow[];
/** The row at a live price. */
const at = (row: RailRow, value: number, over: Partial<RailRow> = {}): RailRow => ({
  ...row,
  price: { ...row.price, value, text: value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }), stale: false, blind: false, age: "4s" },
  ...over,
});
const BIG = at(BTC, 1_240_000.12, { stop: 1_100_000.11, entry: 1_234_567.89, zone: { lo: 1_204_567.89, hi: 1_234_567.89 }, target: 1_534_567.89 });

const STATES: Record<string, RailRow> = {
  "long, above the zone": NVDA,
  "long, below the zone": at(NVDA, 139.2),
  "long, in the zone": at(NVDA, 140.9),
  "long, past the stop": at(BTC, 92_500),
  "long, past the target": at(NVDA, 147.5),
  "short, below the zone": at(TSLA, 247.2),
  "short, above the zone": at(TSLA, 254),
  "short, past the stop": at(TSLA, 259.3),
  "short, past the target": at(TSLA, 229),
  "stale, one entry price, no target": ETH,
  "no price source": TSLA,
  "live, no target": at(ETH, 3_580),
  "live, no target, price far off": at(ETH, 900),
  "very long prices": BIG,
  "very long prices, past the stop": at(BIG, 900_000.12),
  "a target a world away": at(NVDA, 142, { target: 4_200 }),
  "a stop a world away": at(NVDA, 90, { stop: 4 }),
  "a zone a hair off the stop": at(NVDA, 138.4, { entry: 138, zone: { lo: 137.9, hi: 138 } }),
  "a zone as wide as the plan": at(NVDA, 142, { entry: 146.4, zone: { lo: 137.9, hi: 146.4 } }),
  "stop, entry and target all one price": at(NVDA, 100, { stop: 100, entry: 100, target: 100, zone: { lo: 100, hi: 100 } }),
};
const DIAL = dialOf([NVDA, BTC, ETH, TSLA]);
const SCALES: Scale[] = ["plan", "approach"];

/** What overlaps or leaves 0–width, in words; empty when the row is clean. */
function wrong(labels: Pick<Label, "left" | "w" | "row">[], width: number): string[] {
  return labels.flatMap((l, i) => [
    ...(l.left < -0.01 || l.left + l.w > width + 0.01 ? [`${i} leaves the frame`] : []),
    ...labels.slice(i + 1).filter((o) => o.row === l.row && l.left < o.left + o.w && o.left < l.left + l.w).map(() => `${i} touches the next`),
  ]);
}

describe("what a row says", () => {
  test("the distance is percent of price, from the zone's nearest edge", () => {
    expect([NVDA, at(NVDA, 139.2), at(NVDA, 140.9), at(TSLA, 247.2)].map(read).map((r) => [r.distance, r.detail])).toEqual([
      ["0.48%", "0.68 above your zone"],
      ["0.93%", "1.30 below your zone"],
      ["In your zone", ""],
      ["1.13%", "2.80 below your zone"],
    ]);
    expect(read(at(ETH, 3_580)).detail).toBe("20.00 below your entry");
    expect(read(at(ETH, 3_600)).distance).toBe("At your entry");
  });

  test("past the stop or the target it states the true distance, for a short too", () => {
    expect(read(STATES["long, past the stop"])).toMatchObject({ where: "stop", distance: "0.54%", detail: "500.00 past your stop" });
    expect(read(STATES["long, past the target"])).toMatchObject({ where: "target", distance: "0.68%", detail: "1.00 past your target" });
    expect(read(STATES["short, past the stop"])).toMatchObject({ where: "stop", detail: "1.30 past your stop" });
    expect(read(STATES["short, past the target"])).toMatchObject({ where: "target", detail: "1.00 past your target" });
  });

  test("a zone in hand is used; without it the rail's fractions give the same one; a single price stays single", () => {
    for (const row of [NVDA, BTC, TSLA]) {
      const old = { ...row, zone: undefined };
      expect(read(old).far).toBe(read(row).far);
      expect(read(old).entryText).toBe(read(row).entryText);
    }
    expect(read({ ...ETH, zone: undefined }).entryText).toBe("3,600.00");
    // Cut off at the stop, the fraction says nothing: the one entry price.
    expect(read({ ...NVDA, zone: undefined, rail: { pos: 0, entry_lo: 0, entry_hi: 0.4 } }).entryText).toBe("141.20");
  });

  test("a price under a cent keeps the decimals that tell its levels apart", () => {
    const r = read(at(NVDA, 0.0000123, { stop: 0.00001, entry: 0.000012, zone: { lo: 0.0000115, hi: 0.000012 }, target: 0.00002 }));
    expect([r.stopText, r.entryText, r.detail]).toEqual(["0.0000100", "0.0000115 to 0.0000120", "0.0000003 above your zone"]);
  });

  test("the accessible name has every fact on the rail", () => {
    expect(say(NVDA, { blocked: true })).toBe(
      "Blocked. NVDA, long. Price 141.88, 0.48%, 0.68 above your zone. Stop 137.80, entry zone 140.50 to 141.20, target 146.50. Finnhub, 4 seconds old",
    );
    expect(say(ETH)).toBe("ETH-USD, short, stop above. Stale price, distance not known. Stop 3,700.00, entry 3,600.00, no target set. Coinbase, 41 seconds old");
    expect(say(BTC, { record: true })).toContain("Last price on your record, not live 96,500.00");
    expect(say({ ...NVDA, price: { ...NVDA.price, value: null, text: "— feed blind", blind: true, age: "" } })).toContain("Feed blind, distance not known");
  });
});

describe("where things sit", () => {
  test("plan: the stop is at the left end and the target at the right, long or short", () => {
    for (const row of [NVDA, at(TSLA, 247.2)]) expect(across(read(row), 400, "plan", DIAL)).toMatchObject({ stop: 0, target: 400 });
    const g = across(read(at(TSLA, 244)), 400, "plan", DIAL);
    expect(g.price).toBeCloseTo(200); // halfway from 258 to 230
    expect(g.far).toBeLessThan(g.entry);
  });

  test("approach: the zone's nearest edge is at one place on every rail, on whichever side the price is", () => {
    const zero = (DIAL.stop / (DIAL.stop + DIAL.target)) * 600;
    for (const row of Object.values(STATES)) expect(across(read(row), 600, "approach", DIAL).edge).toBeCloseTo(zero);
    expect(across(read(NVDA), 600, "approach", DIAL).price).toBeGreaterThan(zero);
    expect(across(read(at(NVDA, 139.2)), 600, "approach", DIAL).price).toBeLessThan(zero);
  });

  test("approach: the same percent is the same length on every rail", () => {
    const [a, b] = [NVDA, BTC].map(read).map((r) => ({ r, g: across(r, 600, "approach", DIAL) }));
    const perPercent = ({ r, g }: typeof a) => (g.price! - g.edge) / (((r.v! - r.edge) / r.v!) * 100);
    expect(perPercent(a)).toBeCloseTo(perPercent(b));
  });

  test("an end beyond the dial breaks off, and a price out there sits past the break, not at the end", () => {
    const g = across(read(TSLA), 600, "approach", DIAL);
    expect(g.cut).toEqual({ target: 560 });
    expect(g.target).toBe(598);
    const far = across(read(at(NVDA, 300, { target: 420 })), 600, "approach", DIAL);
    expect(far.price).toBeGreaterThan(far.cut.target!);
    expect(far.price).toBeLessThan(far.target!);
    const low = across(read(STATES["a stop a world away"]), 600, "approach", DIAL);
    expect(low.price).toBeLessThan(low.cut.stop!);
    expect(low.price).toBeGreaterThan(low.stop);
  });

  test("plan: past an end the marker parks on it", () => {
    for (const name of ["long, past the stop", "short, past the stop"]) {
      const g = across(read(STATES[name]), 600, "plan", DIAL);
      expect(g.price).toBe(g.stop);
    }
    for (const name of ["long, past the target", "short, past the target"]) {
      const g = across(read(STATES[name]), 600, "plan", DIAL);
      expect(g.price).toBe(g.target);
    }
  });

  test("approach: past an end the marker is at its own percent; beyond the dial, behind a break", () => {
    const near = across(read(at(NVDA, 137)), 600, "approach", DIAL); // 0.58% past the stop, the dial has room
    expect(near.cut).toEqual({});
    expect(near.stop - near.price!).toBeCloseTo(((0.8 / 137) * 100 * 600) / 8);
    const gone = across(read(at(BTC, 61_916.99)), 600, "approach", DIAL);
    expect(gone.price).toBeLessThan(gone.cut.stop!);
    expect(gone.cut.stop!).toBeLessThan(gone.stop);
    const up = across(read(at(NVDA, 190)), 600, "approach", DIAL);
    expect(up.price).toBeGreaterThan(up.cut.target!);
    expect(up.cut.target!).toBeGreaterThan(up.target!);
    // The post is beyond the dial as well: the break comes after both.
    const both = across(read(at(NVDA, 60, { stop: 90 })), 600, "approach", DIAL);
    expect(both.price).toBeLessThan(both.stop);
    expect(both.stop).toBeLessThan(both.cut.stop!);
  });

  test.each(Object.entries(STATES))("%s: everything stays on the rail, at any width", (_, row) => {
    for (const scale of SCALES)
      for (const width of [92, 176, 320, 600, 1200]) {
        const { cut, ...g } = across(read(row), width, scale, dialOf([row]), width < 200);
        for (const x of [...Object.values(g), ...Object.values(cut)])
          if (x !== null) {
            expect(x).toBeGreaterThanOrEqual(0);
            expect(x).toBeLessThanOrEqual(width);
          }
      }
  });

  test("upright: every level sits at the chart's own y, and a price past the stop keeps its level", () => {
    const y = (v: number) => (101_000 - v) / 25; // 91,000 at 400
    expect(upright(read(BTC), 400, y)).toEqual({ stop: 320, target: 40, end: 40, far: 240, entry: 200, edge: 200, price: 180, cut: {} });
    expect(upright(read(at(BTC, 92_500)), 400, y).price).toBe(340);
    expect(upright(read(at(BTC, 50_000)), 400, y).price).toBe(400);
  });
});

describe("the shared dial", () => {
  test("it holds every stop and every live target, to the next half percent", () => {
    expect(DIAL).toEqual({ stop: 3.5, target: 4.5 });
  });

  test("one plan a world away breaks off instead of squashing the others; one alone is shown whole", () => {
    const d = dialOf([NVDA, BTC, at(NVDA, 142, { target: 4_200 })]);
    expect(d.target).toBe(4.5);
    expect(dialOf([at(NVDA, 100, { target: 180, entry: 100, zone: { lo: 99, hi: 100 }, stop: 98 })]).target).toBeGreaterThan(80);
  });

  test("a plan past its stop doesn't squeeze the others; alone it still has a dial", () => {
    const gone = at(BTC, 61_916.99);
    expect(dialOf([NVDA, gone, ETH, TSLA])).toEqual(dialOf([NVDA, ETH, TSLA]));
    expect(dialOf([gone]).target).toBeGreaterThan(5);
    expect(dialOf([gone, TSLA])).toEqual(dialOf([TSLA, gone])); // no other price: it counts
  });

  test("neither side is under a quarter of the other, and no rows is still a dial", () => {
    const d = dialOf([at(NVDA, 100, { target: 180, entry: 100, zone: { lo: 99, hi: 100 }, stop: 98 })]);
    expect(d.stop).toBe(d.target / 4);
    expect(dialOf([])).toEqual({ stop: 1, target: 1 });
  });

  test("its marks are whole steps with a label, 0 left out, and the label is the distance", () => {
    expect(marksOf(DIAL).filter((m) => m.text).map((m) => m.text)).toEqual(["2%", "2%", "4%"]);
    expect(marksOf(DIAL).some((m) => Math.abs(m.at - 3.5 / 8) < 1e-9)).toBe(false);
    for (const d of [{ stop: 0.5, target: 0.5 }, { stop: 16.5, target: 66 }, { stop: 1, target: 2 }]) {
      const said = marksOf(d).filter((m) => m.text);
      expect(said.length).toBeGreaterThan(0);
      expect(new Set(said.filter((m) => m.at > d.stop / (d.stop + d.target)).map((m) => m.text)).size).toBe(said.filter((m) => m.at > d.stop / (d.stop + d.target)).length);
      expect(marksOf(d).every((m) => m.at >= 0 && m.at <= 1)).toBe(true);
    }
  });
});

describe("the words", () => {
  const WIDTHS = [170, 240, 300, 360, 420, 480, 560, 640, 800, 1200];
  const put = (row: RailRow, width: number, scale: Scale, size: "m" | "l", dial = DIAL, body = 13) => {
    const r = read(row);
    const g = across(r, width, scale, dial);
    return { r, g, labels: labelsOf(r, g, width, scale, size, body), flag: flagOf(r, g, width, { scale, size, body, source: row.price.source, age: row.price.age }) };
  };

  test.each(Object.entries(STATES))("%s: no label touches another or leaves the frame", (_, row) => {
    for (const scale of SCALES)
      for (const size of ["m", "l"] as const)
        for (const width of WIDTHS)
          for (const body of [13, 14])
            for (const dial of [DIAL, dialOf([row])]) {
              const { labels, flag } = put(row, width, scale, size, dial, body);
              expect({ scale, size, width, wrong: wrong([...labels, { ...flag, row: -1 }], width) }).toEqual({ scale, size, width, wrong: [] });
              if (width >= 300) expect(labels.map((l) => l.key).sort()).toEqual(["entry", "stop", "target"]);
            }
  });

  test("that check fails on labels left where they would like to be", () => {
    // Each at its own level, none moved: the zone a hair off the stop puts three on one spot.
    const { g, labels } = put(STATES["a zone a hair off the stop"], 600, "approach", "m");
    const wished = labels.map((l) => ({ ...l, left: l.key === "stop" ? g.stop - 2 : l.key === "entry" ? g.edge - 8 - l.w : g.target! - l.w / 2 }));
    expect(wrong(wished, 600)).toContain("0 touches the next");
    expect(wrong([{ left: -3, w: 40, row: 0 }], 600)).toEqual(["0 leaves the frame"]);
    expect(wrong([{ left: 580, w: 40, row: 0 }], 600)).toEqual(["0 leaves the frame"]);
  });

  test("with room, each label is at its own level and the entry's ends at its edge", () => {
    const { g, labels } = put(NVDA, 900, "approach", "m");
    expect(labels.find((l) => l.key === "stop")!.left).toBeCloseTo(g.stop - 2);
    const entry = labels.find((l) => l.key === "entry")!;
    expect(entry.left + entry.w).toBeCloseTo(g.edge - 8);
  });

  test("a zone on the far side of the line has its words there too", () => {
    for (const row of [at(NVDA, 139.2), at(BTC, 92_500)]) {
      const { g, labels } = put(row, 900, "approach", "m");
      expect(g.entry).toBeGreaterThan(g.edge);
      expect(labels.find((l) => l.key === "entry")).toMatchObject({ left: g.edge + 8, end: false });
    }
  });

  test("short of room, the stop's label makes way: the entry's words never cross the line", () => {
    const { g, labels } = put(NVDA, 486, "approach", "m", dialOf([NVDA, at(BTC, 61_916.99), ETH, TSLA]));
    const [stop, entry] = labels;
    expect(entry.left + entry.w).toBe(g.edge - 8);
    expect(stop.left).toBeLessThan(g.stop - 2);
  });

  test("short of room, plan drops the words, approach a trailing .00, then the entry takes a second row", () => {
    expect(put(NVDA, 320, "plan", "m").labels.map((l) => l.word)).toEqual(["", "", ""]);
    expect(put(BTC, 560, "approach", "m").labels.map((l) => l.text)).toEqual(["93,000", "95,000 to 96,000", "100,000"]);
    expect(put(BIG, 320, "plan", "m").labels.map((l) => [l.key, l.row])).toEqual([["stop", 0], ["target", 0], ["entry", 1]]);
  });

  test("the price stands clear of its stem, on the side with room, and sheds source and age before itself", () => {
    const right = put(NVDA, 600, "plan", "m");
    expect(right.flag).toMatchObject({ flip: false, meta: true, over: false });
    expect(right.flag.left).toBeGreaterThan(right.g.price!);
    const left = put(at(NVDA, 146), 600, "plan", "m");
    expect(left.flag.flip).toBe(true);
    expect(left.flag.left + left.flag.w).toBeLessThan(left.g.price!);
    // Below the zone on the dial it keeps off the line at the zone's edge while it can.
    expect(put(at(NVDA, 139.2), 1200, "approach", "m").flag.flip).toBe(true);
    expect(put(NVDA, 360, "approach", "m").flag).toMatchObject({ flip: false, meta: false }); // and sheds its source before it crosses it
    expect(put(BIG, 180, "approach", "m").flag).toMatchObject({ meta: false, over: true });
    expect(put(BIG, 170, "approach", "m").flag.big).toBe(false);
  });

  test("past an end the flag carries the true distance", () => {
    expect(put(STATES["long, past the stop"], 600, "plan", "m").flag.note).toBe(true);
    expect(put(STATES["long, past the target"], 600, "approach", "m").flag.note).toBe(true);
  });
});
