import React, { useEffect, useMemo, useState } from "react";
import { Info, MapPin, Video, Users } from "lucide-react";
import { Dlg } from "../Dlg";
import { FldInput } from "../FldInput";
import { ProjectOrgPicker, ProjectOrgValue } from "../ProjectOrgPicker";
import { PeoplePicker } from "./PeoplePicker";
import { useAuth } from "../../context/AuthContext";
import { useCachedQuery, qk, FRESH, EMPTY } from "../../api/queries";
import { getAreas, getStations, getDivisions } from "../../api/organization";
import { grantableFor } from "../../utils/orgScope";
import { managesAllDepartments } from "../../utils/roleAccess";
import { previewAudience, SeriesInput, SeriesDetail } from "../../api/meetings";
import type { Area, Station, Division } from "../../types";

type Repeat = SeriesInput["repeat"];
const DURATIONS = [15, 30, 45, 60, 90, 120, 180];
const ordinal = ["first", "second", "third", "fourth", "last"];

function repeatHint(repeat: Repeat, startDate: string): string {
  if (!startDate) return "";
  const d = new Date(startDate + "T00:00:00");
  const wd = d.toLocaleDateString("en-GB", { weekday: "long" });
  if (repeat === "weekly") return `Every ${wd}`;
  if (repeat === "biweekly") return `Every second ${wd}`;
  if (repeat === "monthly") return `The ${ordinal[Math.min(Math.floor((d.getDate() - 1) / 7), 4)]} ${wd} of every month`;
  return "Just once";
}

