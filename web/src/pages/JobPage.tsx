import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ArtifactTable } from "../components/ArtifactTable";
import { Banner } from "../components/Banner";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { JobLogs, JobSchematic, JobWaveforms } from "../components/JobOutput";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { StatusBadge } from "../components/StatusBadge";
import { useApiQuery } from "../hooks/useApiQuery";
import { useBreadcrumbs } from "../stores/breadcrumbs";
import { formatDateTime } from "../lib/format";
import { ApiError } from "../services/http";
import { cancelJob, getJob } from "../services/jobs";
import { getWorkspace } from "../services/workspaces";
import type { JobType } from "../types";

const JOB_TYPE_LABELS: Record<JobType, string> = {
  COMPILE: "Compile",
  SIMULATE: "Simulate",
  SYNTHESIZE: "Synthesize",
};

const POLL_INTERVAL_MS = 2000;

function isActive(status: string | undefined): boolean {
  return status === "QUEUED" || status === "RUNNING";
}

export function JobPage() {
  const { jobId = "" } = useParams<{ jobId: string }>();

  const jobQuery = useApiQuery(() => getJob(jobId), [jobId]);
  const job = jobQuery.data;
  const { reload } = jobQuery;

  const workspaceQuery = useApiQuery(
    () => (job ? getWorkspace(job.workspace_id) : Promise.resolve(null)),
    [job?.workspace_id],
  );

  const [cancelling, setCancelling] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [cancelConflict, setCancelConflict] = useState(false);

  const jobStatus = job?.status;

  useEffect(() => {
    if (!isActive(jobStatus)) {
      return;
    }

    const interval = window.setInterval(reload, POLL_INTERVAL_MS);

    return () => window.clearInterval(interval);
  }, [jobStatus, reload]);

  useBreadcrumbs([
    { label: "Projects", to: "/projects" },
    ...(job
      ? [
          {
            label: workspaceQuery.data?.name ?? "Workspace",
            to: `/workspaces/${job.workspace_id}`,
          },
          {
            label: `Revision #${job.revision_sequence}`,
            to: `/workspaces/${job.workspace_id}/revisions/${job.revision_id}`,
          },
        ]
      : []),
    { label: job ? `${JOB_TYPE_LABELS[job.job_type]} job` : "Job" },
  ]);

  if (jobQuery.loading && !job) {
    return <LoadingState label="Loading job…" />;
  }

  if (jobQuery.error instanceof ApiError && jobQuery.error.status === 404) {
    return (
      <EmptyState
        title="Job not found"
        description="This job may have been removed, or the link is incorrect."
        action={
          <Link className="button button--ghost button--small" to="/projects">
            Back to projects
          </Link>
        }
      />
    );
  }

  if (jobQuery.error) {
    return <ErrorState message={jobQuery.error.message} onRetry={reload} />;
  }

  if (!job) {
    return null;
  }

  const active = isActive(job.status);
  const hasSchematic = job.artifacts.some(
    (artifact) => artifact.kind === "SCHEMATIC",
  );

  async function handleCancel() {
    if (!job) {
      return;
    }

    setActionError(null);
    setCancelConflict(false);
    setCancelling(true);

    try {
      const updated = await cancelJob(job.id);
      jobQuery.setData((current) =>
        current ? { ...current, ...updated } : current,
      );
      // Also refetch so a poll response in flight cannot restore a stale status.
      reload();
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 409) {
        setCancelConflict(true);
        reload();
      } else {
        setActionError(
          cause instanceof Error ? cause.message : "Something went wrong",
        );
      }
    } finally {
      setCancelling(false);
    }
  }

  return (
    <>
      <PageHeader
        title={`${JOB_TYPE_LABELS[job.job_type]} job`}
        actions={
          active ? (
            <button
              className="button button--ghost button--small"
              type="button"
              onClick={handleCancel}
              disabled={cancelling}
            >
              {cancelling ? "Cancelling…" : "Cancel job"}
            </button>
          ) : undefined
        }
      />

      {cancelConflict && (
        <Banner tone="warning">
          This job can no longer be cancelled. Its latest status has been
          reloaded.
        </Banner>
      )}
      {actionError && <Banner tone="error">{actionError}</Banner>}
      {job.error_message && <Banner tone="error">{job.error_message}</Banner>}

      <section className="panel" aria-labelledby="job-details-title">
        <h2 className="panel__title" id="job-details-title">
          Details
        </h2>
        <dl className="meta-list">
          <div className="meta-list__item">
            <dt>Status</dt>
            <dd>
              <StatusBadge status={job.status} />
            </dd>
          </div>
          <div className="meta-list__item">
            <dt>Type</dt>
            <dd>{JOB_TYPE_LABELS[job.job_type]}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Tool</dt>
            <dd>
              {job.tool_name}
              {job.tool_version ? ` ${job.tool_version}` : ""}
            </dd>
          </div>
          <div className="meta-list__item">
            <dt>Top module</dt>
            <dd className="meta-list__mono">{job.top_module ?? "—"}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Exit code</dt>
            <dd>{job.exit_code ?? "—"}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Created</dt>
            <dd>{formatDateTime(job.created_at)}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Started</dt>
            <dd>{job.started_at ? formatDateTime(job.started_at) : "—"}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Finished</dt>
            <dd>{job.finished_at ? formatDateTime(job.finished_at) : "—"}</dd>
          </div>
        </dl>
      </section>

      <section className="panel" aria-labelledby="job-command-title">
        <h2 className="panel__title" id="job-command-title">
          Command
        </h2>
        <pre className="job-command">{job.command ?? "—"}</pre>
      </section>

      <section className="job-section" aria-labelledby="job-logs-title">
        <h2 className="section-title" id="job-logs-title">
          Logs
        </h2>
        <JobLogs artifacts={job.artifacts} />
      </section>

      <section className="job-section" aria-labelledby="job-artifacts-title">
        <h2 className="section-title" id="job-artifacts-title">
          Artifacts ({job.artifacts.length})
        </h2>
        {job.artifacts.length === 0 ? (
          <EmptyState
            title="No artifacts"
            description="This job has not produced any artifacts yet."
          />
        ) : (
          <ArtifactTable artifacts={job.artifacts} />
        )}
      </section>

      <section className="job-section" aria-labelledby="job-waveforms-title">
        <h2 className="section-title" id="job-waveforms-title">
          Waveforms
        </h2>
        <JobWaveforms artifacts={job.artifacts} />
      </section>

      {hasSchematic && (
        <section aria-labelledby="job-schematic-title">
          <h2 className="section-title" id="job-schematic-title">
            Schematic
          </h2>
          <JobSchematic artifacts={job.artifacts} />
        </section>
      )}
    </>
  );
}
