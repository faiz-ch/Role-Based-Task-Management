import React from "react";
import { useCachedQuery, FRESH } from "../../api/queries";
import { getProjectMeetings, MeetingSummary } from "../../api/meetings";
import { MeetingRows } from "../../components/meetings/MeetingRows";

const EMPTY: MeetingSummary[] = [];

/** A project's meetings: Upcoming (soonest first), then Past (latest first). Opening one goes to its meeting page. */
export function MeetingsTab({ projectId }: { projectId: number; canScheduleMeeting: boolean }) {
  const q = useCachedQuery<MeetingSummary[]>(["meetings", "project", projectId], () => getProjectMeetings(projectId), EMPTY, { staleTime: FRESH.LIVE });
  const now = Date.now();
  const isUpcoming = (m: MeetingSummary) =>
    ["Scheduled", "Started"].includes(m.status) && new Date(m.scheduledStart).getTime() + m.durationMinutes * 60_000 >= now;
  const upcoming = q.data.filter(isUpcoming).sort((a, b) => a.scheduledStart.localeCompare(b.scheduledStart));
  const past = q.data.filter((m) => !isUpcoming(m)).sort((a, b) => b.scheduledStart.localeCompare(a.scheduledStart));

  if (q.isLoading) {
    return <div className="flex items-center justify-center h-40"><div className="animate-spin rounded-full h-7 w-7 border-b-2 border-blue-500" /></div>;
  }
  return (
    <div className="space-y-5" data-testid="project-meetings">
      <section className="bg-white rounded-xl border border-border">
        <h3 className="px-4 pt-4 pb-2 text-sm font-semibold text-foreground">Upcoming <span className="text-muted-foreground font-normal">({upcoming.length})</span></h3>
        <MeetingRows rows={upcoming} empty="No upcoming meetings." showProject={false} testId="project-upcoming" />
      </section>
      <section className="bg-white rounded-xl border border-border">
        <h3 className="px-4 pt-4 pb-2 text-sm font-semibold text-foreground">Past <span className="text-muted-foreground font-normal">({past.length})</span></h3>
        <MeetingRows rows={past} empty="No past meetings yet." showProject={false} testId="project-past" />
      </section>
      <p className="text-xs text-muted-foreground">You see the meetings you were invited to or organise. All your meetings across projects are on the Meetings page.</p>
    </div>
  );
}
