import { useEffect, useState, type KeyboardEvent } from "react";

/**
 * One Tab stop per grid (roving tabindex): arrows move between cells, Home and End go to the
 * row's ends, Enter or Space opens the cell. Cells carry data-rc="row|col".
 */
export function useRoving(first: string, chart: unknown) {
  const [active, setActive] = useState<string | null>(null);
  useEffect(() => setActive(null), [chart]);
  const cur = active ?? first;
  const key = (e: KeyboardEvent<HTMLElement>) => {
    const from = (e.target as HTMLElement).closest<HTMLElement>("[data-rc]");
    if (!from || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"].includes(e.key)) return;
    const [r, c] = from.dataset.rc!.split("|").map(Number);
    const all = [...e.currentTarget.querySelectorAll<HTMLElement>("[data-rc]")];
    const rowOf = (k: number) => all.filter((x) => x.dataset.rc!.startsWith(`${k}|`));
    const col = (x: HTMLElement) => Number(x.dataset.rc!.split("|")[1]);
    const row = rowOf(r);
    let to: HTMLElement | undefined;
    if (e.key === "Home") to = row[0];
    else if (e.key === "End") to = row[row.length - 1];
    else if (e.key === "ArrowLeft" || e.key === "ArrowRight") to = row[row.indexOf(from) + (e.key === "ArrowLeft" ? -1 : 1)];
    else {
      const rows = [...new Set(all.map((x) => Number(x.dataset.rc!.split("|")[0])))].sort((p, q) => p - q);
      const k = rows[rows.indexOf(r) + (e.key === "ArrowUp" ? -1 : 1)];
      const next = k === undefined ? [] : rowOf(k);
      to = [...next].reverse().find((x) => col(x) <= c) ?? next[0];
    }
    e.preventDefault();
    if (to) {
      to.focus();
      setActive(to.dataset.rc!);
    }
  };
  return { cur, go: setActive, key };
}
