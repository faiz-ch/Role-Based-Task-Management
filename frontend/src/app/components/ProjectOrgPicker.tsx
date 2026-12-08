import React, { useEffect, useMemo, useRef, useState } from "react";
import { Search, X } from "lucide-react";
import type { Area, Station, Division } from "../types";

export interface ProjectOrgValue {
  stationIds: number[];
  departmentIds: number[];
  divisionIds: number[];
}

const lbl = "text-xs font-semibold text-muted-foreground uppercase tracking-wider";
const key = (s: number, d: number) => `${s}:${d}`;

/**
 * One tick list with a search box and a "Select all" line.
 * - The search box appears when the list has more than SEARCH_FROM items.
 * - "Select all" ticks every item; while searching it ticks only the items shown.
 * - The Select all box shows a dash when some (not all) are ticked.
 */
const SEARCH_FROM = 6;
const norm = (t: string) => t.toLowerCase().replace(/\s+/g, " ").trim();

interface PickItem { id: number; search: string; content: React.ReactNode; aria: string }

function PickList({ title, required, noun, items, selected, onChange, empty, testId }: {
  title: string;
  required?: boolean;
  noun: string;
  items: PickItem[];
  selected: number[];
  onChange: (ids: number[]) => void;
  empty?: string;
  testId: string;
}) {
  const [q, setQ] = useState("");
  const words = norm(q).split(" ").filter(Boolean);
  // every typed word must appear (so "anat rlmc" finds "Anatomy RLMC")
  const shown = words.length ? items.filter((it) => words.every((w) => norm(it.search).includes(w))) : items;
  const shownIds = shown.map((it) => it.id);
  const tickedShown = shownIds.filter((id) => selected.includes(id)).length;
  const all = shown.length > 0 && tickedShown === shown.length;
  const some = tickedShown > 0 && !all;
  const allRef = useRef<HTMLInputElement>(null);
  useEffect(() => { if (allRef.current) allRef.current.indeterminate = some; }, [some]);
  const countInList = items.filter((it) => selected.includes(it.id)).length;

  function toggleAll() {
    if (all) onChange(selected.filter((id) => !shownIds.includes(id)));           // untick the shown ones
    else onChange([...selected, ...shownIds.filter((id) => !selected.includes(id))]); // tick the shown ones
  }
  const toggleOne = (id: number) => onChange(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id]);

  return (
    <div className="flex flex-col gap-1.5" data-testid={testId}>
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <span className={lbl}>
          {title} {required && <span className="text-red-500">*</span>}
          {items.length > 0 && <span className="ml-2 normal-case tracking-normal font-normal" data-testid={`${testId}-count`}>{countInList} of {items.length} selected</span>}
        </span>
        {items.length > SEARCH_FROM && (
          <div className="relative w-full sm:w-64">
            <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-muted-foreground pointer-events-none" />
            <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder={`Search ${noun}`} aria-label={`Search ${noun}`}
              onKeyDown={(e) => { if (e.key === "Enter") e.preventDefault(); if (e.key === "Escape" && q) { e.preventDefault(); e.stopPropagation(); setQ(""); } }}
              className="w-full pl-8 pr-7 py-1.5 text-sm border border-border rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500" />
            {q && (
              <button type="button" onClick={() => setQ("")} aria-label="Clear search" className="absolute right-1.5 top-1/2 -translate-y-1/2 p-0.5 rounded hover:bg-muted text-muted-foreground cursor-pointer">
                <X size={14} />
              </button>
            )}
          </div>
        )}
      </div>
      <div className="border border-border rounded-lg max-h-56 overflow-y-auto">
        {items.length > 1 && shown.length > 0 && (
          <label className="sticky top-0 z-[1] bg-white flex items-center gap-2 text-sm font-semibold cursor-pointer px-3 py-1.5 border-b border-border">
            <input ref={allRef} type="checkbox" checked={all} onChange={toggleAll} aria-label={words.length ? `Select all ${shown.length} ${noun} shown` : `Select all ${noun}`} className="w-4 h-4 accent-blue-600" />
            {words.length ? `Select all ${shown.length} shown` : `Select all (${items.length})`}
          </label>
        )}
        <div className="p-2 grid grid-cols-1 sm:grid-cols-2 gap-1">
          {items.length === 0 && empty && <p className="text-xs text-muted-foreground px-1">{empty}</p>}
          {items.length > 0 && shown.length === 0 && <p className="text-xs text-muted-foreground px-1">No {noun} match "{q}".</p>}
          {shown.map((it) => (
            <label key={it.id} className="flex items-center gap-2 text-sm cursor-pointer px-1 py-0.5">
              <input type="checkbox" aria-label={it.aria} checked={selected.includes(it.id)} onChange={() => toggleOne(it.id)} className="w-4 h-4 accent-blue-600 flex-shrink-0" />
              {it.content}
            </label>
          ))}
        </div>
      </div>
    </div>
  );
}