const todayLocal = () => {
  const d = new Date(Date.now() + 86_400_000);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

/** Create (or change) a department meeting: chosen areas/stations/departments, Zoom or physical, once or repeating. */
export function DepartmentMeetingDialog({ existing, onClose, onSubmit }: {
  existing?: SeriesDetail | null;
  onClose: () => void;
  onSubmit: (v: SeriesInput) => Promise<void>;
}) {
  const { currentUser } = useAuth();
  const areasQ = useCachedQuery<Area[]>(qk.areas, getAreas, EMPTY, { staleTime: FRESH.RARE });
  const stationsQ = useCachedQuery<Station[]>(qk.stations, () => getStations(), EMPTY, { staleTime: FRESH.RARE });
  const divisionsQ = useCachedQuery<Division[]>(qk.divisions, getDivisions, EMPTY, { staleTime: FRESH.RARE });
  const stations = stationsQ.data;
  const allowedPairs = managesAllDepartments(currentUser) ? null : [...grantableFor(currentUser, stations).pairs];
  const editing = !!existing;

  const [f, setF] = useState(() => ({
    title: existing?.title ?? "",
    agenda: existing?.agenda ?? "",
    meetingType: (existing?.meetingType ?? "zoom") as "zoom" | "physical",
    venue: existing?.venue ?? "",
    repeat: (existing?.repeat ?? "weekly") as Repeat,
    startDate: existing?.startDate ?? todayLocal(),
    startTime: existing?.startTime ?? "10:00",
    durationMinutes: existing?.durationMinutes ?? 60,
    endDate: existing?.endDate ?? "",
    recordingEnabled: existing?.recordingEnabled ?? true,
  }));
  const [org, setOrg] = useState<ProjectOrgValue>(() => ({
    stationIds: [...new Set((existing?.audience ?? []).map((a) => a.stationId))],
    departmentIds: [...new Set((existing?.audience ?? []).map((a) => a.departmentId))],
    divisionIds: [],
  }));
  const [add, setAdd] = useState<{ id: number; name: string }[]>(() => (existing?.people ?? []).filter((p) => p.mode === "add").map((p) => ({ id: p.userId, name: p.name })));
  const [remove, setRemove] = useState<{ id: number; name: string }[]>(() => (existing?.people ?? []).filter((p) => p.mode === "remove").map((p) => ({ id: p.userId, name: p.name })));
  const [count, setCount] = useState<{ count: number; sample: string[] } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // department X at station Y, only where that station has that department (and the person may choose it)
  const pairs = useMemo(() => {
    const ok = allowedPairs ? new Set(allowedPairs) : null;
    return stations.filter((s) => org.stationIds.includes(s.id)).flatMap((s) =>
      s.departments.filter((d) => org.departmentIds.includes(d.id) && (!ok || ok.has(`${s.id}:${d.id}`))).map((d) => ({ stationId: s.id, departmentId: d.id })));
  }, [stations, org, allowedPairs]);

  useEffect(() => {
    const t = setTimeout(async () => {
      if (!pairs.length && !add.length) return setCount({ count: 0, sample: [] });
      try { setCount(await previewAudience(pairs, add.map((a) => a.id), remove.map((r) => r.id))); } catch { setCount(null); }
    }, 300);
    return () => clearTimeout(t);
  }, [pairs, add, remove]);

  async function submit() {
    if (!f.title.trim()) return setErr("Please enter a title.");
    if (!pairs.length && !add.length) return setErr("Choose at least one department, or add people.");
    if (f.meetingType === "physical" && !f.venue.trim()) return setErr("Please enter the venue.");
    if (!editing && new Date(`${f.startDate}T${f.startTime}`) <= new Date()) return setErr("The first meeting must be in the future.");
    if (f.repeat !== "none" && f.endDate && f.endDate < f.startDate) return setErr("The end date is before the start date.");
    setBusy(true); setErr(null);
    try {
      await onSubmit({
        title: f.title.trim(), agenda: f.agenda, meetingType: f.meetingType, venue: f.venue.trim(),
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Karachi",
        repeat: f.repeat, startDate: f.startDate, startTime: f.startTime, durationMinutes: f.durationMinutes,
        endDate: f.repeat === "none" ? null : (f.endDate || null), recordingEnabled: f.recordingEnabled,
        pairs, addUserIds: add.map((a) => a.id), removeUserIds: remove.map((r) => r.id),
      });
      onClose();
    } catch (e: any) {
      setErr(e?.message || "Could not save the meeting.");
    } finally {
      setBusy(false);
    }
  }

  const lbl = "block text-xs font-semibold text-muted-foreground uppercase tracking-wider mb-1.5";
  const inp = "w-full px-3 py-2 text-sm border border-border rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500";
  const typeBtn = (t: "zoom" | "physical", Icon: React.ElementType, text: string) => (
    <button type="button" onClick={() => !editing && setF({ ...f, meetingType: t })} disabled={editing && f.meetingType !== t} aria-pressed={f.meetingType === t}
      className={`flex-1 inline-flex items-center justify-center gap-2 px-3 py-2.5 text-sm font-semibold rounded-lg border cursor-pointer disabled:opacity-40 disabled:cursor-default ${
        f.meetingType === t ? "bg-[#15171C] text-white border-[#15171C]" : "bg-white border-border hover:bg-muted"}`}>
      <Icon size={16} />{text}
    </button>
  );

  return (
    <Dlg title={editing ? "Change repeating meeting" : "New department meeting"} onClose={onClose} size="lg">
      <div className="space-y-5" data-testid="dept-meeting-form">
        <FldInput label="Title" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="e.g. Weekly Administration Meeting" autoFocus maxLength={200} />

        <div>
          <span className={lbl}>Type</span>
          <div className="flex gap-2">{typeBtn("zoom", Video, "Zoom")}{typeBtn("physical", MapPin, "Physical")}</div>
          {editing && <p className="text-xs text-muted-foreground mt-1">The type can't be changed later. End this meeting and create a new one instead.</p>}
        </div>
        {f.meetingType === "physical" ? (
          <FldInput label="Venue" value={f.venue} onChange={(e) => setF({ ...f, venue: e.target.value })} placeholder="e.g. Boardroom, RLMC Admin Block" maxLength={200} />
        ) : (
          <label className="flex items-center gap-2 text-sm cursor-pointer">
            <input type="checkbox" checked={f.recordingEnabled} onChange={(e) => setF({ ...f, recordingEnabled: e.target.checked })} className="w-4 h-4 accent-blue-600" />
            Record on Zoom (needed for the transcript)
          </label>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label htmlFor="dm-repeat" className={lbl}>Repeats</label>
            <select id="dm-repeat" value={f.repeat} disabled={editing} onChange={(e) => setF({ ...f, repeat: e.target.value as Repeat })} className={inp}>
              <option value="none">Does not repeat</option>
              <option value="weekly">Every week</option>
              <option value="biweekly">Every 2 weeks</option>
              <option value="monthly">Every month</option>
            </select>
            <p className="text-xs text-muted-foreground mt-1" data-testid="repeat-hint">{repeatHint(f.repeat, f.startDate)}</p>
          </div>
          <div>
            <label htmlFor="dm-start" className={lbl}>{f.repeat === "none" ? "Date" : "First date"}</label>
            <input id="dm-start" type="date" value={f.startDate} disabled={editing} min={editing ? undefined : todayLocal()} onChange={(e) => setF({ ...f, startDate: e.target.value })} className={inp} />
          </div>
          <div>
            <label htmlFor="dm-time" className={lbl}>Time</label>
            <input id="dm-time" type="time" value={f.startTime} onChange={(e) => setF({ ...f, startTime: e.target.value })} className={inp} />
          </div>
          <div>
            <label htmlFor="dm-dur" className={lbl}>Duration</label>
            <select id="dm-dur" value={f.durationMinutes} onChange={(e) => setF({ ...f, durationMinutes: Number(e.target.value) })} className={inp}>
              {[...new Set([...DURATIONS, f.durationMinutes])].sort((a, b) => a - b).map((d) => <option key={d} value={d}>{d < 60 ? `${d} minutes` : `${d / 60} hour${d > 60 ? "s" : ""}`}</option>)}
            </select>
          </div>
          {f.repeat !== "none" && (
            <div>
              <label htmlFor="dm-end" className={lbl}>Ends (optional)</label>
              <input id="dm-end" type="date" value={f.endDate} min={f.startDate} onChange={(e) => setF({ ...f, endDate: e.target.value })} className={inp} />
              <p className="text-xs text-muted-foreground mt-1">{f.endDate ? "" : "No end date: dates are added two months ahead, automatically."}</p>
            </div>
          )}
        </div>

        <div className="border border-border rounded-xl p-4 space-y-4">
          <p className="text-sm font-semibold text-foreground flex items-center gap-2"><Users size={16} /> Who is invited</p>
          <ProjectOrgPicker areas={areasQ.data} stations={stations} divisions={divisionsQ.data} value={org} onChange={setOrg} allowedPairs={allowedPairs} hideDivisions />
          <PeoplePicker label="Also invite" value={add} onChange={setAdd} testId="dm-add" />
          <PeoplePicker label="Leave out" value={remove} onChange={setRemove} placeholder="People in these departments who should not be invited" testId="dm-remove" />
          <p className="text-sm text-foreground bg-muted/40 rounded-lg px-3 py-2" data-testid="audience-count">
            {count ? <><b>{count.count}</b> {count.count === 1 ? "person" : "people"} invited{count.sample.length ? `: ${count.sample.slice(0, 5).join(", ")}${count.count > 5 ? "…" : ""}` : ""}</> : "Counting…"}
          </p>
          {f.repeat !== "none" && <p className="text-xs text-muted-foreground">People who join these departments later are invited to future dates automatically.</p>}
        </div>

        <div>
          <label htmlFor="dm-agenda" className={lbl}>Agenda points</label>
          <textarea id="dm-agenda" value={f.agenda} onChange={(e) => setF({ ...f, agenda: e.target.value })} rows={4} maxLength={4000}
            placeholder={"One point per line, e.g.\nHostel maintenance\nSecurity\nAny other business"} className={inp} />
          <p className="text-xs text-muted-foreground mt-1">Each date starts with these points; minutes are written under them.</p>
        </div>

        {f.meetingType === "zoom" && (
          <p className="flex gap-2 text-xs text-[#8A6A1F] bg-[#FBF4E2] border border-[#E8D5A6] rounded-lg p-3">
            <Info size={14} className="flex-shrink-0 mt-0.5" />
            <span>Only one Zoom meeting can run at a time. Dates that clash with another Zoom meeting are listed after saving, so you can move them.</span>
          </p>
        )}
        {editing && <p className="text-xs text-muted-foreground">Changes apply to every future date. Past meetings stay as they were.</p>}
        {err && <p role="alert" className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg p-3" data-testid="dept-form-error">{err}</p>}
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="px-4 py-2 border border-border text-sm font-semibold rounded-lg hover:bg-muted cursor-pointer">Cancel</button>
          <button type="button" onClick={submit} disabled={busy} className="px-4 py-2 bg-[#15171C] text-white text-sm font-semibold rounded-lg hover:bg-[#2A2D35] disabled:opacity-50 cursor-pointer">
            {busy ? "Saving…" : editing ? "Save changes" : "Create"}
          </button>
        </div>
      </div>
    </Dlg>
  );
}
