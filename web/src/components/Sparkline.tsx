export function Sparkline({ values }: { values: number[] }) {
  if (values.length < 2) return <svg width="64" height="18" aria-hidden="true" />;
  const top = Math.max(...values), bottom = Math.min(...values), span = top - bottom || 1;
  const points = values.map((value, index) =>
    `${2 + (index * 60) / (values.length - 1)},${top === bottom ? 9 : 16 - ((value - bottom) * 14) / span}`).join(" ");
  return (
    <svg width="64" height="18" viewBox="0 0 64 18" aria-hidden="true">
      <polyline points={points} fill="none" className="stroke-sky" strokeWidth="1.6" strokeLinecap="round"
                strokeLinejoin="round" />
    </svg>
  );
}
