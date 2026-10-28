import { ExternalLink, X } from "lucide-react";
import { useEffect } from "react";
import { Link } from "react-router-dom";

import { ErrorState } from "../ErrorState";
import { LoadingState } from "../LoadingState";
import { StatusBadge } from "../StatusBadge";
import { useApiQuery } from "../../hooks/useApiQuery";
import { downloadArtifact, getJob } from "../../services/jobs";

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

  const logArtifacts =
    job?.artifacts.filter((artifact) => artifact.kind === "LOG") ?? [];
  const logIds = logArtifacts.map((artifact) => artifact.id).join(",");

  const logQuery = useApiQuery(
    async () =>
      Promise.all(
        logArtifacts.map(async (artifact) => ({
          artifact,
          content: await (await downloadArtifact(artifact.id)).text(),
        })),
      ),
    [logIds],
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
        {logQuery.loading && <LoadingState label="Loading logs…" />}
        {logQuery.data?.map(({ artifact, content }) => (
          <pre className="console__log" key={artifact.id}>
            {content}
          </pre>
        ))}
        {job && logArtifacts.length === 0 && !active && (
          <p className="console__empty">This job produced no log output.</p>
        )}
      </div>
    </section>
  );
}
