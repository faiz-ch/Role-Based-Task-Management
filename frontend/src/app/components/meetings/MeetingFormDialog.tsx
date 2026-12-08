import React, { useState } from "react";
import { Info } from "lucide-react";
import { Dlg } from "../Dlg";
import { FldInput } from "../FldInput";
import { DatePicker } from "../DatePicker";
import { PeoplePicker } from "./PeoplePicker";

export interface MeetingFormValue {
  title: string;
  agenda: string;
  start: string; // datetime-local, the person's own time
  durationMinutes: number;
  recordingEnabled: boolean;
  venue: string;
  invitees: { id: number; name: string }[];
}

const DURATIONS = [15, 30, 45, 60, 90, 120, 180];
const pad = (n: number) => String(n).padStart(2, "0");
export function toLocalInput(iso: string): string {
  const d = new Date(iso);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/**
 * Schedule or edit one meeting. A time clash from the server (409) is shown inside
 * the form, so the person can pick another time without losing what they typed.
 */
export function MeetingFormDialog({ title, initial, meetingType = "zoom", submitLabel, onClose, onSubmit, gapMinutes = 10 }: {
  title: string;
  initial: MeetingFormValue;
  meetingType?: "zoom" | "physical";
  submitLabel: string;
  onClose: () => void;
  onSubmit: (v: MeetingFormValue) => Promise<void>;
  gapMinutes?: number;
}) {
  const [f, setF] = useState<MeetingFormValue>(initial);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit() {
    if (!f.title.trim()) return setErr("Please enter a title.");
    if (!f.start) return setErr("Please choose the date and time.");
    if (new Date(f.start) <= new Date()) return setErr("The start time must be in the future.");
    if (f.invitees.length === 0) return setErr("Invite at least one person.");
    if (meetingType === "physical" && !f.venue.trim()) return setErr("Please enter the venue.");
    setBusy(true);
    setErr(null);
    try {
      await onSubmit(f);
      onClose();
    } catch (e: any) {
      setErr(e?.message || "Could not save the meeting.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dlg title={title} onClose={onClose} size="lg">
      <div className="space-y-4" data-testid="meeting-form">
        <FldInput label="Title" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="e.g. Weekly progress review" autoFocus maxLength={200} />
        <div>
          <label className="block text-xs font-semibold text-muted-foreground uppercase tracking-wider mb-1.5">Agenda</label>
          <textarea value={f.agenda} onChange={(e) => setF({ ...f, agenda: e.target.value })} rows={3} maxLength={4000}
            placeholder="What will be discussed"
            className="w-full px-3 py-2 text-sm border border-border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500" />
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-semibold text-muted-foreground uppercase tracking-wider mb-1.5">Date and time</label>
            <DatePicker value={f.start} onChange={(v) => setF({ ...f, start: v })} />
          </div>
          <div>
            <label htmlFor="mf-duration" className="block text-xs font-semibold text-muted-foreground uppercase tracking-wider mb-1.5">Duration</label>
            <select id="mf-duration" value={f.durationMinutes} onChange={(e) => setF({ ...f, durationMinutes: Number(e.target.value) })}
              className="w-full px-3 py-2 text-sm border border-border rounded-lg bg-white">
              {[...new Set([...DURATIONS, f.durationMinutes])].sort((a, b) => a - b).map((d) => <option key={d} value={d}>{d < 60 ? `${d} minutes` : `${d / 60} hour${d > 60 ? "s" : ""}`}</option>)}
            </select>
          </div>
        </div>
        {meetingType === "physical" ? (
          <FldInput label="Venue" value={f.venue} onChange={(e) => setF({ ...f, venue: e.target.value })} placeholder="e.g. Boardroom, RLMC Admin Block" maxLength={200} />
        ) : (
          <label className="flex items-center gap-2 text-sm cursor-pointer">
            <input type="checkbox" checked={f.recordingEnabled} onChange={(e) => setF({ ...f, recordingEnabled: e.target.checked })} className="w-4 h-4 accent-blue-600" />
            Record on Zoom (needed for the transcript)
          </label>
        )}
        <PeoplePicker label="Invitees" value={f.invitees} onChange={(v) => setF({ ...f, invitees: v })} testId="mf-invitees" />
        {meetingType === "zoom" && (
          <p className="flex gap-2 text-xs text-[#8A6A1F] bg-[#FBF4E2] border border-[#E8D5A6] rounded-lg p-3">
            <Info size={14} className="flex-shrink-0 mt-0.5" />
            <span>Only one Zoom meeting can run at a time, with {gapMinutes} minutes free after each. Invitees can join from 5 minutes before the start,
              signed in with their official RLK Zoom account.</span>
          </p>
        )}
        {err && <p role="alert" className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg p-3" data-testid="meeting-form-error">{err}</p>}
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" onClick={onClose} className="px-4 py-2 border border-border text-sm font-semibold rounded-lg hover:bg-muted cursor-pointer">Cancel</button>
          <button type="button" onClick={submit} disabled={busy} className="px-4 py-2 bg-[#15171C] text-white text-sm font-semibold rounded-lg hover:bg-[#2A2D35] disabled:opacity-50 cursor-pointer">
            {busy ? "Saving…" : submitLabel}
          </button>
        </div>
      </div>
    </Dlg>
  );
}
