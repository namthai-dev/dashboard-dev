import { Link } from "react-router-dom";

import { EmptyState } from "../EmptyState";
import { StatusBadge } from "../StatusBadge";
import { formatDate } from "../../lib/format";
import type { Job, WorkspaceRevision } from "../../types";

interface RevisionsPanelProps {
  workspaceId: string;
  revisions: WorkspaceRevision[];
  onCreate: () => void;
}

function fileCountLabel(count: number): string {
  return count === 1 ? "1 file" : `${count} files`;
}

function JobList({ jobs }: { jobs: Job[] }) {
  return (
    <ul className="side-list">
      {jobs.map((job) => (
        <li key={job.id}>
          <Link className="side-list__row" to={`/jobs/${job.id}`}>
            <span className="side-list__main">
              <span className="side-list__title">
                {job.job_type} · rev #{job.revision_sequence}
              </span>
              <span className="side-list__meta">{job.tool_name}</span>
            </span>
            <StatusBadge status={job.status} />
          </Link>
        </li>
      ))}
    </ul>
  );
}

export function RevisionsPanel({
  workspaceId,
  revisions,
  onCreate,
}: RevisionsPanelProps) {
  return (
    <div className="side-panel">
      <div className="side-panel__header">
        <h2 className="side-panel__title">Revisions</h2>
        <button className="side-panel__action" type="button" onClick={onCreate}>
          New
        </button>
      </div>
      {revisions.length === 0 ? (
        <EmptyState
          title="No revisions yet"
          description="Snapshot the files to run jobs against them."
        />
      ) : (
        <ul className="side-list">
          {revisions.map((revision) => (
            <li key={revision.id}>
              <Link
                className="side-list__row"
                to={`/workspaces/${workspaceId}/revisions/${revision.id}`}
              >
                <span className="side-list__main">
                  <span className="side-list__title">
                    Revision #{revision.sequence}
                  </span>
                  <span className="side-list__meta">
                    {revision.message ?? "No message"}
                  </span>
                </span>
                <span className="side-list__meta">
                  {fileCountLabel(revision.file_count)} ·{" "}
                  {formatDate(revision.created_at)}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

interface JobsPanelProps {
  jobs: Job[];
  selectedJobId: string | null;
  onOpen: (jobId: string) => void;
}

export function JobsPanel({ jobs, selectedJobId, onOpen }: JobsPanelProps) {
  return (
    <div className="side-panel">
      <div className="side-panel__header">
        <h2 className="side-panel__title">Jobs</h2>
      </div>
      {jobs.length === 0 ? (
        <EmptyState
          title="No jobs yet"
          description="Compile, simulate, or synthesize a revision to see jobs here."
        />
      ) : (
        <ul className="side-list">
          {jobs.map((job) => (
            <li key={job.id}>
              <button
                className={`side-list__row side-list__row--button${
                  job.id === selectedJobId ? " side-list__row--active" : ""
                }`}
                type="button"
                onClick={() => onOpen(job.id)}
              >
                <span className="side-list__main">
                  <span className="side-list__title">
                    {job.job_type} · rev #{job.revision_sequence}
                  </span>
                  <span className="side-list__meta">{job.tool_name}</span>
                </span>
                <StatusBadge status={job.status} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export { JobList };
