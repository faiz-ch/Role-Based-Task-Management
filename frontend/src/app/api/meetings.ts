import { apiFetch, getAccessToken, API_BASE_URL } from "./client";

/* Meetings: project meetings and department meetings (one-off or repeating), Zoom or physical. */

export type MeetingStatus = "Scheduled" | "Started" | "Ended" | "Cancelled" | "Not held";
export const statusLabel = (s: string) => (s === "Ended" ? "Held" : s);

export interface Person { id: number; name: string; email: string }
export interface PersonHit extends Person { designation: string | null; department: string | null; station: string | null }

export interface MeetingSummary {
  id: number;
  title: string;
  meetingType: "zoom" | "physical";
  venue: string | null;
  project: { id: number; name: string } | null;
  series: { id: number; title: string; repeat: string } | null;
  scheduledStart: string;
  durationMinutes: number;
  timezone: string;
  status: MeetingStatus;
  joinUrl: string | null;
  inviteeCount: number;
  attendedCount: number;
  meInvited: boolean;
  meAttended: boolean;
  hasTranscript: boolean;
  hasMinutes: boolean;
  minutesPublished: boolean;
  clashNote: string | null;
  recordingEnabled: boolean;
  actualStart: string | null;
  actualEnd: string | null;
  actualDurationMinutes: number | null;
  cancelledAt: string | null;
}

export interface MeetingInvitee {
  userId: number; name: string; email: string; source: string; attendance: string | null; attended: boolean;
  firstJoined: string | null; lastLeft: string | null; totalDurationSeconds: number;
}
export interface AgendaItem {
  id?: number; title: string; presenter: Person | null; minutesAllotted: number | null; discussion: string | null; decisions: string | null;
}
export interface MeetingAction {
  id: number; meetingId: number; text: string; owner: Person | null; dueDate: string | null; status: "Open" | "Done";
  task: { id: number; title: string; status: string } | null; fromMeeting: { id: number; date: string } | null;
}
export interface TranscriptEntry { start: number; speaker: string | null; text: string }

export interface MeetingDetail extends MeetingSummary {
  agenda: string | null;
  organiser: Person | null;
  invitees: MeetingInvitee[];
  guests: { name: string | null; email: string | null; durationSeconds: number; joinTime: string | null }[];
  recordings: { id: number; fileType: string | null; recordingType: string | null; fileSizeBytes: number | null; playUrl: string | null; recordingStart: string | null; recordingEnd: string | null }[];
  recordingExpiresAt: string | null;
  recordingExpired: boolean;
  transcript: { entries: TranscriptEntry[]; fetchedAt: string | null } | null;
  agendaItems: AgendaItem[];
  actions: MeetingAction[];
  carriedActions: MeetingAction[];
  minutesPublishedAt: string | null;
  linkedProject: { id: number; name: string } | null;
  seriesInfo: { id: number; title: string; schedule: string; isActive: boolean; pairs: { stationId: number; departmentId: number }[] } | null;
  canManage: boolean;
  isOrganiser: boolean;
  canEdit: boolean;
  hostKey: string | null;
  joinOpensAt: string;
}

export interface ZoomStatus { configured: boolean; hostAccounts: number; gapMinutes: number; joinMinutesBefore: number; recordingKeepDays: number; canCreateDepartmentMeetings: boolean }

export interface SeriesDetail {
  id: number; title: string; agenda: string | null; meetingType: "zoom" | "physical"; venue: string | null; timezone: string;
  repeat: "none" | "weekly" | "biweekly" | "monthly"; startDate: string; startTime: string; durationMinutes: number; endDate: string | null;
  recordingEnabled: boolean; isActive: boolean; schedule: string; organiser: Person | null;
  audience: { stationId: number; departmentId: number; station: string; department: string }[];
  people: { userId: number; mode: "add" | "remove"; name: string }[];
  canManage: boolean; meetings: MeetingSummary[];
}

