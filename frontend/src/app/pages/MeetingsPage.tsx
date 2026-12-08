import React, { useState } from "react";
import { useNavigate } from "react-router";
import { Plus, Search, AlertTriangle } from "lucide-react";
import { useCachedQuery, FRESH } from "../api/queries";
import { listMyMeetings, getZoomStatus, createSeries, MeetingSummary, ZoomStatus, MeetingFilters, fmtWhen } from "../api/meetings";
import { MeetingRows } from "../components/meetings/MeetingRows";
import { DepartmentMeetingDialog } from "../components/meetings/DepartmentMeetingDialog";
import { Dlg } from "../components/Dlg";
import { notifySuccess } from "../utils/notify";

const EMPTY: MeetingSummary[] = [];

/** Every meeting you were invited to or organise, across projects and departments. */
export function MeetingsPage() {
  const navigate = useNavigate();
  const [when, setWhen] = useState<"upcoming" | "past">("upcoming");
  const [kind, setKind] = useState<"" | "project" | "department">("");
  const [status, setStatus] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [onlyTranscript, setOnlyTranscript] = useState(false);
  const [q, setQ] = useState("");
  const [showNew, setShowNew] = useState(false);
  const [clashes, setClashes] = useState<{ seriesId: number; items: { meetingId: number; date: string; note: string }[] } | null>(null);

  const filters: MeetingFilters = {
    when, kind: kind || undefined, status: status ? [status] : undefined, dateFrom: from || undefined, dateTo: to || undefined,
    hasTranscript: onlyTranscript ? true : undefined, q: q.trim() || undefined,
  };
  const listQ = useCachedQuery<MeetingSummary[]>(["meetings", "mine", filters], () => listMyMeetings(filters), EMPTY, { staleTime: FRESH.LIVE, keepPrevious: true });
  const statusQ = useCachedQuery<ZoomStatus | null>(["meetings", "zoom-status"], getZoomStatus, null, { staleTime: FRESH.RARE });
  const canCreate = !!statusQ.data?.canCreateDepartmentMeetings;
  const filtersOn = !!(kind || status || from || to || onlyTranscript || q);

  const tab = (v: "upcoming" | "past", text: string) => (
    <button type="button" role="tab" aria-selected={when === v} onClick={() => { setWhen(v); setStatus(""); }}
      className={`px-4 py-2 text-sm font-semibold rounded-lg cursor-pointer ${when === v ? "bg-[#15171C] text-white" : "text-muted-foreground hover:bg-muted"}`}>{text}</button>
  );
  const sel = "px-3 py-2 text-sm border border-border rounded-lg bg-white";

  return (
    <div className="p-6 space-y-5" data-testid="meetings-page">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-foreground">Meetings</h1>
          <p className="text-sm text-muted-foreground">Meetings you were invited to or organise, from all projects and departments.</p>
        </div>
        {canCreate && (
          <button type="button" onClick={() => setShowNew(true)} className="inline-flex items-center gap-2 px-4 py-2 bg-[#15171C] text-white text-sm font-semibold rounded-lg hover:bg-[#2A2D35] cursor-pointer">
            <Plus size={16} /> New department meeting
          </button>
        )}
      </div>

      <div className="bg-white rounded-xl border border-border">
        <div className="flex flex-wrap items-center gap-2 p-3 border-b border-border">
          <div role="tablist" className="flex gap-1 mr-2">{tab("upcoming", "Upcoming")}{tab("past", "Past")}</div>
          <div className="relative flex-1 min-w-[12rem]">
            <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search meetings" aria-label="Search meetings" className="w-full pl-8 pr-3 py-2 text-sm border border-border rounded-lg" />
          </div>
          <select aria-label="Meeting kind" value={kind} onChange={(e) => setKind(e.target.value as any)} className={sel}>
            <option value="">All meetings</option><option value="project">Project meetings</option><option value="department">Department meetings</option>
          </select>
          {when === "past" && (
            <select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)} className={sel}>
              <option value="">Any status</option><option value="Ended">Held</option><option value="Not held">Not held</option><option value="Cancelled">Cancelled</option>
            </select>
          )}
          <input type="date" aria-label="From date" value={from} onChange={(e) => setFrom(e.target.value)} className={sel} />
          <input type="date" aria-label="To date" value={to} onChange={(e) => setTo(e.target.value)} className={sel} />
          <label className="inline-flex items-center gap-2 text-sm px-2 cursor-pointer">
            <input type="checkbox" checked={onlyTranscript} onChange={(e) => setOnlyTranscript(e.target.checked)} className="w-4 h-4 accent-blue-600" /> Has transcript
          </label>
          {filtersOn && <button type="button" onClick={() => { setKind(""); setStatus(""); setFrom(""); setTo(""); setOnlyTranscript(false); setQ(""); }} className="text-sm text-blue-600 hover:underline cursor-pointer px-2">Clear</button>}
        </div>
        {listQ.isLoading ? (
          <div className="flex items-center justify-center h-40"><div className="animate-spin rounded-full h-7 w-7 border-b-2 border-blue-500" /></div>
        ) : (
          <MeetingRows rows={listQ.data} empty={when === "upcoming" ? "No upcoming meetings." : "No past meetings match."} testId="my-meetings" />
        )}
      </div>

      {showNew && (
        <DepartmentMeetingDialog onClose={() => setShowNew(false)} onSubmit={async (v) => {
          const r = await createSeries(v);
          notifySuccess(r.meetingsCreated === 1 ? "Meeting created. Invitations are on their way." : `Repeating meeting created: ${r.meetingsCreated} dates scheduled.`);
          if (r.clashes.length) setClashes({ seriesId: r.id, items: r.clashes });
          else navigate(`/meetings/series/${r.id}`);
        }} />
      )}

      {clashes && (
        <Dlg title="Some dates need a new time" onClose={() => { setClashes(null); navigate(`/meetings/series/${clashes.seriesId}`); }}>
          <div className="space-y-3" data-testid="clash-list">
            <p className="text-sm text-foreground">These dates clash with another Zoom meeting, so they have no Zoom link yet. Open each one and move it to a free time.</p>
            <ul className="space-y-2">
              {clashes.items.map((c) => (
                <li key={c.meetingId} className="flex gap-2 text-sm border border-amber-200 bg-amber-50 rounded-lg p-2.5">
                  <AlertTriangle size={16} className="text-amber-700 flex-shrink-0 mt-0.5" />
                  <span><button type="button" className="font-semibold text-blue-700 hover:underline cursor-pointer" onClick={() => navigate(`/meetings/${c.meetingId}`)}>{fmtWhen(c.date)}</button> · {c.note}</span>
                </li>
              ))}
            </ul>
          </div>
        </Dlg>
      )}
    </div>
  );
}
