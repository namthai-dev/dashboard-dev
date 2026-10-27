import type {
  HandoffStatus,
  JobStatus,
  ModuleStatus,
  RevisionStatus,
} from "../types";

type Status = ModuleStatus | RevisionStatus | HandoffStatus | JobStatus;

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
};

export function StatusBadge({ status }: { status: Status }) {
  return (
    <span className={`status-badge status-badge--${status.toLowerCase()}`}>
      <span className="status-badge__dot" aria-hidden="true" />
      {LABELS[status]}
    </span>
  );
}
