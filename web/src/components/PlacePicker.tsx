import { useEffect, useId, useState } from "react";
import { usePlaces } from "@/api/hooks";
import { cn } from "@/lib/cn";

export type Place = { label: string; id: string | null };

export function PlacePicker({ value, onChange, label = "Location", className }:
  { value: Place; onChange: (place: Place) => void; label?: string; className?: string }) {
  const [typed, setTyped] = useState(value.label);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [debounced, setDebounced] = useState(typed);
  const listId = useId();
  useEffect(() => setTyped(value.label), [value.label]);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(typed), 180);
    return () => clearTimeout(timer);
  }, [typed]);
  const places = usePlaces(debounced);
  const options = open && !value.id ? places.data ?? [] : [];

  function pick(index: number) {
    const place = options[index];
    if (!place) return;
    onChange({ label: place.label, id: place.id });
    setOpen(false);
  }

  return (
    <div className={cn("relative", className)}>
      <input role="combobox" aria-label={label} aria-expanded={options.length > 0} aria-controls={listId}
             aria-autocomplete="list" aria-activedescendant={options.length ? `${listId}-${active}` : undefined}
             value={typed} placeholder="City, e.g. Bengaluru" autoComplete="off"
             onChange={(event) => { setTyped(event.target.value); onChange({ label: event.target.value, id: null });
               setOpen(true); setActive(0); }}
             onBlur={() => setTimeout(() => setOpen(false), 120)}
             onKeyDown={(event) => {
               if (!options.length) return;
               if (event.key === "ArrowDown") { event.preventDefault(); setActive((active + 1) % options.length); }
               if (event.key === "ArrowUp") { event.preventDefault(); setActive((active - 1 + options.length) % options.length); }
               if (event.key === "Enter") { event.preventDefault(); pick(active); }
               if (event.key === "Escape") setOpen(false);
             }}
             className="h-9 w-full rounded-lg border border-line bg-white px-3 outline-none focus:border-sky-text" />
      {options.length > 0 && (
        <ul id={listId} role="listbox" className="absolute inset-x-0 top-10 z-20 m-0 max-h-64 list-none overflow-y-auto rounded-lg border border-line bg-white p-1 shadow-lg">
          {options.map((place, index) => (
            <li key={place.id} id={`${listId}-${index}`} role="option" aria-selected={index === active}
                onMouseDown={(event) => { event.preventDefault(); pick(index); }}
                onMouseEnter={() => setActive(index)}
                className={cn("flex cursor-pointer justify-between gap-3 rounded-md px-2.5 py-1.5", index === active && "bg-hover")}>
              <span>{place.label}</span><span className="text-xs text-muted">{place.kind}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
