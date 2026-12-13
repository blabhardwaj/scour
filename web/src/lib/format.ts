import type { Schemas } from "@/api/client";

const PERIODS: Record<string, string> = { "1 YEAR": "a year", "1 MONTH": "a month", "1 HOUR": "an hour" };
const SYMBOLS: Record<string, string> = { INR: "₹", USD: "$" };

function amount(value: number, currency: string, interval: string, round: (n: number) => number) {
  if (interval === "1 YEAR" && currency === "INR" && value >= 100_000) return `${round(value / 100_000)}`;
  if (interval === "1 YEAR" && value >= 1000) return `${round(value / 1000)}`;
  return round(value).toLocaleString("en-IN");
}

function unitOf(currency: string, interval: string, value: number) {
  return interval !== "1 YEAR" ? "" : currency === "INR" && value >= 100_000 ? " L" : value >= 1000 ? "k" : "";
}

export function payRange(currency: string, interval: string, lower: number, upper: number) {
  if (lower === upper) return payValue(currency, interval, lower);
  const symbol = SYMBOLS[currency] ?? `${currency} `;
  const low = amount(lower, currency, interval, Math.floor), high = amount(upper, currency, interval, Math.ceil);
  return `${symbol}${low === high ? low : `${low}–${high}`}${unitOf(currency, interval, lower)} ${PERIODS[interval] ?? ""}`.trim();
}

export function payValue(currency: string, interval: string, value: number) {
  const symbol = SYMBOLS[currency] ?? `${currency} `;
  return `${symbol}${amount(value, currency, interval, Math.round)}${unitOf(currency, interval, value)} ${PERIODS[interval] ?? ""}`.trim();
}

export function payBand(band: Schemas["PayBandOut"]) {
  return payRange(band.currency, band.interval, band.lower, band.upper);
}

export function relativeTime(iso: string, now = Date.now()) {
  const seconds = Math.max(0, (now - new Date(iso).getTime()) / 1000);
  if (seconds < 60) return "Now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86_400) return `${Math.floor(seconds / 3600)} h ago`;
  return new Date(iso).toLocaleDateString("en-GB", { month: "short", day: "numeric" }).replace(/(\d+) (\w+)/, "$2 $1");
}

export function duration(start: string | null, end: string | null) {
  if (!start || !end) return null;
  const seconds = Math.round((new Date(end).getTime() - new Date(start).getTime()) / 1000);
  if (seconds < 0) return null;
  return seconds < 120 ? `${seconds} s` : `${Math.round(seconds / 60)} min`;
}
