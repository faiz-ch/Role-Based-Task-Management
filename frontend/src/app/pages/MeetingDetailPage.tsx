import React, { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import {
  ArrowLeft, Video, MapPin, Clock, Users, Pencil, XCircle, RefreshCw, KeyRound, FolderPlus, AlertTriangle, Download, Search,
  Plus, Trash2, CheckCircle2, Circle, ListChecks, Send, Repeat, PlayCircle,
} from "lucide-react";
import { useCachedQuery, FRESH } from "../api/queries";
import {
  getMeeting, updateMeeting, cancelMeeting, refreshMeeting, saveAgenda, addAction, updateAction, deleteAction, saveAttendance, setHeld,
  publishMinutes, downloadFile, MeetingDetail, AgendaItem, MeetingAction, fmtWhen, fmtDate, fmtClock, fmtSecs, statusLabel,
} from "../api/meetings";
import { getProjects } from "../api/projects";
import { createTask } from "../api/tasks";
import { StatusPill, joinState } from "../components/meetings/MeetingRows";
import { MeetingFormDialog, toLocalInput } from "../components/meetings/MeetingFormDialog";
import { PeoplePicker } from "../components/meetings/PeoplePicker";
import { Dlg } from "../components/Dlg";
import { useAuth } from "../context/AuthContext";
import { notifyError, notifySuccess } from "../utils/notify";
import type { Project } from "../types";

type Tab = "details" | "minutes" | "actions" | "attendance" | "transcript";
const card = "bg-white rounded-xl border border-border";
const btn = "inline-flex items-center gap-1.5 px-3 py-2 text-sm font-semibold rounded-lg border border-border hover:bg-muted cursor-pointer disabled:opacity-50";
const dark = "inline-flex items-center gap-1.5 px-3 py-2 text-sm font-semibold rounded-lg bg-[#15171C] text-white hover:bg-[#2A2D35] cursor-pointer disabled:opacity-50";

export function MeetingDetailPage() {
  const { meetingId } = useParams();
  const id = Number(meetingId);
  const navigate = useNavigate();
  const q = useCachedQuery<MeetingDetail | null>(["meetings", "detail", id], () => getMeeting(id), null, { staleTime: FRESH.LIVE });
  const m = q.data;
  const [tab, setTab] = useState<Tab>("details");
  const [editing, setEditing] = useState(false);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [busy, setBusy] = useState(false);

  if (q.isLoading) return <div className="flex items-center justify-center h-64"><div className="animate-spin rounded-full h-8 w-8 border-b-2 border-blue-500" /></div>;
  if (!m) {
    return (
      <div className="bg-white rounded-xl border border-border p-8 text-center" data-testid="meeting-denied">
        <p className="text-foreground font-semibold">{q.error?.message || "Meeting not found"}</p>
        <Link to="/meetings" className="text-sm text-blue-600 hover:underline">Back to Meetings</Link>
      </div>
    );
  }
  const set = (d: MeetingDetail) => q.setData(d);
  const js = joinState(m);
  const past = new Date(m.scheduledStart).getTime() < Date.now();
  const attendees = m.invitees.filter((i) => i.attended);

  async function run(fn: () => Promise<any>, ok?: string) {
    setBusy(true);
    try { const r = await fn(); if (ok) notifySuccess(ok); return r; }
    catch (e: any) { notifyError(e?.message || "Something went wrong"); }
    finally { setBusy(false); }
  }

  function createProjectFromMeeting() {
    const decisions = m!.agendaItems.map((a) => a.decisions).filter(Boolean).join("\n");
    navigate("/projects", { state: { fromMeeting: {
      id: m!.id, name: m!.title,
      description: `From the meeting "${m!.title}" on ${fmtDate(m!.scheduledStart, m!.timezone)}.${decisions ? "\n\nDecisions:\n" + decisions : ""}`,
      stationIds: [...new Set((m!.seriesInfo?.pairs ?? []).map((p) => p.stationId))],
      departmentIds: [...new Set((m!.seriesInfo?.pairs ?? []).map((p) => p.departmentId))],
      teamUserIds: (attendees.length ? attendees : m!.invitees).map((i) => i.userId),
    } } });
  }

  const tabs: { id: Tab; label: string; badge?: string | number }[] = [
    { id: "details", label: "Details" },
    { id: "minutes", label: "Agenda & minutes", badge: m.agendaItems.length || undefined },
    { id: "actions", label: "Action items", badge: (m.actions.length + m.carriedActions.length) || undefined },
    { id: "attendance", label: "Attendance", badge: m.status === "Ended" ? `${m.attendedCount}/${m.inviteeCount}` : m.inviteeCount },
    ...(m.meetingType === "zoom" ? [{ id: "transcript" as Tab, label: "Transcript", badge: m.transcript ? m.transcript.entries.length : undefined }] : []),
  ];

  return (
    <div className="p-6 space-y-5" data-testid="meeting-detail">
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Link to="/meetings" className="inline-flex items-center gap-1 hover:text-foreground"><ArrowLeft size={14} /> Meetings</Link>
        {m.project && <><span>/</span><Link to={`/projects/${m.project.id}`} className="hover:text-foreground">{m.project.name}</Link></>}
        {m.seriesInfo && <><span>/</span><Link to={`/meetings/series/${m.seriesInfo.id}`} className="hover:text-foreground">{m.seriesInfo.title}</Link></>}
      </div>

      <header className={`${card} p-5`}>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2"><h1 className="text-2xl font-bold text-foreground">{m.title}</h1><StatusPill status={m.status} /></div>
            <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground">
              <span className="inline-flex items-center gap-1.5"><Clock size={14} />{fmtWhen(m.scheduledStart, m.timezone)} · {m.durationMinutes} min</span>
              <span className="inline-flex items-center gap-1.5">{m.meetingType === "physical" ? <MapPin size={14} /> : <Video size={14} />}{m.meetingType === "physical" ? m.venue : "Zoom"}</span>
              <span className="inline-flex items-center gap-1.5"><Users size={14} />{m.inviteeCount} invited</span>
              {m.seriesInfo && <Link to={`/meetings/series/${m.seriesInfo.id}`} className="inline-flex items-center gap-1.5 hover:text-foreground"><Repeat size={14} />{m.seriesInfo.schedule}</Link>}
            </div>
            {m.organiser && <p className="text-xs text-muted-foreground">Organised by {m.organiser.name}</p>}
          </div>
          <div className="flex flex-wrap gap-2">
            {js === "open" && <a href={m.joinUrl!} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-bold rounded-lg bg-[#C9A24B] text-[#15171C]" data-testid="join-btn"><Video size={16} />Join Zoom</a>}
            {js === "early" && <span className="text-xs text-muted-foreground self-center" data-testid="join-early">Join opens at {fmtClock(m.joinOpensAt, m.timezone)}</span>}
            {m.canEdit && <button type="button" className={btn} onClick={() => setEditing(true)}><Pencil size={14} />Edit</button>}
            {m.canManage && m.status === "Scheduled" && <button type="button" className={btn} onClick={() => setConfirmCancel(true)}><XCircle size={14} />Cancel meeting</button>}
            {m.canManage && m.meetingType === "zoom" && past && m.status !== "Cancelled" && (
              <button type="button" className={btn} disabled={busy} onClick={() => run(async () => set(await refreshMeeting(m.id)), "Refreshed from Zoom")}><RefreshCw size={14} />Refresh from Zoom</button>
            )}
            {m.canManage && !m.linkedProject && <button type="button" className={btn} onClick={createProjectFromMeeting}><FolderPlus size={14} />Create project</button>}
          </div>
        </div>
        {m.clashNote && (
          <div className="mt-4 flex gap-2 text-sm bg-amber-50 border border-amber-200 text-amber-900 rounded-lg p-3" data-testid="clash-note">
            <AlertTriangle size={16} className="flex-shrink-0 mt-0.5" />
            <span>{m.clashNote} {m.canEdit && <button type="button" onClick={() => setEditing(true)} className="font-semibold underline cursor-pointer">Choose another time</button>}</span>
          </div>
        )}
        {m.meetingType === "zoom" && ["Scheduled", "Started"].includes(m.status) && (
          <p className="mt-3 text-xs text-[#8A6A1F]">Join with your official RLK Zoom account (your PMS email). The meeting opens 5 minutes before the start; there is no waiting room.</p>
        )}
        {m.hostKey && (
          <div className="mt-3 inline-flex items-center gap-2 text-sm bg-[#15171C] text-[#E9E6DD] rounded-lg px-3 py-2" data-testid="host-key">
            <KeyRound size={14} className="text-[#C9A24B]" /> Host key (only you can see this): <b className="tracking-[0.2em] text-[#C9A24B]">{m.hostKey}</b>
            <span className="text-xs text-[#9DA1AB]">In Zoom: Participants → Claim host</span>
          </div>
        )}
      </header>

      <nav className="flex gap-1 overflow-x-auto border-b border-border" role="tablist">
        {tabs.map((t) => (
          <button key={t.id} type="button" role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}
            className={`px-4 py-2.5 text-sm font-semibold whitespace-nowrap border-b-2 -mb-px cursor-pointer ${tab === t.id ? "border-[#C9A24B] text-foreground" : "border-transparent text-muted-foreground hover:text-foreground"}`}>
            {t.label}{t.badge !== undefined && <span className="ml-1.5 text-xs text-muted-foreground">{t.badge}</span>}
          </button>
        ))}
      </nav>

      {tab === "details" && <DetailsTab m={m} />}
      {tab === "minutes" && <MinutesTab m={m} onSaved={set} />}
      {tab === "actions" && <ActionsTab m={m} reload={() => q.refetch()} />}
      {tab === "attendance" && <AttendanceTab m={m} onSaved={set} />}
      {tab === "transcript" && <TranscriptTab m={m} />}

      {editing && (
        <MeetingFormDialog title="Edit meeting" submitLabel="Save changes" meetingType={m.meetingType}
          initial={{ title: m.title, agenda: m.agenda || "", start: toLocalInput(m.scheduledStart), durationMinutes: m.durationMinutes,
            recordingEnabled: m.recordingEnabled, venue: m.venue || "", invitees: m.invitees.map((i) => ({ id: i.userId, name: i.name })) }}
          onClose={() => setEditing(false)}
          onSubmit={async (v) => {
            const d = await updateMeeting(m.id, { title: v.title.trim(), agenda: v.agenda, startTime: new Date(v.start).toISOString(),
              durationMinutes: v.durationMinutes, recordingEnabled: v.recordingEnabled, venue: m.meetingType === "physical" ? v.venue : undefined,
              inviteeIds: v.invitees.map((i) => i.id) });
            set(d);
            notifySuccess("Meeting updated. Invitees have been told what changed.");
          }} />
      )}
      {confirmCancel && (
        <Dlg title="Cancel this meeting?" onClose={() => setConfirmCancel(false)} size="sm">
          <p className="text-sm text-foreground">Everyone invited gets a cancellation email{m.meetingType === "zoom" ? ", and the Zoom meeting is deleted" : ""}.</p>
          <div className="flex justify-end gap-2 mt-5">
            <button type="button" className={btn} onClick={() => setConfirmCancel(false)}>Keep it</button>
            <button type="button" className="px-3 py-2 text-sm font-semibold rounded-lg bg-red-600 text-white hover:bg-red-700 cursor-pointer" disabled={busy}
              onClick={() => run(async () => { await cancelMeeting(m.id); setConfirmCancel(false); await q.refetch(); }, "Meeting cancelled")}>Cancel meeting</button>
          </div>
        </Dlg>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- details
function DetailsTab({ m }: { m: MeetingDetail }) {
  const video = m.recordings[0];
  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
      <section className={`${card} p-5 lg:col-span-2 space-y-4`}>
        <div>
          <h3 className="text-sm font-semibold text-foreground mb-1">Agenda</h3>
          <p className="text-sm text-foreground whitespace-pre-wrap">{m.agenda || "No agenda written."}</p>
        </div>
        {m.linkedProject && <p className="text-sm">Project created from this meeting: <Link to={`/projects/${m.linkedProject.id}`} className="text-blue-600 hover:underline">{m.linkedProject.name}</Link></p>}
        {m.status === "Ended" && (
          <p className="text-sm text-muted-foreground">
            Held{m.actualStart ? ` from ${fmtClock(m.actualStart, m.timezone)}` : ""}{m.actualEnd ? ` to ${fmtClock(m.actualEnd, m.timezone)}` : ""}{m.actualDurationMinutes ? ` (${m.actualDurationMinutes} min)` : ""}.
          </p>
        )}
        {m.status === "Not held" && <p className="text-sm text-red-700">This meeting did not take place{m.meetingType === "zoom" ? ": nobody joined the Zoom meeting" : ""}.</p>}
      </section>
      <section className={`${card} p-5 space-y-3`}>
        <h3 className="text-sm font-semibold text-foreground">Recording</h3>
        {m.meetingType === "physical" ? <p className="text-sm text-muted-foreground">Physical meetings are not recorded.</p>
          : !m.recordingEnabled ? <p className="text-sm text-muted-foreground">Recording was switched off for this meeting.</p>
          : !video ? <p className="text-sm text-muted-foreground">{m.status === "Ended" ? "Zoom hasn't sent the recording yet." : "Recorded on Zoom when the meeting runs."}</p>
          : m.recordingExpired ? <p className="text-sm text-muted-foreground" data-testid="recording-expired">Zoom deleted this recording on {fmtDate(m.recordingExpiresAt!, m.timezone)}. The transcript is kept in the PMS.</p>
          : (
            <div className="space-y-2" data-testid="recording-box">
              {video.playUrl && <a href={video.playUrl} target="_blank" rel="noreferrer" className={btn}><PlayCircle size={14} />Watch on Zoom</a>}
              <button type="button" className={`${btn} ml-2`} onClick={() => downloadFile(`/meetings/recordings/${video.id}/download`, `meeting-${m.id}.mp4`).catch((e) => notifyError(e.message))}><Download size={14} />Download</button>
              {m.recordingExpiresAt && <p className="text-xs text-[#8A6A1F] bg-[#FBF4E2] rounded-lg p-2" data-testid="recording-until">On Zoom until {fmtDate(m.recordingExpiresAt, m.timezone)}. The transcript stays in the PMS.</p>}
            </div>
          )}
      </section>
    </div>
  );
}

// ---------------------------------------------------------------- minutes
function MinutesTab({ m, onSaved }: { m: MeetingDetail; onSaved: (d: MeetingDetail) => void }) {
  const [items, setItems] = useState<AgendaItem[]>(() => m.agendaItems.map((a) => ({ ...a })));
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const change = (i: number, patch: Partial<AgendaItem>) => { setItems(items.map((a, k) => (k === i ? { ...a, ...patch } : a))); setDirty(true); };
  const ta = "w-full px-3 py-2 text-sm border border-border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500";

  async function save() {
    if (items.some((a) => !a.title.trim())) return notifyError("Every agenda point needs a title.");
    setBusy(true);
    try { onSaved(await saveAgenda(m.id, items)); setDirty(false); notifySuccess("Minutes saved"); }
    catch (e: any) { notifyError(e?.message || "Could not save"); } finally { setBusy(false); }
  }
  async function publish() {
    setBusy(true);
    try { if (dirty) await saveAgenda(m.id, items); onSaved(await publishMinutes(m.id)); setDirty(false); notifySuccess("Minutes published and emailed to everyone invited"); }
    catch (e: any) { notifyError(e?.message || "Could not publish"); } finally { setBusy(false); }
  }

  if (!m.canManage) {
    return (
      <section className={`${card} p-5 space-y-4`} data-testid="minutes-readonly">
        {m.agendaItems.length === 0 && <p className="text-sm text-muted-foreground">No agenda points.</p>}
        {m.agendaItems.map((a, i) => (
          <div key={a.id} className="border border-border rounded-lg p-4">
            <h4 className="font-semibold text-foreground">{i + 1}. {a.title}</h4>
            {a.discussion && <p className="text-sm mt-2 whitespace-pre-wrap"><span className="text-muted-foreground">Discussion: </span>{a.discussion}</p>}
            {a.decisions && <p className="text-sm mt-1 whitespace-pre-wrap"><span className="text-muted-foreground">Decisions: </span>{a.decisions}</p>}
          </div>
        ))}
        {m.minutesPublishedAt ? <p className="text-xs text-muted-foreground">Published {fmtWhen(m.minutesPublishedAt, m.timezone)}</p> : <p className="text-xs text-muted-foreground">Minutes not published yet.</p>}
      </section>
    );
  }
  return (
    <section className={`${card} p-5 space-y-4`} data-testid="minutes-editor">
      {items.map((a, i) => (
        <div key={a.id ?? `new-${i}`} className="border border-border rounded-lg p-4 space-y-2">
          <div className="flex gap-2 items-center">
            <span className="text-sm font-semibold text-muted-foreground w-6">{i + 1}.</span>
            <input value={a.title} onChange={(e) => change(i, { title: e.target.value })} aria-label={`Agenda point ${i + 1}`} maxLength={300}
              className="flex-1 px-3 py-2 text-sm font-semibold border border-border rounded-lg" />
            <button type="button" aria-label="Remove point" onClick={() => { setItems(items.filter((_, k) => k !== i)); setDirty(true); }} className="p-2 rounded-lg hover:bg-muted text-muted-foreground cursor-pointer"><Trash2 size={15} /></button>
          </div>
          <textarea value={a.discussion || ""} onChange={(e) => change(i, { discussion: e.target.value })} rows={2} placeholder="Discussion: what was said, in short" aria-label={`Discussion for point ${i + 1}`} className={ta} />
          <textarea value={a.decisions || ""} onChange={(e) => change(i, { decisions: e.target.value })} rows={2} placeholder="Decisions: what was agreed (one per line)" aria-label={`Decisions for point ${i + 1}`} className={ta} />
        </div>
      ))}
      <button type="button" className={btn} onClick={() => { setItems([...items, { title: "", presenter: null, minutesAllotted: null, discussion: null, decisions: null }]); setDirty(true); }}><Plus size={14} />Add agenda point</button>
      <div className="flex flex-wrap items-center justify-end gap-2 border-t border-border pt-4">
        {m.minutesPublishedAt && <span className="text-xs text-muted-foreground mr-auto" data-testid="minutes-published">Published {fmtWhen(m.minutesPublishedAt, m.timezone)}</span>}
        <button type="button" className={btn} disabled={busy || !dirty} onClick={save}>Save</button>
        <button type="button" className={dark} disabled={busy} onClick={publish}><Send size={14} />{m.minutesPublishedAt ? "Publish again" : "Publish minutes"}</button>
      </div>
      <p className="text-xs text-muted-foreground">Publishing emails the decisions and action items to everyone invited.</p>
    </section>
  );
}

// ---------------------------------------------------------------- actions
function ActionsTab({ m, reload }: { m: MeetingDetail; reload: () => void }) {
  const { currentUser } = useAuth();
  const [text, setText] = useState("");
  const [owner, setOwner] = useState<{ id: number; name: string }[]>([]);
  const [due, setDue] = useState("");
  const [taskFor, setTaskFor] = useState<MeetingAction | null>(null);
  const today = new Date().toISOString().slice(0, 10);

  async function add() {
    if (!text.trim()) return;
    try { await addAction(m.id, { text: text.trim(), ownerId: owner[0]?.id ?? null, dueDate: due || null }); setText(""); setOwner([]); setDue(""); reload(); notifySuccess("Action added"); }
    catch (e: any) { notifyError(e?.message || "Could not add"); }
  }
  async function toggle(a: MeetingAction) {
    try { await updateAction(a.id, { status: a.status === "Done" ? "Open" : "Done" }); reload(); }
    catch (e: any) { notifyError(e?.message || "Could not change"); }
  }
  async function remove(a: MeetingAction) {
    try { await deleteAction(a.id); reload(); } catch (e: any) { notifyError(e?.message || "Could not delete"); }
  }

  const row = (a: MeetingAction, carried = false) => {
    const mine = a.owner?.id === currentUser?.id;
    const canToggle = (m.canManage || mine) && !a.task;
    const overdue = a.status === "Open" && a.dueDate && a.dueDate < today;
    return (
      <li key={`${carried ? "c" : "a"}${a.id}`} className="flex flex-wrap items-center gap-3 px-4 py-3" data-testid={carried ? "carried-action" : "action-row"}>
        <button type="button" disabled={!canToggle} onClick={() => toggle(a)} aria-label={a.status === "Done" ? "Mark as open" : "Mark as done"} className="cursor-pointer disabled:cursor-default">
          {a.status === "Done" ? <CheckCircle2 size={18} className="text-emerald-600" /> : <Circle size={18} className="text-muted-foreground" />}
        </button>
        <div className="flex-1 min-w-[12rem]">
          <p className={`text-sm ${a.status === "Done" ? "line-through text-muted-foreground" : "text-foreground"}`}>{a.text}</p>
          <p className="text-xs text-muted-foreground">
            {a.owner ? a.owner.name : "No one assigned"}{a.dueDate ? ` · by ${fmtDate(a.dueDate + "T12:00:00Z")}` : ""}
            {overdue && <span className="text-red-600 font-semibold"> · overdue</span>}
            {carried && a.fromMeeting && <> · from <Link className="text-blue-600 hover:underline" to={`/meetings/${a.fromMeeting.id}`}>{fmtDate(a.fromMeeting.date)}</Link></>}
            {a.task && <> · task <Link className="text-blue-600 hover:underline" to={`/tasks/${a.task.id}`}>{a.task.title}</Link> ({a.task.status})</>}
          </p>
        </div>
        {m.canManage && !carried && !a.task && <button type="button" className={btn} onClick={() => setTaskFor(a)}><ListChecks size={14} />Make task</button>}
        {m.canManage && !carried && <button type="button" aria-label="Delete action" className="p-2 rounded-lg hover:bg-muted text-muted-foreground cursor-pointer" onClick={() => remove(a)}><Trash2 size={15} /></button>}
      </li>
    );
  };

  return (
    <div className="space-y-5">
      {m.carriedActions.length > 0 && (
        <section className={card}>
          <h3 className="px-4 pt-4 text-sm font-semibold text-foreground">Still open from earlier meetings</h3>
          <ul className="divide-y divide-border">{m.carriedActions.map((a) => row(a, true))}</ul>
        </section>
      )}
      <section className={card}>
        <h3 className="px-4 pt-4 text-sm font-semibold text-foreground">Action items from this meeting</h3>
        {m.actions.length === 0 ? <p className="px-4 py-4 text-sm text-muted-foreground">No action items yet.</p> : <ul className="divide-y divide-border">{m.actions.map((a) => row(a))}</ul>}
        {m.canManage && (
          <div className="border-t border-border p-4 grid grid-cols-1 md:grid-cols-[minmax(0,2fr)_minmax(0,1.3fr)_auto_auto] gap-3 items-end" data-testid="add-action">
            <div>
              <label className="block text-xs font-semibold text-muted-foreground uppercase tracking-wider mb-1.5" htmlFor="act-text">What</label>
              <input id="act-text" value={text} onChange={(e) => setText(e.target.value)} maxLength={500} placeholder="e.g. Get 3 quotes for tanks" className="w-full px-3 py-2 text-sm border border-border rounded-lg" />
            </div>
            <PeoplePicker label="Who" value={owner} onChange={setOwner} placeholder="Search a person" testId="act-owner" single />
            <div>
              <label className="block text-xs font-semibold text-muted-foreground uppercase tracking-wider mb-1.5" htmlFor="act-due">By when</label>
              <input id="act-due" type="date" value={due} onChange={(e) => setDue(e.target.value)} className="px-3 py-2 text-sm border border-border rounded-lg" />
            </div>
            <button type="button" className={dark} onClick={add}><Plus size={14} />Add</button>
          </div>
        )}
      </section>
      {taskFor && <MakeTaskDialog action={taskFor} m={m} onClose={() => setTaskFor(null)} onDone={reload} />}
    </div>
  );
}

function MakeTaskDialog({ action, m, onClose, onDone }: { action: MeetingAction; m: MeetingDetail; onClose: () => void; onDone: () => void }) {
  const projectsQ = useCachedQuery<Project[]>(["projects"], getProjects, [] as Project[], { staleTime: FRESH.LIVE });
  const open = projectsQ.data.filter((p) => !["Done", "Archived"].includes(p.status));
  const [pid, setPid] = useState<string>(m.project ? String(m.project.id) : m.linkedProject ? String(m.linkedProject.id) : "");
  const [busy, setBusy] = useState(false);
  async function create() {
    if (!pid) return notifyError("Choose a project for the task.");
    setBusy(true);
    try {
      const t = await createTask({ title: action.text.slice(0, 200), description: `From the meeting "${m.title}" (${fmtDate(m.scheduledStart, m.timezone)}).`,
        priority: "Medium", dueDate: action.dueDate ? `${action.dueDate}T17:00` : "", projectId: Number(pid), assigneeId: action.owner?.id });
      await updateAction(action.id, { taskId: t.id });
      notifySuccess("Task created. It shows Done here when the task is done.");
      onDone(); onClose();
    } catch (e: any) {
      notifyError(e?.message || "Could not create the task");
    } finally { setBusy(false); }
  }
  return (
    <Dlg title="Make task" onClose={onClose}>
      <div className="space-y-4" data-testid="make-task">
        <p className="text-sm text-foreground"><b>{action.text}</b>{action.owner ? ` · ${action.owner.name}` : ""}{action.dueDate ? ` · by ${fmtDate(action.dueDate + "T12:00:00Z")}` : ""}</p>
        <div>
          <label htmlFor="mt-project" className="block text-xs font-semibold text-muted-foreground uppercase tracking-wider mb-1.5">Put it in project</label>
          <select id="mt-project" value={pid} onChange={(e) => setPid(e.target.value)} className="w-full px-3 py-2 text-sm border border-border rounded-lg bg-white">
            <option value="">Choose a project…</option>
            {open.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <p className="text-xs text-muted-foreground mt-1">Every task belongs to a project. No suitable project? Use "Create project" at the top of the meeting first.</p>
        </div>
        <div className="flex justify-end gap-2">
          <button type="button" className={btn} onClick={onClose}>Cancel</button>
          <button type="button" className={dark} disabled={busy} onClick={create}>Create task</button>
        </div>
      </div>
    </Dlg>
  );
}

// ---------------------------------------------------------------- attendance
const MARKS = ["Present", "Late", "Absent", "Excused"] as const;
function AttendanceTab({ m, onSaved }: { m: MeetingDetail; onSaved: (d: MeetingDetail) => void }) {
  const [marks, setMarks] = useState<Record<number, string | null>>(() => Object.fromEntries(m.invitees.map((i) => [i.userId, i.attendance])));
  const [busy, setBusy] = useState(false);
  const canMark = m.canManage && m.meetingType === "physical" && new Date(m.scheduledStart).getTime() - 30 * 60_000 <= Date.now() && m.status !== "Cancelled";

  async function save() {
    setBusy(true);
    try { onSaved(await saveAttendance(m.id, m.invitees.map((i) => ({ userId: i.userId, attendance: marks[i.userId] ?? null })))); notifySuccess("Attendance saved"); }
    catch (e: any) { notifyError(e?.message || "Could not save"); } finally { setBusy(false); }
  }
  async function held(v: boolean) {
    try { onSaved(await setHeld(m.id, v)); notifySuccess(v ? "Marked as held" : "Marked as not held"); } catch (e: any) { notifyError(e?.message || "Could not change"); }
  }

  return (
    <div className="space-y-5">
      <section className={card} data-testid="attendance">
        <div className="flex flex-wrap items-center justify-between gap-2 px-4 pt-4">
          <h3 className="text-sm font-semibold text-foreground">People invited ({m.inviteeCount})</h3>
          {m.meetingType === "zoom" && <p className="text-xs text-muted-foreground">Recorded by Zoom from each person's official account.</p>}
        </div>
        <ul className="divide-y divide-border mt-2">
          {m.invitees.map((i) => (
            <li key={i.userId} className="flex flex-wrap items-center gap-3 px-4 py-2.5">
              <div className="flex-1 min-w-[12rem]"><p className="text-sm text-foreground">{i.name}</p><p className="text-xs text-muted-foreground">{i.email}</p></div>
              {m.meetingType === "zoom" ? (
                <span className="text-xs text-muted-foreground w-56 text-right">
                  {m.status === "Ended" ? (i.attended ? <span className="text-emerald-700 font-semibold">Attended · {fmtSecs(i.totalDurationSeconds)}{i.firstJoined ? ` · joined ${fmtClock(i.firstJoined, m.timezone)}` : ""}</span> : <span className="text-red-700">Did not attend</span>) : "—"}
                </span>
              ) : canMark ? (
                <div className="flex gap-1" role="radiogroup" aria-label={`Attendance for ${i.name}`}>
                  {MARKS.map((k) => (
                    <button key={k} type="button" role="radio" aria-checked={marks[i.userId] === k} onClick={() => setMarks({ ...marks, [i.userId]: marks[i.userId] === k ? null : k })}
                      className={`px-2.5 py-1 text-xs font-semibold rounded-md border cursor-pointer ${marks[i.userId] === k ? "bg-[#15171C] text-white border-[#15171C]" : "border-border hover:bg-muted"}`}>{k}</button>
                  ))}
                </div>
              ) : <span className="text-xs text-muted-foreground">{i.attendance || "—"}</span>}
            </li>
          ))}
        </ul>
        {canMark && (
          <div className="flex flex-wrap justify-end gap-2 border-t border-border p-4">
            <button type="button" className={btn} onClick={() => setMarks(Object.fromEntries(m.invitees.map((i) => [i.userId, "Present"])))}>Everyone present</button>
            <button type="button" className={dark} disabled={busy} onClick={save}>Save attendance</button>
          </div>
        )}
      </section>
      {m.meetingType === "physical" && m.canManage && Date.now() >= new Date(m.scheduledStart).getTime() && m.status !== "Cancelled" && (
        <section className={`${card} p-4 flex flex-wrap items-center gap-3`}>
          <p className="text-sm text-foreground flex-1">Status: <b>{statusLabel(m.status)}</b></p>
          <button type="button" className={btn} onClick={() => held(true)}>Mark held</button>
          <button type="button" className={btn} onClick={() => held(false)}>Mark not held</button>
        </section>
      )}
      {m.guests.length > 0 && (
        <section className={card}>
          <h3 className="px-4 pt-4 text-sm font-semibold text-foreground">Others who joined</h3>
          <p className="px-4 text-xs text-muted-foreground">Not matched to an invitee, e.g. someone who joined with a different account.</p>
          <ul className="divide-y divide-border mt-2">
            {m.guests.map((g, k) => <li key={k} className="flex justify-between px-4 py-2 text-sm"><span>{g.name || g.email || "Unknown"}</span><span className="text-xs text-muted-foreground">{fmtSecs(g.durationSeconds)}</span></li>)}
          </ul>
        </section>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- transcript
function TranscriptTab({ m }: { m: MeetingDetail }) {
  const [q, setQ] = useState("");
  const entries = m.transcript?.entries ?? [];
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = useMemo(() => (words.length ? entries.filter((e) => words.every((w) => `${e.speaker || ""} ${e.text}`.toLowerCase().includes(w))) : entries), [entries, q]);
  if (!m.transcript) {
    return (
      <section className={`${card} p-6 text-sm text-muted-foreground`} data-testid="no-transcript">
        {!m.recordingEnabled ? "Recording was off, so Zoom made no transcript." : m.status === "Ended" ? "Zoom hasn't sent the transcript yet. It usually arrives within an hour or two after the meeting." : "The transcript appears here after the meeting."}
      </section>
    );
  }
  const mark = (t: string) => {
    if (!words.length) return t;
    const src = words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|");
    const re = new RegExp(`(${src})`, "ig");
    const one = new RegExp(`^(${src})$`, "i");
    return t.split(re).map((part, i) => (one.test(part) ? <mark key={i} className="bg-[#F4E3B5] rounded px-0.5">{part}</mark> : <React.Fragment key={i}>{part}</React.Fragment>));
  };
  return (
    <section className={card} data-testid="transcript">
      <div className="flex flex-wrap items-center gap-2 p-4 border-b border-border">
        <div className="relative flex-1 min-w-[12rem]">
          <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-muted-foreground" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search the transcript" aria-label="Search the transcript" className="w-full pl-8 pr-3 py-2 text-sm border border-border rounded-lg" />
        </div>
        <span className="text-xs text-muted-foreground">{shown.length} of {entries.length} lines</span>
        <button type="button" className={btn} onClick={() => downloadFile(`/meetings/${m.id}/transcript.txt`, `transcript-${m.id}.txt`).catch((e) => notifyError(e.message))}><Download size={14} />Download</button>
      </div>
      <ol className="divide-y divide-border">
        {shown.map((e, i) => (
          <li key={i} className="grid grid-cols-[4.5rem_minmax(0,1fr)] gap-3 px-4 py-2.5 text-sm">
            <time className="text-xs text-muted-foreground tabular-nums pt-0.5">{fmtSecs(e.start)}</time>
            <p><b className="text-[#8A6A1F]">{e.speaker || "Speaker"}:</b> {mark(e.text)}</p>
          </li>
        ))}
      </ol>
      <p className="px-4 py-3 text-xs text-muted-foreground border-t border-border">Made by Zoom. Speaker names are the names people used in Zoom. Kept permanently in the PMS.</p>
    </section>
  );
}
