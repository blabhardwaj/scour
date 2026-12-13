const FILLED: Record<string, number> = { high: 3, medium: 2, low: 1 };

export function ConfidenceSignal({ level }: { level: string }) {
  const filled = FILLED[level.toLowerCase()] ?? 0;
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <svg width="14" height="12" viewBox="0 0 14 12" aria-hidden="true">
        {[14, 9, 4].map((width, index) => (
          <rect key={width} y={index * 4.8} width={width} height="2.4" rx="1.2"
                className={index < filled ? "fill-navy" : "fill-track"} />
        ))}
      </svg>
      <span className="text-xs text-muted">{level.charAt(0).toUpperCase() + level.slice(1).toLowerCase()}</span>
    </span>
  );
}
