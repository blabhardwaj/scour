export function Logo({ size = 24 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect x="4" y="8" width="20" height="3.5" rx="1.75" fill="#102A78" />
      <rect x="4" y="14.25" width="13" height="3.5" rx="1.75" fill="#102A78" />
      <rect x="4" y="20.5" width="6" height="3.5" rx="1.75" fill="#102A78" />
      <circle cx="25" cy="22.25" r="2.5" fill="#67CFFF" />
    </svg>
  );
}
