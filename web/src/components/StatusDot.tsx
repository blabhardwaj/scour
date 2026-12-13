import { cn } from "@/lib/cn";

const STATUS: Record<string, [string, string]> = {
  queued: ["Queued", "bg-sky"], running: ["Running", "bg-sky"], needs_input: ["Needs you", "bg-navy"],
  done: ["Done", "bg-green"], failed: ["Failed", "bg-red"], cancelled: ["Cancelled", "bg-track"],
};

export function StatusDot({ status }: { status: string }) {
  const [label, colour] = STATUS[status] ?? [status, "bg-track"];
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <span className={cn("size-[7px] rounded-full", colour)} aria-hidden="true" />{label}
    </span>
  );
}
