import React from "react";
import { Link } from "react-router";
import { Video, MapPin, FileText, ScrollText, Repeat, AlertTriangle } from "lucide-react";
import { MeetingSummary, statusLabel, fmtWhen } from "../../api/meetings";

const pill: Record<string, string> = {
  Scheduled: "bg-amber-50 text-amber-800 border-amber-200",
  Started: "bg-blue-50 text-blue-800 border-blue-200",
  Ended: "bg-emerald-50 text-emerald-800 border-emerald-200",
  "Not held": "bg-red-50 text-red-700 border-red-200",
  Cancelled: "bg-muted text-muted-foreground border-border",
};

export function StatusPill({ status }: { status: string }) {
  return <span className={`text-xs font-semibold px-2 py-0.5 rounded-full border whitespace-nowrap ${pill[status] || pill.Cancelled}`}>{statusLabel(status)}</span>;
}

/** Join opens 5 minutes before the start and stays open until the planned end (+30 min for overruns). */
export function joinState(m: Pick<MeetingSummary, "scheduledStart" | "durationMinutes" | "status" | "joinUrl" | "meetingType">, minutesBefore = 5) {
  if (m.meetingType !== "zoom" || !m.joinUrl || !["Scheduled", "Started"].includes(m.status)) return "none" as const;
  const now = Date.now(), start = new Date(m.scheduledStart).getTime();
  if (now < start - minutesBefore * 60_000) return "early" as const;
  if (now > start + (m.durationMinutes + 30) * 60_000) return "none" as const;
  return "open" as const;
}

export function MeetingRows({ rows, empty, showProject = true, testId = "meeting-rows" }: {
  rows: MeetingSummary[];
  empty: string;
  showProject?: boolean;
  testId?: string;
}) {
  if (rows.length === 0) return <p className="text-sm text-muted-foreground px-4 py-8 text-center" data-testid={`${testId}-empty`}>{empty}</p>;
  return (
    <ul className="divide-y divide-border" data-testid={testId}>
      {rows.map((m) => {
        const js = joinState(m);
        const where = m.project ? m.project.name : m.series ? m.series.title === m.title ? "Department meeting" : m.series.title : "";
        return (
          <li key={m.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3 hover:bg-muted/20" data-testid="meeting-row">
            <div className="flex-1 min-w-[14rem]">
              <Link to={`/meetings/${m.id}`} className="font-medium text-foreground hover:text-blue-600 hover:underline">{m.title}</Link>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-muted-foreground mt-0.5">
                <span className="inline-flex items-center gap-1">{m.meetingType === "physical" ? <MapPin size={12} /> : <Video size={12} />}{m.meetingType === "physical" ? (m.venue || "Physical") : "Zoom"}</span>
                {showProject && where && <span>{where}</span>}
                {m.series && m.series.repeat !== "none" && <span className="inline-flex items-center gap-1"><Repeat size={12} />Repeating</span>}
                {m.hasTranscript && <span className="inline-flex items-center gap-1" title="Transcript"><ScrollText size={12} />Transcript</span>}
                {m.hasMinutes && <span className="inline-flex items-center gap-1" title="Minutes"><FileText size={12} />Minutes</span>}
                {m.clashNote && <span className="inline-flex items-center gap-1 text-amber-700"><AlertTriangle size={12} />Needs a new time</span>}
              </div>
            </div>
            <div className="text-sm text-foreground whitespace-nowrap">{fmtWhen(m.scheduledStart, m.timezone)}</div>
            <div className="text-xs text-muted-foreground whitespace-nowrap w-24">
              {m.status === "Ended" ? `${m.attendedCount} of ${m.inviteeCount} attended` : `${m.inviteeCount} invited`}
            </div>
            <div className="flex items-center gap-2">
              {js === "open" && <a href={m.joinUrl!} target="_blank" rel="noreferrer" className="text-xs font-bold bg-[#C9A24B] text-[#15171C] px-3 py-1.5 rounded-lg">Join</a>}
              <StatusPill status={m.status} />
            </div>
          </li>
        );
      })}
    </ul>
  );
}