const person = (p: any): Person | null => (p ? { id: p.id, name: p.name, email: p.email } : null);

export function mapSummary(m: any): MeetingSummary {
  return {
    id: m.id, title: m.title, meetingType: m.meeting_type || "zoom", venue: m.venue ?? null, project: m.project ?? null, series: m.series ?? null,
    scheduledStart: m.scheduled_start, durationMinutes: m.duration_minutes, timezone: m.timezone, status: m.status, joinUrl: m.join_url ?? null,
    inviteeCount: m.invitee_count ?? 0, attendedCount: m.attended_count ?? 0, meInvited: !!m.me_invited, meAttended: !!m.me_attended,
    hasTranscript: !!m.has_transcript, hasMinutes: !!m.has_minutes, minutesPublished: !!m.minutes_published, clashNote: m.clash_note ?? null,
    recordingEnabled: !!m.recording_enabled, actualStart: m.actual_start ?? null, actualEnd: m.actual_end ?? null,
    actualDurationMinutes: m.actual_duration_minutes ?? null, cancelledAt: m.cancelled_at ?? null,
  };
}

const mapAction = (a: any): MeetingAction => ({
  id: a.id, meetingId: a.meeting_id, text: a.text, owner: person(a.owner), dueDate: a.due_date ?? null, status: a.status,
  task: a.task ?? null, fromMeeting: a.from_meeting ?? null,
});

export function mapDetail(m: any): MeetingDetail {
  return {
    ...mapSummary(m),
    agenda: m.agenda ?? null, organiser: person(m.organiser),
    invitees: (m.invitees || []).map((i: any) => ({
      userId: i.user_id, name: i.name, email: i.email, source: i.source, attendance: i.attendance ?? null, attended: !!i.attended,
      firstJoined: i.first_joined ?? null, lastLeft: i.last_left ?? null, totalDurationSeconds: i.total_duration_seconds ?? 0,
    })),
    guests: (m.guests || []).map((g: any) => ({ name: g.name, email: g.email, durationSeconds: g.duration_seconds ?? 0, joinTime: g.join_time ?? null })),
    recordings: (m.recordings || []).map((r: any) => ({
      id: r.id, fileType: r.file_type, recordingType: r.recording_type, fileSizeBytes: r.file_size_bytes, playUrl: r.play_url,
      recordingStart: r.recording_start, recordingEnd: r.recording_end,
    })),
    recordingExpiresAt: m.recording_expires_at ?? null, recordingExpired: !!m.recording_expired,
    transcript: m.transcript ? { entries: m.transcript.entries || [], fetchedAt: m.transcript.fetched_at ?? null } : null,
    agendaItems: (m.agenda_items || []).map((a: any) => ({
      id: a.id, title: a.title, presenter: person(a.presenter), minutesAllotted: a.minutes_allotted ?? null, discussion: a.discussion ?? null, decisions: a.decisions ?? null,
    })),
    actions: (m.actions || []).map(mapAction), carriedActions: (m.carried_actions || []).map(mapAction),
    minutesPublishedAt: m.minutes_published_at ?? null, linkedProject: m.linked_project ?? null,
    seriesInfo: m.series_info ? {
      id: m.series_info.id, title: m.series_info.title, schedule: m.series_info.schedule, isActive: m.series_info.is_active,
      pairs: (m.series_info.pairs || []).map((p: any) => ({ stationId: p.station_id, departmentId: p.department_id })),
    } : null,
    canManage: !!m.can_manage, isOrganiser: !!m.is_organiser, canEdit: !!m.can_edit, hostKey: m.host_key ?? null, joinOpensAt: m.join_opens_at,
  };
}

// ---------------------------------------------------------------- calls
export async function getZoomStatus(): Promise<ZoomStatus> {
  const d = await apiFetch("/meetings/zoom-status");
  return { configured: d.configured, hostAccounts: d.host_accounts, gapMinutes: d.gap_minutes, joinMinutesBefore: d.join_minutes_before,
    recordingKeepDays: d.recording_keep_days, canCreateDepartmentMeetings: d.can_create_department_meetings };
}

