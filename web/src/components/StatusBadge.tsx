import type {
  ChecklistStatus,
  DvTestStatus,
  FlowStageStatus,
  HandoffStatus,
  JobStatus,
  ModuleStatus,
  RevisionStatus,
} from "../types";

type Status =
  | ModuleStatus
  | RevisionStatus
  | HandoffStatus
  | JobStatus
  | DvTestStatus
  | FlowStageStatus
  | ChecklistStatus
  | "WAIVED";

const LABELS: Record<Status, string> = {
  ACTIVE: "Active",
  ARCHIVED: "Archived",
  OPEN: "Open",
  SEALED: "Sealed",
  DRAFT: "Draft",
  SUBMITTED: "Submitted",
  ACCEPTED: "Accepted",
  REJECTED: "Rejected",
  CANCELLED: "Cancelled",
  QUEUED: "Queued",
  RUNNING: "Running",
  SUCCEEDED: "Succeeded",
  FAILED: "Failed",
  PENDING: "Pending",
  PASS: "Pass",
  FAIL: "Fail",
  NOT_STARTED: "Not started",
  IN_PROGRESS: "In progress",
  BLOCKED: "Blocked",
  READY: "Ready",
  APPROVED: "Approved",
  WAIVED: "Waived",
};

export function StatusBadge({ status }: { status: Status }) {
  return (
    <span className={`status-badge status-badge--${status.toLowerCase()}`}>
      <span className="status-badge__dot" aria-hidden="true" />
      {LABELS[status]}
    </span>
  );
}
