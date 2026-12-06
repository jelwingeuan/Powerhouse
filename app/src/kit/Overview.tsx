import { useState, type PointerEvent } from "react";
import { selection, useSelection } from "./selection";
import "./kit.css";

/**
 * The overview strip under a time chart: the whole span as a thin line, the shown range as
 * a box. Drag across it to choose the range shown above; double-click resets. The chart's
 * own keys (+ − 0) do the same without a pointer.
 */
export function Overview({ xs, ys, full, right, label }: { xs: number[]; ys: (number | null)[]; full: [number, number]; right: number; label: string }) {
  const { range } = useSelection();
  const [drag, setDrag] = useState<[number, number] | null>(null);
  const span = full[1] - full[0] || 1;
  const px = (x: number) => ((x - full[0]) / span) * 100;
  const ok = ys.filter((v): v is number => v !== null);
  const [lo, hi] = [Math.min(...ok), Math.max(...ok)];
  const py = (v: number) => (hi === lo ? 50 : 90 - ((v - lo) / (hi - lo)) * 80);
  let d = "";
  xs.forEach((x, i) => {
    const v = ys[i];
    if (v !== null) d += `${d && ys[i - 1] !== null ? "L" : "M"}${px(x).toFixed(2)} ${py(v).toFixed(2)}`;
  });
  const at = (e: PointerEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    return full[0] + ((e.clientX - r.left) / (r.width || 1)) * span;
  };
  const shown = drag ? [Math.min(...drag), Math.max(...drag)] : (range ?? full);
  return (
    <div
      className="kit-overview"
      style={{ marginRight: right }}
      role="img"
      aria-label={label}
      onPointerDown={(e) => {
        e.currentTarget.setPointerCapture?.(e.pointerId);
        setDrag([at(e), at(e)]);
      }}
      onPointerMove={(e) => drag && setDrag([drag[0], at(e)])}
      onPointerUp={() => {
        if (drag) {
          const [a, b] = [Math.max(full[0], Math.min(...drag)), Math.min(full[1], Math.max(...drag))];
          selection.set({ range: b - a > span / 100 && b - a < span ? [a, b] : null });
        }
        setDrag(null);
      }}
      onDoubleClick={() => selection.set({ range: null })}
    >
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        <path className="kit-line thin" d={d} />
      </svg>
      <div className="kit-brush" style={{ left: `${px(shown[0])}%`, width: `${px(shown[1]) - px(shown[0])}%` }} />
    </div>
  );
}
