import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, test } from "vitest";
import regular from "../contracts/today.regular.json";
import { Rail, RailScale } from "./Rail";
import css from "./rail.css?raw";
import { dialOf, type RailRow } from "./railmath";

afterEach(cleanup);
const [NVDA, BTC, ETH, TSLA] = regular.closest as RailRow[];
const at = (row: RailRow, value: number): RailRow => ({ ...row, price: { ...row.price, value, text: `${value}`, stale: false, blind: false } });
const draw = (ui: React.ReactElement) => {
  const view = render(ui);
  return { ...view, rail: view.getByRole("img") };
};
const SCALES = ["plan", "approach"] as const;

describe.each(SCALES)("the rail, scale %s", (scale) => {
  test("a live price: a lit zone, the gap, one marker, and the words with source and age", () => {
    const { rail } = draw(<Rail row={NVDA} scale={scale} />);
    expect(rail.getAttribute("aria-label")).toContain("0.68 above your zone");
    expect(rail.querySelector(".run")).toBeTruthy();
    expect(rail.querySelector(".zone")!.classList.contains("off")).toBe(false);
    expect(rail.querySelector(".still")).toBeTruthy();
    expect(rail.querySelectorAll(".hand circle.disc")).toHaveLength(1);
    expect(rail.querySelector(".flag")!.textContent).toBe("141.88Finnhub  4s");
    expect(rail.querySelector(".lab.stop")!.textContent).toBe("137.80Stop");
  });

  test("blocked: the zone is hollow, the price stands", () => {
    const { rail } = draw(<Rail row={NVDA} scale={scale} blocked />);
    expect(rail.querySelector(".zone.off")).toBeTruthy();
    expect(rail.querySelector(".hand")).toBeTruthy();
    expect(rail.getAttribute("aria-label")).toMatch(/^Blocked\. /);
  });

  test("stale is hatched, blind is fog; neither has a marker or a lit zone", () => {
    const stale = draw(<Rail row={ETH} scale={scale} />).rail;
    expect([stale.querySelector(".hatched"), stale.querySelector(".hand"), stale.querySelector(".fog")].map(Boolean)).toEqual([true, false, false]);
    expect(stale.textContent).toContain("Stale price");
    expect(stale.textContent).toContain("No target set");
    expect(stale.querySelector("line.target")).toBeNull();
    expect(stale.querySelector(".zone")).toBeNull(); // one entry price: an edge, no band
    cleanup();
    const blind = draw(<Rail row={TSLA} scale={scale} />).rail;
    expect([blind.querySelector(".hatched"), blind.querySelector(".hand"), blind.querySelector(".fog")].map(Boolean)).toEqual([false, false, true]);
    expect(blind.querySelector(".zone.off")).toBeTruthy();
  });

  test("past the stop is red and square, past the target square in ink; both say how far", () => {
    const stop = draw(<Rail row={at(BTC, 92500)} scale={scale} />).rail;
    expect(stop.querySelector(".hand.breach rect.disc")).toBeTruthy();
    expect(stop.querySelector(".flag .breach")!.textContent).toBe("500.00 past your stop");
    expect(stop.querySelector(".zone.off")).toBeTruthy();
    cleanup();
    const target = draw(<Rail row={at(NVDA, 147.5)} scale={scale} />).rail;
    expect(target.querySelector(".hand.done rect.disc")).toBeTruthy();
    expect(target.querySelector(".breach")).toBeNull();
    expect(target.textContent).toContain("1.00 past your target");
  });

  test("small: the drawing alone, with the same name", () => {
    const { rail } = draw(<Rail row={NVDA} scale={scale} size="s" />);
    expect(rail.textContent).toBe("");
    expect(rail.getAttribute("aria-label")).toContain("Price 141.88");
    expect(rail.style.height).toBe("18px");
  });
});

test("a moved price slides the marker by its transform; the number is the new one at once", () => {
  const { rail, rerender } = draw(<Rail row={NVDA} scale="plan" />);
  const hand = rail.querySelector<SVGElement>(".hand")!;
  const before = hand.style.transform;
  rerender(<Rail row={at(NVDA, 144)} scale="plan" />);
  expect(rail.querySelector(".hand")).toBe(hand); // the same element, so the transition runs
  expect(hand.style.transform).not.toBe(before);
  expect(hand.style.transform).toMatch(/^translateX\([\d.]+%\)$/);
  expect(rail.querySelector(".flag b")!.textContent).toBe("144");
});

test("only the marker moves, and only when motion is welcome", () => {
  const moving = css.match(/(transition|animation)\s*:/g);
  expect(moving).toHaveLength(1);
  expect(css).toMatch(/@media \(prefers-reduced-motion: no-preference\) \{\s*\.price-rail \.hand \{ transition: transform 300ms var\(--ease-spring\); \}\s*\}/);
});

test("upright, it joins a chart's axis: the caller's y, no words of its own", () => {
  const y = (v: number) => (101000 - v) / 25;
  const { rail } = draw(<Rail row={BTC} scale="approach" orientation="vertical" y={y} height={400} />);
  expect(rail.querySelector("line.stop")!.getAttribute("y1")).toBe("320");
  expect(rail.querySelector("line.target")!.getAttribute("y1")).toBe("40");
  expect(rail.querySelector<SVGElement>(".hand")!.style.transform).toBe("translateY(180px)");
  expect(rail.textContent).toBe("");
});

test("a target beyond the shared dial gets a broken end; on the plan scale it never does", () => {
  const dial = dialOf([NVDA, BTC, ETH, TSLA]);
  expect(draw(<Rail row={TSLA} scale="approach" dial={dial} />).rail.querySelectorAll(".gone")).toHaveLength(1);
  cleanup();
  expect(draw(<Rail row={TSLA} scale="plan" dial={dial} />).rail.querySelector(".gone")).toBeNull();
});

test("a last price on the record is a hollow marker, said as not live", () => {
  const { rail } = draw(<Rail row={NVDA} scale="plan" size="l" record aside={{ node: <em>37m ago</em>, width: 60 }} />);
  expect(rail.querySelector(".hand.record")).toBeTruthy();
  expect(rail.getAttribute("aria-label")).toContain("not live");
  expect(rail.querySelector(".flag em")!.textContent).toBe("37m ago");
  expect(rail.querySelector(".from")).toBeNull();
});

test("two rails on a page never share a gradient", () => {
  const { container } = render(<><Rail row={NVDA} scale="plan" /><Rail row={BTC} scale="plan" /></>);
  const ids = [...container.querySelectorAll("[id]")].map((e) => e.id);
  expect(new Set(ids).size).toBe(ids.length);
});

test("the dial's header says percent from your entry, clear of each other", () => {
  const { container } = render(<RailScale dial={dialOf([NVDA, BTC, ETH, TSLA])} />);
  expect(container.textContent).toBe("2%2%4%Your entry");
});
