import React, { useState } from "react";
import { Link, useParams } from "react-router";
import { ArrowLeft, Repeat, Video, MapPin, Users, Pencil, StopCircle, AlertTriangle } from "lucide-react";
import { useCachedQuery, FRESH } from "../api/queries";
import { getSeries, updateSeries, endSeries, SeriesDetail, MeetingSummary } from "../api/meetings";
import { MeetingRows } from "../components/meetings/MeetingRows";
import { DepartmentMeetingDialog } from "../components/meetings/DepartmentMeetingDialog";
import { Dlg } from "../components/Dlg";
import { notifyError, notifySuccess } from "../utils/notify";

type Filter = "all" | "upcoming" | "past" | "minutes";
const btn = "inline-flex items-center gap-1.5 px-3 py-2 text-sm font-semibold rounded-lg border border-border hover:bg-muted cursor-pointer disabled:opacity-50";

/** A department meeting's page: its schedule, who is invited, and the history of every date. */
export function MeetingSeriesPage() {
  const id = Number(useParams().seriesId);
  const q = useCachedQuery<SeriesDetail | null>(["meetings", "series", id], () => getSeries(id), null, { staleTime: FRESH.LIVE });
  const s = q.data;
  const [filter, setFilter] = useState<Filter>("all");
  const [editing, setEditing] = useState(false);
  const [ending, setEnding] = useState(false);
  const [clashes, setClashes] = useState<{ meetingId: number; date: string; note: string }[]>([]);

  if (q.isLoading) return <div className="flex items-center justify-center h-64"><div className="animate-spin rounded-full h-8 w-8 border-b-2 border-blue-500" /></div>;
  if (!s) return <div className="bg-white rounded-xl border border-border p-8 text-center"><p className="font-semibold">{q.error?.message || "Not found"}</p><Link to="/meetings" className="text-sm text-blue-600 hover:underline">Back to Meetings</Link></div>;

  const now = Date.now();
  const isUpcoming = (m: MeetingSummary) => ["Scheduled", "Started"].includes(m.status) && new Date(m.scheduledStart).getTime() + m.durationMinutes * 60_000 >= now;
  const rows = s.meetings.filter((m) => filter === "all" || (filter === "upcoming" ? isUpcoming(m) : filter === "past" ? !isUpcoming(m) : m.hasMinutes))
    .sort((a, b) => (filter === "upcoming" ? a.scheduledStart.localeCompare(b.scheduledStart) : b.scheduledStart.localeCompare(a.scheduledStart)));
  const held = s.meetings.filter((m) => m.status === "Ended").length;
  const needsTime = s.meetings.filter((m) => m.clashNote && isUpcoming(m));
  const chip = (v: Filter, t: string) => (
    <button type="button" role="tab" aria-selected={filter === v} onClick={() => setFilter(v)}
      className={`px-3 py-1.5 text-sm font-semibold rounded-lg cursor-pointer ${filter === v ? "bg-[#15171C] text-white" : "text-muted-foreground hover:bg-muted"}`}>{t}</button>
  );

  return (
    <div className="p-6 space-y-5" data-testid="series-page">
      <Link to="/meetings" className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft size={14} /> Meetings</Link>
      <header className="bg-white rounded-xl border border-border p-5 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-2xl font-bold text-foreground">{s.title}</h1>
            <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground mt-1">
              <span className="inline-flex items-center gap-1.5" data-testid="series-schedule"><Repeat size={14} />{s.schedule} · {s.durationMinutes} min</span>
              <span className="inline-flex items-center gap-1.5">{s.meetingType === "physical" ? <MapPin size={14} /> : <Video size={14} />}{s.meetingType === "physical" ? s.venue : "Zoom"}</span>
              {!s.isActive && <span className="font-semibold text-red-700">Ended</span>}
            </div>
            {s.organiser && <p className="text-xs text-muted-foreground mt-1">Organised by {s.organiser.name} · {held} held so far</p>}
          </div>
          {s.canManage && s.isActive && (
            <div className="flex gap-2">
              <button type="button" className={btn} onClick={() => setEditing(true)}><Pencil size={14} />Change</button>
              <button type="button" className={btn} onClick={() => setEnding(true)}><StopCircle size={14} />End series</button>
            </div>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <Users size={14} className="text-muted-foreground" />
          {s.audience.map((a) => <span key={`${a.stationId}:${a.departmentId}`} className="bg-muted/60 border border-border rounded-full px-2.5 py-0.5">{a.department} · {a.station}</span>)}
          {s.people.filter((p) => p.mode === "add").map((p) => <span key={p.userId} className="bg-[#FBF4E2] border border-[#E8D5A6] rounded-full px-2.5 py-0.5">+ {p.name}</span>)}
          {s.people.filter((p) => p.mode === "remove").map((p) => <span key={p.userId} className="border border-border rounded-full px-2.5 py-0.5 line-through text-muted-foreground">{p.name}</span>)}
        </div>
        {(needsTime.length > 0 || clashes.length > 0) && (
          <div className="flex gap-2 text-sm bg-amber-50 border border-amber-200 text-amber-900 rounded-lg p-3" data-testid="series-clashes">
            <AlertTriangle size={16} className="flex-shrink-0 mt-0.5" />
            <span>{needsTime.length} date{needsTime.length === 1 ? "" : "s"} clash with another Zoom meeting and need a new time. Open each one marked "Needs a new time" below.</span>
          </div>
        )}
      </header>

      <section className="bg-white rounded-xl border border-border">
        <div role="tablist" className="flex flex-wrap gap-1 p-3 border-b border-border">
          {chip("all", `All (${s.meetings.length})`)}{chip("upcoming", "Upcoming")}{chip("past", "Past")}{chip("minutes", "Has minutes")}
        </div>
        <MeetingRows rows={rows} empty="Nothing here yet." showProject={false} testId="series-history" />
      </section>

      {editing && (
        <DepartmentMeetingDialog existing={s} onClose={() => setEditing(false)} onSubmit={async (v) => {
          const r = await updateSeries(s.id, { title: v.title, agenda: v.agenda, venue: v.venue, startTime: v.startTime, durationMinutes: v.durationMinutes,
            endDate: v.endDate, recordingEnabled: v.recordingEnabled, pairs: v.pairs, addUserIds: v.addUserIds, removeUserIds: v.removeUserIds });
          setClashes(r.clashes);
          notifySuccess(r.changes.length ? "Saved. Future dates are updated and everyone invited was told." : "No changes.");
          await q.refetch();
        }} />
      )}
      {ending && (
        <Dlg title="End this repeating meeting?" onClose={() => setEnding(false)} size="sm">
          <p className="text-sm">All future dates are cancelled{s.meetingType === "zoom" ? " and removed from Zoom" : ""}. Past meetings, minutes and transcripts stay.</p>
          <div className="flex justify-end gap-2 mt-5">
            <button type="button" className={btn} onClick={() => setEnding(false)}>Keep it</button>
            <button type="button" className="px-3 py-2 text-sm font-semibold rounded-lg bg-red-600 text-white hover:bg-red-700 cursor-pointer"
              onClick={async () => { try { const n = await endSeries(s.id); notifySuccess(`Ended. ${n} future date${n === 1 ? "" : "s"} cancelled.`); setEnding(false); await q.refetch(); } catch (e: any) { notifyError(e?.message || "Could not end it"); } }}>
              End series
            </button>
          </div>
        </Dlg>
      )}
    </div>
  );
}
