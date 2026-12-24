import { useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { across, dialOf, flagOf, labelsOf, marksOf, read, say, upright, type Dial, type Geometry, type RailRow, type Scale, type Size } from "./railmath";
import { textWidth } from "./labels";
import { Ring } from "./Ring";
import "./rail.css";

type Props = {
  row: RailRow;
  /** "plan": the stop at the left end, the target at the right. "approach": on `dial`, centred on your zone's nearest edge. */
  scale: Scale;
  /** "s" is the drawing alone (the flyout, a 92 px column); "l" is Plan detail's, with a 28 px price. */
  size?: Size;
  /** dialOf(rows), the same one for every rail in the list; without it the rail has its own. */
  dial?: Dial;
  /** A gate is in the way: the zone isn't lit. */
  blocked?: boolean;
  /** The price is the last on your record, not a live one: the marker is hollow. */
  record?: boolean;
  /** Size "l": what stands beside the price instead of its source and age, and its width in px. Where that
   *  has no room it goes under the rail; and a screen reader has it there, as the rail is one drawing to it. */
  aside?: { node: ReactNode; width: number };
} & ({ orientation?: "horizontal"; y?: undefined; height?: undefined } | { orientation: "vertical"; y: (price: number) => number; height: number });

/** px across the rail: the slot, the zone, the two posts, the marker's radius. */
type Build = { h: number; y: number; slot: number; zone: number; stop: number; target: number; r: number; labels: number };
const SMALL: Build = { h: 18, y: 9, slot: 4, zone: 10, stop: 14, target: 14, r: 4.5, labels: 0 };
const BUILD: Record<Scale, Record<Size, Build>> = {
  plan: {
    s: SMALL,
    m: { h: 62, y: 32, slot: 6, zone: 16, stop: 20, target: 20, r: 7, labels: 42 },
    l: { h: 106, y: 68, slot: 8, zone: 24, stop: 32, target: 32, r: 9, labels: 86 },
  },
  approach: {
    s: { ...SMALL, slot: 6, zone: 12 },
    m: { h: 132, y: 66, slot: 14, zone: 38, stop: 34, target: 32, r: 11, labels: 91 },
    l: { h: 132, y: 66, slot: 14, zone: 38, stop: 34, target: 32, r: 11, labels: 91 },
  },
};
const QUIET: Build = { h: 96, y: 38, slot: 11, zone: 26, stop: 22, target: 20, r: 0, labels: 57 }; // approach, no price
const UPRIGHT: Build = { h: 36, y: 18, slot: 11, zone: 28, stop: 22, target: 24, r: 10, labels: 0 };

/** The width of the element `ref` is on, in px; 600 until it has a layout. */
function useWidth() {
  const ref = useRef<HTMLSpanElement>(null);
  const [width, set] = useState(600);
  useLayoutEffect(() => {
    const el = ref.current!;
    const measure = () => el.clientWidth && set(el.clientWidth);
    measure();
    const ro = typeof ResizeObserver === "function" ? new ResizeObserver(measure) : null;
    ro?.observe(el);
    return () => ro?.disconnect();
  }, []);
  return [ref, width] as const;
}

const body = () => (document.documentElement.dataset.os === "windows" ? 14 : 13); // --body

/** A plan's stop, entry zone, target and price on one rail, the same drawing on every surface.
 *  Its words are its accessible name; only the marker moves. */
export function Rail({ row, scale, size = "m", dial, blocked, record, aside, orientation, y, height }: Props) {
  const id = useId().replace(/\W/g, "");
  const [ref, width] = useWidth();
  const r = read(row);
  const up = orientation === "vertical";
  const live = r.v !== null;
  const b = up ? UPRIGHT : scale === "approach" && size !== "s" && !live ? QUIET : BUILD[scale][size];
  const d = dial ?? dialOf([row]);
  const g = up ? upright(r, height, y) : across(r, width, scale, d, size === "s");
  const words = !up && size !== "s";
  const labels = words ? labelsOf(r, g, width, scale, size, body()) : [];
  const flag = words ? flagOf(r, g, width, { scale, size, body: body(), source: row.price.source, age: row.price.age, aside: aside?.width }) : null;
  const line = scale === "plan" ? 20 : 36;
  const h = b.h + (labels.some((l) => l.row) ? line : 0);

  const past = r.where === "stop" || r.where === "target";
  const box = { className: `price-rail ${up ? "approach upright" : scale} ${size}`, "data-where": r.where, role: "img", "aria-label": say(row, { blocked, record }) };
  const rail = (
    <span ref={ref} {...box} style={up ? { width: b.h, height } : { height: h }}>
      <Dial id={id} b={b} g={g} up={up} len={up ? height : width} approach={up || scale === "approach"} marks={up || scale === "plan" || size === "s" ? [] : marksOf(d)}
        slot={live ? "run" : row.price.stale ? "hatched" : "fog"} open={!up && scale === "plan" && r.target === null} lit={live && !past && !blocked} gap={r.where === "out"} />
      {g.price !== null && (
        <svg className={`hand ${past ? `past ${r.where === "stop" ? "breach" : "done"}` : record ? "record" : ""}`} aria-hidden="true"
          style={{ transform: up ? `translateY(${g.price}px)` : `translateX(${(g.price / width) * 100}%)` }}>
          <g transform={up ? `translate(${b.y} ${height})` : `translate(${width} ${b.y})`}>
            {(up || scale === "approach") && size !== "s" && !past && !record && (
              <>
                <circle className="bloom" r={b.r * 3.4} fill={`url(#${id}b)`} />
                <circle className="halo" r={b.r * 1.5} />
              </>
            )}
            {flag && <line className="stem" y1={(flag.over ? (flag.big ? 34 : 22) : scale === "approach" ? 5 : 3) - b.y} y2={-b.r} />}
            {past ? <rect className="disc" x={-b.r} y={-b.r} width={2 * b.r} height={2 * b.r} rx={b.r * 0.4} /> : <circle className="disc" r={b.r} />}
            {(up || scale === "approach") && size !== "s" && !record && <circle className="jewel" r="3" />}
          </g>
        </svg>
      )}
      {flag && (
        <span className={`flag${flag.big ? " big" : ""}${flag.flip ? " flip" : ""}${live ? "" : " none"}`} style={{ left: flag.left, width: flag.w }}>
          <b>{r.price}</b>
          {flag.note && <span className={r.where === "stop" ? "note breach" : "note"}>{r.detail}</span>}
          {flag.meta && (aside?.node ?? (
            <span className="from">
              {row.price.source} <Ring fill={row.price.ring} blind={row.price.blind} /> {row.price.age}
            </span>
          ))}
        </span>
      )}
      {labels.map((l) => (
        <span key={l.key} className={`lab ${l.key}${l.end ? " end" : ""}`} style={{ left: l.left, width: l.w, top: b.labels + l.row * line }}>
          {l.text && <b>{l.text}</b>}
          {l.word && <span>{l.word}</span>}
        </span>
      ))}
    </span>
  );
  return aside ? (
    <>
      {rail}
      <div className={flag?.meta ? "sr-only" : "aside-under"}>{aside.node}</div>
    </>
  ) : rail;
}

/** The part that stands still. Drawn along the rail and across it, so one drawing serves both ways up. */
function Dial({ id, b, g, up, len, approach, marks, slot, open, lit, gap }: { id: string; b: Build; g: Geometry; up: boolean; len: number; approach: boolean; marks: ReturnType<typeof marksOf>; slot: "run" | "hatched" | "fog"; open: boolean; lit: boolean; gap: boolean }) {
  const bar = (className: string, p: number, q: number, thick: number, rest: object = {}) => {
    const [a, l, c] = [Math.min(p, q), Math.abs(q - p), b.y - thick / 2];
    return <rect className={className} {...(up ? { x: c, y: a, width: thick, height: l } : { x: a, y: c, width: l, height: thick })} {...rest} />;
  };
  const line = (className: string, at: number, from: number, to: number) => <line className={className} {...(up ? { y1: at, y2: at, x1: from, x2: to } : { x1: at, x2: at, y1: from, y2: to })} />;
  const post = (className: string, at: number, size: number) => line(className, at, b.y - size / 2, b.y + size / 2);
  const small = b.h === 18;
  const thick = slot === "run" ? b.slot : slot === "fog" && approach && !small ? 18 : Math.max(b.slot, 10);
  const tilt = up ? { x1: 0, x2: 0, y1: 0, y2: 1 } : {}; // a gradient along the rail
  return (
    <svg className={`dial${open ? " open" : ""}`} aria-hidden="true">
      <defs>
        <linearGradient id={`${id}g`} {...(up ? {} : { x1: 0, x2: 0, y1: 0, y2: 1 })}>
          <stop offset="0" stopColor="var(--channel-deep)" />
          <stop offset=".55" stopColor="var(--channel)" />
        </linearGradient>
        <linearGradient id={`${id}f`} {...tilt}>
          {[0.15, 0.9, 0.45, 1, 0.35, 0.8, 0.1].map((o, i) => <stop key={i} offset={i / 6} stopColor="var(--rail-fog)" stopOpacity={o} />)}
        </linearGradient>
        <radialGradient id={`${id}b`}>
          <stop offset="0" stopColor="var(--bloom)" />
          <stop offset="1" stopColor="var(--bloom)" stopOpacity="0" />
        </radialGradient>
        <pattern id={`${id}h`} width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="1.5" height="5" fill="var(--mark)" />
        </pattern>
      </defs>
      {approach && !up && bar("bed", 0.5, len - 0.5, b.slot, { rx: b.slot / 2 })}
      {bar(slot, g.stop, g.end, thick, { rx: approach ? 3 : 0, fill: `url(#${id}${{ run: "g", hatched: "h", fog: "f" }[slot]})` })}
      {marks.map(({ at, tall }) => {
        const x = at * len;
        return x > (g.cut.stop ?? 4) && x < (g.cut.target ?? len - 4) && <g key={at}>{line("mark", x, b.y + b.slot / 2 + 3.5, b.y + b.slot / 2 + (tall ? 10.5 : 6.5))}</g>;
      })}
      {g.far !== g.entry && bar(`zone${lit ? "" : " off"}`, g.far, g.entry, b.zone)}
      {[g.far, g.entry].map((x, i) => (i === 0 && g.far === g.entry ? null : <g key={i}>{post(`edge${lit ? "" : " off"}`, x, b.zone)}</g>))}
      {Object.values(g.cut).map((x) => (
        <g key={x} transform={`translate(${x} ${b.y})`}>
          <path className="gone" strokeWidth={small ? 3 : 7} d={small ? "M-1 5L1 -5" : `M-3 ${b.slot / 2 + 4}L3 ${-b.slot / 2 - 4}`} />
          <path className="mark" d={small ? "M-3.5 5L-1.5 -5M1.5 5L3.5 -5" : `M-7 ${b.slot / 2 + 3}L-1 ${-b.slot / 2 - 3}M1 ${b.slot / 2 + 3}L7 ${-b.slot / 2 - 3}`} />
        </g>
      ))}
      {post("stop", g.stop + (up || approach ? 0 : 1.5), b.stop)}
      {g.target !== null && post("target", g.target - (up || approach ? 0 : 0.75), b.target)}
      {gap && bar("still", g.edge, g.price!, small ? 2 : approach ? 6 : b.slot / 3 + 0.2)}
      {approach && post("near", g.edge, b.zone + (small ? 4 : 8))}
    </svg>
  );
}

/** The approach look's scale, over a list of rails that share `dial`: percent of price from your entry. */
export function RailScale({ dial }: { dial: Dial }) {
  const [ref, width] = useWidth();
  const size = body();
  const zero = { x: (dial.stop / (dial.stop + dial.target)) * width, text: "Your entry" };
  const half = (text: string) => (textWidth(text, true) * size) / 22;
  const marks = marksOf(dial)
    .filter((m) => m.text)
    .map((m) => ({ x: m.at * width, text: m.text! }))
    .filter((m) => Math.abs(m.x - zero.x) > half(m.text) + half(zero.text) + 8 && m.x >= half(m.text) && m.x + half(m.text) <= width);
  return (
    <span ref={ref} className="price-scale" aria-hidden="true">
      {marks.map((m) => <span key={m.x} style={{ left: m.x }}>{m.text}</span>)}
      <b style={{ left: zero.x }}>{zero.text}</b>
    </span>
  );
}