export async function searchPeople(q: string): Promise<PersonHit[]> {
  return apiFetch(`/meetings/people?q=${encodeURIComponent(q)}&limit=30`);
}

export interface MeetingFilters {
  when: "upcoming" | "past" | "all"; projectId?: number; seriesId?: number; status?: string[]; kind?: "project" | "department";
  dateFrom?: string; dateTo?: string; hasTranscript?: boolean; q?: string;
}
export async function listMyMeetings(f: MeetingFilters): Promise<MeetingSummary[]> {
  const p = new URLSearchParams({ when: f.when });
  if (f.projectId) p.set("project_id", String(f.projectId));
  if (f.seriesId) p.set("series_id", String(f.seriesId));
  if (f.status?.length) p.set("status", f.status.join(","));
  if (f.kind) p.set("kind", f.kind);
  if (f.dateFrom) p.set("date_from", f.dateFrom);
  if (f.dateTo) p.set("date_to", f.dateTo);
  if (f.hasTranscript !== undefined) p.set("has_transcript", String(f.hasTranscript));
  if (f.q) p.set("q", f.q);
  return (await apiFetch(`/meetings?${p}`)).map(mapSummary);
}

export async function getProjectMeetings(projectId: number): Promise<MeetingSummary[]> {
  return (await apiFetch(`/meetings/projects/${projectId}/meetings`)).map(mapSummary);
}

export async function createMeeting(projectId: number, data: {
  title: string; agenda: string | null; startTime: string; durationMinutes: number; timezone: string; recordingEnabled: boolean; inviteeIds: number[];
}): Promise<MeetingSummary> {
  return mapSummary(await apiFetch(`/meetings/projects/${projectId}/meetings`, {
    method: "POST",
    body: JSON.stringify({ title: data.title, agenda: data.agenda, start_time: data.startTime, duration_minutes: data.durationMinutes,
      timezone: data.timezone, recording_enabled: data.recordingEnabled, invitee_ids: data.inviteeIds }),
  }));
}

export async function getMeeting(id: number): Promise<MeetingDetail> {
  return mapDetail(await apiFetch(`/meetings/${id}`));
}

export async function updateMeeting(id: number, data: {
  title?: string; agenda?: string; startTime?: string; durationMinutes?: number; venue?: string; recordingEnabled?: boolean; inviteeIds?: number[];
}): Promise<MeetingDetail> {
  const body: any = {};
  if (data.title !== undefined) body.title = data.title;
  if (data.agenda !== undefined) body.agenda = data.agenda;
  if (data.startTime !== undefined) body.start_time = data.startTime;
  if (data.durationMinutes !== undefined) body.duration_minutes = data.durationMinutes;
  if (data.venue !== undefined) body.venue = data.venue;
  if (data.recordingEnabled !== undefined) body.recording_enabled = data.recordingEnabled;
  if (data.inviteeIds !== undefined) body.invitee_ids = data.inviteeIds;
  return mapDetail(await apiFetch(`/meetings/${id}`, { method: "PATCH", body: JSON.stringify(body) }));
}

