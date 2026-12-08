export type Status = "To Do" | "Review" | "Done" | "Reschedule";
export type Priority = "Low" | "Medium" | "High";
export type ProjectStatus = "Planning" | "Active" | "Pending Approval" | "Done" | "Archived";
export type Page = "login" | "register" | "dashboard" | "tasks" | "taskDetail" | "users" | "roles" | "departments" | "organization" | "projects" | "projectDetail" | "approvals" | "meetings";

export interface Department {
  id: number;
  name: string;
  description: string | null;
  headId: number | null;
  head: { id: number; name: string; email: string } | null;
  color: string;
  isActive: boolean;
  memberCount: number;
  projectCount: number;
  createdAt: string;
  /** stations this department belongs to (many-to-many) */
  stations: OrgRef[];
}

/** Short reference to an area / station / department / division */
export interface OrgRef {
  id: number;
  name: string;
  code?: string | null;
}

export interface Area {
  id: number;
  name: string;
  code: string | null;
  description: string | null;
  isActive: boolean;
  stationCount: number;
  stations: OrgRef[];
}

export interface Station {
  id: number;
  name: string;
  code: string | null;
  description: string | null;
  isActive: boolean;
  area: OrgRef;
  departments: OrgRef[];
}

export interface Division {
  id: number;
  name: string;
  description: string | null;
  isActive: boolean;
}

export interface Category {
  id: number;
  name: string;
  permissions: string[];
}

export interface Role {
  id: number;
  name: string;
  description: string | null;
  color: string;
  isActive: boolean;
  isSystem: boolean;
  createdBy: number | null;
  creator: { id: number; name: string } | null;
  createdAt: string;
  updatedAt: string;
  permissions: string[];
  departmentTag: { id: number; name: string } | null;
  allRoles: boolean;
  assignableRoles: { id: number; name: string }[];
  userCount: number;
}

export interface UserType {
  id: number;
  name: string;
  email: string;
  active: boolean; // maps to backend's `is_active`
  employeeCode: string | null;
  joiningDate: string | null; // YYYY-MM-DD
  /** job title (e.g. "Assistant Manager HR"); separate from the role */
  designation: string | null;
  role: Role | null;
  // Placement: where the person works (one per person)
  area: OrgRef | null;
  station: (OrgRef & { areaId: number }) | null;
  department: Department | null;
  division: OrgRef | null;
  // What the person manages
  manageAllDepartments: boolean;
  managedAreas: OrgRef[];
  managedStations: (OrgRef & { areaId: number })[];
  /** single departments the person manages, each AT a station */
  managedPairs: { station: OrgRef & { areaId: number }; department: OrgRef }[];
  /** everything covered by what the person manages, as "stationId:departmentId" (from the server) */
  scopePairs: string[];
  /** departments appearing in scopePairs */
  scopeDepartmentIds: number[];
  extraAssignableRoles: { id: number; name: string }[];
  createdAt: string;
  manager: { id: number; name: string; email: string } | null;
  hasAvatar: boolean;
  /** changes with every new photo; added to the photo address so browsers show the new one at once */
  avatarVersion?: string | null;
}

export interface Project {
  id: number;
  name: string;
  description: string;
  status: ProjectStatus;
  priority: Priority;
  createdBy: number;
  leadId: number | null;
  lead: { id: number; name: string } | null;
  teamApprovedBy: number | null;
  teamApprovedAt: string | null;
  dueDate: string;
  createdAt: string;
  departmentIds: number[];
  /** department names, sent with the project (people who cannot list departments still see them) */
  departmentNames: string[];
  stationIds: number[];
  stations: (OrgRef & { areaId: number })[];
  divisionIds: number[];
  divisions: OrgRef[];
  teamUserIds: number[];
  teamMembers: { id: number; name: string }[];
  startDate: string | null;
  color: string | null;
  completedAt: string | null;
  closingNotes: string | null;
  reopenedReason: string | null;
  reopenedBy: number | null;
  reopenedAt: string | null;
  taskCount: number;      // number of tasks in this project (sent by the server)
  doneTaskCount: number;  // how many of them are Done
}

export interface Milestone {
  id: number;
  projectId: number;
  title: string;
  description: string | null;
  dueDate: string | null;
  status: "Planned" | "In Progress" | "Completed" | "Delayed";
  createdBy: number;
  createdAt: string;
}

export interface Attachment {
  id: number;
  filename: string;
  contentType: string;
  sizeBytes: number;
  uploadedBy: number;
  uploadedAt: string;
}

export interface Task {
  id: number;
  title: string;
  description: string;
  status: Status;
  priority: Priority;
  dueDate: string;
  createdAt: string;
  creatorId: number;
  assigneeId: number | null;
  projectId: number;
  leadId: number | null;
  teamApprovedBy: number | null;
  teamApprovedAt: string | null;
  teamUserIds: number[];
  subtaskTotal: number;   // number of subtasks under this task
  subtaskDone: number;    // how many of them are Done
}

export interface Subtask {
  id: number;
  taskId: number;
  title: string;
  description: string;
  status: Status;
  priority: Priority;
  dueDate: string;
  createdBy: number;
  createdAt: string;
  assigneeIds: number[];
}

export interface PermDef {
  id: number;
  name: string;
  description: string;
}

export interface PerformanceCategory {
  total: number;
  completed: number;
  onTime: number;
  late: number;
  overdue: number;
  pending: number;
}

export interface UserPerformance {
  projects: PerformanceCategory;
  tasks: PerformanceCategory;
  subtasks: PerformanceCategory;
}

// Meeting types
export interface Meeting {
  id: number;
  projectId: number;
  title: string;
  agenda: string | null;
  scheduledStart: string;
  durationMinutes: number;
  timezone: string;
  status: string;
  recordingEnabled: boolean;
  joinUrl: string | null;
  actualStart: string | null;
  actualEnd: string | null;
  actualDurationMinutes: number | null;
  createdAt: string;
  cancelledAt: string | null;
  inviteeCount: number;
  attendedCount: number;
}

export interface MeetingDetail {
  id: number;
  projectId: number;
  title: string;
  agenda: string | null;
  scheduledStart: string;
  durationMinutes: number;
  timezone: string;
  status: string;
  recordingEnabled: boolean;
  joinUrl: string | null;
  actualStart: string | null;
  actualEnd: string | null;
  actualDurationMinutes: number | null;
  createdAt: string;
  cancelledAt: string | null;
  invitees: InviteeAttendance[];
  participants: Participant[];
  recordings: Recording[];
}

export interface InviteeAttendance {
  userId: number;
  name: string;
  email: string;
  attended: boolean;
  firstJoined: string | null;
  lastLeft: string | null;
  totalDurationSeconds: number;
}

export interface Participant {
  id: number;
  userId: number | null;
  name: string | null;
  email: string | null;
  joinTime: string | null;
  leaveTime: string | null;
  durationSeconds: number | null;
}

export interface Recording {
  id: number;
  zoomFileId: string;
  fileType: string | null;
  recordingType: string | null;
  fileSizeBytes: number | null;
  playUrl: string | null;
  recordingStart: string | null;
  recordingEnd: string | null;
  createdAt: string;
}