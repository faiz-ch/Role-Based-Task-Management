import React, { useEffect, useRef, useState } from "react";
import { Search, X } from "lucide-react";
import { searchPeople, PersonHit } from "../../api/meetings";

/** Pick anyone in the PMS: chips for the chosen people, a search box that finds others by name, email, code or designation. */
export function PeoplePicker({ value, onChange, label = "People", placeholder = "Search by name, email or designation", testId = "people-picker", single = false }: {
  value: { id: number; name: string }[];
  onChange: (v: { id: number; name: string }[]) => void;
  label?: string;
  placeholder?: string;
  testId?: string;
  /** choose one person only (the list closes after picking) */
  single?: boolean;
}) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<PersonHit[]>([]);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const boxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const t = setTimeout(async () => {
      setBusy(true);
      try { setHits(await searchPeople(q)); } catch { setHits([]); } finally { setBusy(false); }
    }, 200);
    return () => clearTimeout(t);
  }, [q, open]);

  useEffect(() => {
    const close = (e: MouseEvent) => { if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const chosen = new Set(value.map((v) => v.id));
  const add = (p: PersonHit) => {
    if (single) { onChange([{ id: p.id, name: p.name }]); setOpen(false); }
    else if (!chosen.has(p.id)) onChange([...value, { id: p.id, name: p.name }]);
    setQ("");
  };

  return (
    <div className="flex flex-col gap-1.5" ref={boxRef} data-testid={testId}>
      <span className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">{label} <span className="normal-case tracking-normal font-normal">({value.length})</span></span>
      {value.length > 0 && (
        <div className="flex flex-wrap gap-1.5 max-h-28 overflow-y-auto">
          {value.map((p) => (
            <span key={p.id} className="inline-flex items-center gap-1 bg-muted/60 border border-border rounded-full pl-2.5 pr-1 py-0.5 text-xs">
              {p.name}
              <button type="button" aria-label={`Remove ${p.name}`} onClick={() => onChange(value.filter((x) => x.id !== p.id))} className="p-0.5 rounded-full hover:bg-muted cursor-pointer"><X size={12} /></button>
            </span>
          ))}
        </div>
      )}
      <div className="relative">
        <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-muted-foreground pointer-events-none" />
        <input value={q} onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); const first = hits.find((h) => !chosen.has(h.id)); if (first) add(first); } if (e.key === "Escape") setOpen(false); }}
          placeholder={placeholder} aria-label={`${label}: search`}
          className="w-full pl-8 pr-3 py-2 text-sm border border-border rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500" />
        {open && (
          <div className="absolute z-30 left-0 right-0 mt-1 bg-white border border-border rounded-lg shadow-lg max-h-64 overflow-y-auto" role="listbox">
            {busy && hits.length === 0 && <p className="px-3 py-2 text-xs text-muted-foreground">Searching…</p>}
            {!busy && hits.length === 0 && <p className="px-3 py-2 text-xs text-muted-foreground">No one found.</p>}
            {hits.map((h) => (
              <button type="button" key={h.id} role="option" aria-selected={chosen.has(h.id)} disabled={chosen.has(h.id)} onClick={() => add(h)}
                className="w-full text-left px-3 py-2 text-sm hover:bg-muted/50 disabled:opacity-50 cursor-pointer flex flex-col">
                <span className="font-medium text-foreground">{h.name}{chosen.has(h.id) ? " · added" : ""}</span>
                <span className="text-xs text-muted-foreground">{[h.designation, h.department, h.station].filter(Boolean).join(" · ") || h.email}</span>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