export async function cancelMeeting(id: number): Promise<void> {
  await apiFetch(`/meetings/${id}`, { method: "DELETE" });
}
export async function refreshMeeting(id: number): Promise<MeetingDetail> {
  return mapDetail(await apiFetch(`/meetings/${id}/sync`, { method: "POST" }));
}
export async function saveAgenda(id: number, items: AgendaItem[]): Promise<MeetingDetail> {
  return mapDetail(await apiFetch(`/meetings/${id}/agenda`, {
    method: "PUT",
    body: JSON.stringify(items.map((a) => ({ id: a.id ?? null, title: a.title, presenter_id: a.presenter?.id ?? null,
      minutes_allotted: a.minutesAllotted, discussion: a.discussion, decisions: a.decisions }))),
  }));
}
export async function addAction(id: number, a: { text: string; ownerId: number | null; dueDate: string | null }): Promise<MeetingAction> {
  return mapAction(await apiFetch(`/meetings/${id}/actions`, { method: "POST", body: JSON.stringify({ text: a.text, owner_id: a.ownerId, due_date: a.dueDate }) }));
}
export async function updateAction(actionId: number, a: { text?: string; ownerId?: number | null; dueDate?: string | null; status?: "Open" | "Done"; taskId?: number }): Promise<MeetingAction> {
  const body: any = {};
  if (a.text !== undefined) body.text = a.text;
  if (a.ownerId !== undefined) body.owner_id = a.ownerId ?? 0;
  if (a.dueDate !== undefined) { if (a.dueDate) body.due_date = a.dueDate; else body.clear_due_date = true; }
  if (a.status) body.status = a.status;
  if (a.taskId !== undefined) body.task_id = a.taskId;
  return mapAction(await apiFetch(`/meetings/actions/${actionId}`, { method: "PATCH", body: JSON.stringify(body) }));
}
export async function deleteAction(actionId: number): Promise<void> {
  await apiFetch(`/meetings/actions/${actionId}`, { method: "DELETE" });
}
export async function saveAttendance(id: number, rows: { userId: number; attendance: string | null }[]): Promise<MeetingDetail> {
  return mapDetail(await apiFetch(`/meetings/${id}/attendance`, { method: "PUT", body: JSON.stringify(rows.map((r) => ({ user_id: r.userId, attendance: r.attendance }))) }));
}
export async function setHeld(id: number, held: boolean): Promise<MeetingDetail> {
  return mapDetail(await apiFetch(`/meetings/${id}/held`, { method: "POST", body: JSON.stringify({ held }) }));
}
export async function publishMinutes(id: number): Promise<MeetingDetail> {
  return mapDetail(await apiFetch(`/meetings/${id}/publish-minutes`, { method: "POST" }));
}
export async function linkProject(id: number, projectId: number): Promise<void> {
  await apiFetch(`/meetings/${id}/link-project`, { method: "POST", body: JSON.stringify({ project_id: projectId }) });
}

