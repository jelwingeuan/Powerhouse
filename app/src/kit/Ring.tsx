/** The freshness ring: fills toward the stale limit; dashed when the feed is blind. */
export function Ring({ fill, blind }: { fill: number; blind?: boolean }) {
  const c = 2 * Math.PI * 4;
  return (
    <svg className={`ring${blind ? " dashed" : ""}${fill > 0.5 ? " ageing" : ""}`} viewBox="0 0 10 10" aria-hidden="true">
      <circle cx="5" cy="5" r="4" className="track" />
      {!blind && (
        <circle cx="5" cy="5" r="4" className="fill" strokeDasharray={`${Math.min(fill, 1) * c} ${c}`} transform="rotate(-90 5 5)" />
      )}
    </svg>
  );
}
