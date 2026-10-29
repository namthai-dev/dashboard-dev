import { ExternalLink, X } from "lucide-react";
import { useEffect } from "react";
import { Link } from "react-router-dom";

import { ErrorState } from "../ErrorState";
import { JobLogs, JobSchematic, JobWaveforms } from "../JobOutput";
import { LoadingState } from "../LoadingState";
import { StatusBadge } from "../StatusBadge";
import { useApiQuery } from "../../hooks/useApiQuery";
import { getJob } from "../../services/jobs";

const POLL_INTERVAL_MS = 2000;

function isActive(status: string | undefined): boolean {
  return status === "QUEUED" || status === "RUNNING";
}

interface WorkspaceJobPanelProps {
  jobId: string;
  onClose: () => void;
}

/** Bottom console showing one job's command, status, and logs. */
export function WorkspaceJobPanel({ jobId, onClose }: WorkspaceJobPanelProps) {
  const jobQuery = useApiQuery(() => getJob(jobId), [jobId]);
  const job = jobQuery.data;
  const { reload } = jobQuery;

  const active = isActive(job?.status);
  useEffect(() => {
    if (!active) {
      return;
    }

    const timer = window.setInterval(reload, POLL_INTERVAL_MS);

    return () => window.clearInterval(timer);
  }, [active, reload]);

  const hasVcd = job?.artifacts.some((artifact) => artifact.kind === "VCD");
  const hasSchematic = job?.artifacts.some(
    (artifact) => artifact.kind === "SCHEMATIC",
  );

  return (
    <section className="console" aria-label="Job console">
      <div className="console__header">
        <div className="console__meta">
          <span className="console__title">
            {job ? `${job.job_type} · revision #${job.revision_sequence}` : "Job"}
          </span>
          {job && <StatusBadge status={job.status} />}
        </div>
        <div className="console__actions">
          <Link className="console__link" to={`/jobs/${jobId}`}>
            <ExternalLink size={13} aria-hidden="true" />
            Open full page
          </Link>
          <button
            className="console__close"
            type="button"
            aria-label="Close console"
            onClick={onClose}
          >
            <X size={14} />
          </button>
        </div>
      </div>

      <div className="console__body">
        {jobQuery.loading && !job && <LoadingState label="Loading job…" />}
        {jobQuery.error && (
          <ErrorState message={jobQuery.error.message} onRetry={reload} />
        )}
        {job?.command && <pre className="console__command">$ {job.command}</pre>}
        {job && active && (
          <p className="console__empty">Job {job.status.toLowerCase()}…</p>
        )}
        {job && !active && <JobLogs artifacts={job.artifacts} />}
        {job && !active && hasVcd && (
          <section className="console__results">
            <h3 className="console__title">Waveforms</h3>
            <JobWaveforms artifacts={job.artifacts} />
          </section>
        )}
        {job && !active && hasSchematic && (
          <section className="console__results">
            <h3 className="console__title">Schematic</h3>
            <JobSchematic artifacts={job.artifacts} />
          </section>
        )}
      </div>
    </section>
  );
}