/**
 * Where the project runs, shaped by what the signed-in person manages:
 *   - departments at one station only  → just Departments (station filled in)
 *   - several stations                 → Stations, then their Departments
 *   - stations in several areas        → Areas first, then Stations, then Departments
 * Divisions (optional, several) are always offered.
 * `allowedPairs` ("stationId:departmentId", null = everything) limits the choices.
 */
export function ProjectOrgPicker({
  areas, stations, divisions, value, onChange, allowedPairs, hideDivisions = false,
}: {
  areas: Area[];
  stations: Station[];
  divisions: Division[];
  value: ProjectOrgValue;
  onChange: (v: ProjectOrgValue) => void;
  allowedPairs: string[] | null;
  /** department meetings don't use divisions */
  hideDivisions?: boolean;
}) {
  const allowed = useMemo(() => (allowedPairs ? new Set(allowedPairs) : null), [allowedPairs]);
  const okPair = (s: number, d: number) => !allowed || allowed.has(key(s, d));
  const usableStations = stations.filter((st) => st.departments.some((d) => okPair(st.id, d.id)));
  const usableAreas = areas.filter((a) => usableStations.some((st) => st.area.id === a.id));
  const showAreas = usableAreas.length > 1;
  const showStations = usableStations.length > 1;

  // Areas only narrow the station list (a project stores stations; its areas follow from them)
  const [areaIds, setAreaIds] = useState<number[]>(() =>
    [...new Set(stations.filter((st) => value.stationIds.includes(st.id)).map((st) => st.area.id))]
  );

  // One possible station: choose it automatically
  useEffect(() => {
    if (usableStations.length === 1 && value.stationIds.length === 0) {
      onChange({ ...value, stationIds: [usableStations[0].id] });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [usableStations.length]);

  const stationChoices = showAreas ? usableStations.filter((st) => areaIds.includes(st.area.id)) : usableStations;
  const chosenStations = stations.filter((st) => value.stationIds.includes(st.id));

  // Departments available at the chosen stations (once each), with where they are
  const deptChoices = useMemo(() => {
    const m = new Map<number, { id: number; name: string; at: string[] }>();
    for (const st of chosenStations) {
      for (const d of st.departments) {
        if (!okPair(st.id, d.id)) continue;
        const e = m.get(d.id) || { id: d.id, name: d.name, at: [] };
        e.at.push(st.code || st.name);
        m.set(d.id, e);
      }
    }
    return [...m.values()].sort((a, b) => a.name.localeCompare(b.name));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chosenStations.map((s) => s.id).join(","), allowedPairs]);

  // Combinations that exist but are not mine (e.g. HR at a second station) — the server would refuse
  const outside = allowed
    ? chosenStations.flatMap((st) => st.departments
        .filter((d) => value.departmentIds.includes(d.id) && !allowed.has(key(st.id, d.id)))
        .map((d) => `${d.name} at ${st.code || st.name}`))
    : [];

  function setStations(ids: number[]) {
    const still = new Set(stations.filter((s) => ids.includes(s.id)).flatMap((s) => s.departments.filter((d) => okPair(s.id, d.id)).map((d) => d.id)));
    onChange({ ...value, stationIds: ids, departmentIds: value.departmentIds.filter((d) => still.has(d)) });
  }
  // Unticking an area also unticks its stations (and their departments)
  function setAreas(next: number[]) {
    setAreaIds(next);
    setStations(value.stationIds.filter((sid) => next.includes(stations.find((s) => s.id === sid)?.area.id ?? -1)));
  }
  const toggle = (list: number[], id: number) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);

  if (usableStations.length === 0) {
    return <p className="text-sm text-amber-700">You don't manage any department at a station yet, so you can't place a project. Ask your administrator.</p>;
  }

  return (
    <div className="space-y-3" data-testid="project-org">
      {showAreas && (
        <PickList title="Areas" noun="areas" testId="pick-areas" selected={areaIds} onChange={setAreas}
          items={usableAreas.map((a) => ({ id: a.id, search: a.name, aria: `Area ${a.name}`, content: a.name }))} />
      )}

      {showStations ? (
        <PickList title="Stations" required noun="stations" testId="pick-stations" selected={value.stationIds} onChange={setStations}
          empty="Tick an area first."
          items={stationChoices.map((st) => ({
            id: st.id, search: `${st.name} ${st.code || ""}`, aria: `Station ${st.name}`,
            content: <span>{st.name}{st.code ? <span className="text-muted-foreground"> ({st.code})</span> : null}</span>,
          }))} />
      ) : (
        <p className="text-sm text-foreground"><span className={lbl}>Station: </span>{usableStations[0].name}</p>
      )}

      <div className="flex flex-col gap-1.5">
        <PickList title="Departments" required noun="departments" testId="pick-departments" selected={value.departmentIds}
          onChange={(ids) => onChange({ ...value, departmentIds: ids })}
          empty={value.stationIds.length ? "No departments at the chosen stations." : "Choose a station first."}
          items={deptChoices.map((d) => ({
            id: d.id, search: `${d.name} ${d.at.join(" ")}`, aria: `Department ${d.name}`,
            content: <span>{d.name}{showStations && <span className="text-xs text-muted-foreground"> · {d.at.join(", ")}</span>}</span>,
          }))} />
        {outside.length > 0 && (
          <p className="text-xs text-amber-700" data-testid="org-outside">
            Outside what you manage: {outside.join(", ")}. Untick that station or department.
          </p>
        )}
      </div>

      {!hideDivisions && (<div className="flex flex-col gap-1.5">
        <span className={lbl}>Divisions</span>
        {divisions.length === 0 ? (
          <p className="text-xs text-muted-foreground">No divisions yet.</p>
        ) : (
          <div className="flex flex-wrap gap-2">
            {divisions.map((dv) => (
              <label key={dv.id} className="flex items-center gap-2 text-sm cursor-pointer px-3 py-1.5 border border-border rounded-lg">
                <input type="checkbox" aria-label={`Division ${dv.name}`} checked={value.divisionIds.includes(dv.id)} onChange={() => onChange({ ...value, divisionIds: toggle(value.divisionIds, dv.id) })} className="w-4 h-4 accent-blue-600" />
                {dv.name}
              </label>
            ))}
          </div>
        )}
      </div>)}
    </div>
  );
}

/** Problems to show before saving (null = fine). */
export function projectOrgProblem(v: ProjectOrgValue, stations: Station[], allowedPairs: string[] | null): string | null {
  if (v.stationIds.length === 0) return "Please select at least one station.";
  if (v.departmentIds.length === 0) return "Please select at least one department.";
  if (allowedPairs) {
    const ok = new Set(allowedPairs);
    for (const st of stations.filter((s) => v.stationIds.includes(s.id))) {
      for (const d of st.departments) {
        if (v.departmentIds.includes(d.id) && !ok.has(key(st.id, d.id))) return `${d.name} at ${st.code || st.name} is outside what you manage.`;
      }
    }
  }
  return null;
}

/** People who work at one of the project's departments at one of its stations. */
export function worksOnProjectOrg(u: { station: { id: number } | null; department: { id: number } | null }, v: Pick<ProjectOrgValue, "stationIds" | "departmentIds">) {
  return !!u.station && !!u.department && v.stationIds.includes(u.station.id) && v.departmentIds.includes(u.department.id);
}
