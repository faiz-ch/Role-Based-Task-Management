import React from "react";
import { UserType } from "../../types";
import { MeetingFormDialog } from "../../components/meetings/MeetingFormDialog";

/** Schedule a project meeting. The project team is invited by default; anyone in the PMS can be added. */
export function ScheduleMeetingDialog({ project, teamMembers, onClose, onCreateMeeting }: {
  project: any;
  teamMembers: UserType[];
  currentUser: UserType | null;
  onClose: () => void;
  onCreateMeeting: (data: any) => Promise<void>;
  setError: (error: string | null) => void;
}) {
  const team = teamMembers.map((u) => ({ id: u.id, name: u.name }));
  if (project?.lead && !team.some((t) => t.id === project.lead.id)) team.unshift({ id: project.lead.id, name: project.lead.name });
  return (
    <MeetingFormDialog
      title="Schedule meeting"
      submitLabel="Schedule"
      initial={{ title: "", agenda: "", start: "", durationMinutes: 60, recordingEnabled: true, venue: "", invitees: team }}
      onClose={onClose}
      onSubmit={async (v) => {
        await onCreateMeeting({
          title: v.title.trim(), agenda: v.agenda || null, startTime: new Date(v.start).toISOString(), durationMinutes: v.durationMinutes,
          timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Karachi", recordingEnabled: v.recordingEnabled,
          inviteeIds: v.invitees.map((i) => i.id),
        });
      }}
    />
  );
}