/** Download a file the API serves behind login (transcript, recording). */
export async function downloadFile(path: string, filename: string): Promise<void> {
  const res = await fetch(`${API_BASE_URL}${path}`, { headers: { Authorization: `Bearer ${getAccessToken() || ""}` } });
  if (!res.ok) {
    let msg = "Download failed";
    try { msg = (await res.json()).detail || msg; } catch { /* not JSON */ }
    throw new Error(msg);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

// ---------------------------------------------------------------- department meetings
export interface SeriesInput {
  title: string; agenda: string; meetingType: "zoom" | "physical"; venue: string; timezone: string;
  repeat: "none" | "weekly" | "biweekly" | "monthly"; startDate: string; startTime: string; durationMinutes: number; endDate: string | null;
  recordingEnabled: boolean; pairs: { stationId: number; departmentId: number }[]; addUserIds: number[]; removeUserIds: number[];
}
const seriesBody = (s: Partial<SeriesInput>) => {
  const b: any = {};
  if (s.title !== undefined) b.title = s.title;
  if (s.agenda !== undefined) b.agenda = s.agenda;
  if (s.meetingType !== undefined) b.meeting_type = s.meetingType;
  if (s.venue !== undefined) b.venue = s.venue;
  if (s.timezone !== undefined) b.timezone = s.timezone;
  if (s.repeat !== undefined) b.repeat = s.repeat;
  if (s.startDate !== undefined) b.start_date = s.startDate;
  if (s.startTime !== undefined) b.start_time = s.startTime;
  if (s.durationMinutes !== undefined) b.duration_minutes = s.durationMinutes;
  if (s.endDate !== undefined) { if (s.endDate) b.end_date = s.endDate; else b.clear_end_date = true; }
  if (s.recordingEnabled !== undefined) b.recording_enabled = s.recordingEnabled;
  if (s.pairs !== undefined) b.pairs = s.pairs.map((p) => ({ station_id: p.stationId, department_id: p.departmentId }));
  if (s.addUserIds !== undefined) b.add_user_ids = s.addUserIds;
  if (s.removeUserIds !== undefined) b.remove_user_ids = s.removeUserIds;
  return b;
};

export async function previewAudience(pairs: { stationId: number; departmentId: number }[], add: number[], remove: number[]): Promise<{ count: number; sample: string[] }> {
  return apiFetch("/meetings/series/preview-audience", { method: "POST", body: JSON.stringify(seriesBody({ pairs, addUserIds: add, removeUserIds: remove })) });
}
export async function createSeries(s: SeriesInput): Promise<{ id: number; meetingsCreated: number; clashes: { meetingId: number; date: string; note: string }[] }> {
  const body = seriesBody(s);
  delete body.clear_end_date;
  const d = await apiFetch("/meetings/series", { method: "POST", body: JSON.stringify(body) });
  return { id: d.id, meetingsCreated: d.meetings_created, clashes: (d.clashes || []).map((c: any) => ({ meetingId: c.meeting_id, date: c.date, note: c.note })) };
}
export async function getSeries(id: number): Promise<SeriesDetail> {
  const d = await apiFetch(`/meetings/series/${id}`);
  return {
    id: d.id, title: d.title, agenda: d.agenda, meetingType: d.meeting_type, venue: d.venue, timezone: d.timezone, repeat: d.repeat,
    startDate: d.start_date, startTime: d.start_time, durationMinutes: d.duration_minutes, endDate: d.end_date, recordingEnabled: d.recording_enabled,
    isActive: d.is_active, schedule: d.schedule, organiser: person(d.organiser),
    audience: (d.audience || []).map((a: any) => ({ stationId: a.station_id, departmentId: a.department_id, station: a.station, department: a.department })),
    people: (d.people || []).map((p: any) => ({ userId: p.user_id, mode: p.mode, name: p.name })),
    canManage: d.can_manage, meetings: (d.meetings || []).map(mapSummary),
  };
}
export async function updateSeries(id: number, s: Partial<SeriesInput>): Promise<{ changes: string[]; clashes: { meetingId: number; date: string; note: string }[] }> {
  const d = await apiFetch(`/meetings/series/${id}`, { method: "PATCH", body: JSON.stringify(seriesBody(s)) });
  return { changes: d.changes || [], clashes: (d.clashes || []).map((c: any) => ({ meetingId: c.meeting_id, date: c.date, note: c.note })) };
}
export async function endSeries(id: number): Promise<number> {
  return (await apiFetch(`/meetings/series/${id}/end`, { method: "POST" })).cancelled;
}

// ---------------------------------------------------------------- formatting
export function fmtWhen(iso: string, tz = "Asia/Karachi"): string {
  return new Date(iso).toLocaleString("en-GB", { timeZone: tz, weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}
export function fmtDate(iso: string, tz = "Asia/Karachi"): string {
  return new Date(iso).toLocaleDateString("en-GB", { timeZone: tz, day: "numeric", month: "short", year: "numeric" });
}
export function fmtClock(iso: string, tz = "Asia/Karachi"): string {
  return new Date(iso).toLocaleTimeString("en-GB", { timeZone: tz, hour: "2-digit", minute: "2-digit" });
}
export function fmtSecs(s: number): string {
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = Math.floor(s % 60);
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")}` : `${m}:${String(x).padStart(2, "0")}`;
}
export const repeatLabel: Record<string, string> = { none: "Once", weekly: "Every week", biweekly: "Every 2 weeks", monthly: "Every month" };
