import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ArtifactTable } from "../components/ArtifactTable";
import { Banner } from "../components/Banner";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { SchematicView } from "../components/SchematicView";
import { StatusBadge } from "../components/StatusBadge";
import { WaveformViewer } from "../components/WaveformViewer";
import { useApiQuery } from "../hooks/useApiQuery";
import { formatDateTime } from "../lib/format";
import { ApiError } from "../services/http";
import {
  cancelJob,
  downloadArtifact,
  getJob,
  getWaveform,
} from "../services/jobs";
import { getWorkspace } from "../services/workspaces";
import type { JobArtifact, JobType, Waveform } from "../types";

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

  const logArtifacts =
    job?.artifacts.filter((artifact) => artifact.kind === "LOG") ?? [];
  const logIds = logArtifacts.map((artifact) => artifact.id).join(",");

  const logQuery = useApiQuery(
    async () =>
      Promise.all(
        logArtifacts.map(async (artifact) => {
          const blob = await downloadArtifact(artifact.id);
          return { artifact, content: await blob.text() };
        }),
      ),
    [logIds],
  );

  const [cancelling, setCancelling] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [cancelConflict, setCancelConflict] = useState(false);

  const [selectedWaveformId, setSelectedWaveformId] = useState<string | null>(
    null,
  );
  const [waveform, setWaveform] = useState<Waveform | null>(null);
  const [waveformLoading, setWaveformLoading] = useState(false);
  const [waveformError, setWaveformError] = useState<string | null>(null);
  const [downloadingWaveformId, setDownloadingWaveformId] = useState<
    string | null
  >(null);
  const waveformRequestRef = useRef(0);

  const jobStatus = job?.status;

  useEffect(() => {
    if (!isActive(jobStatus)) {
      return;
    }

    const interval = window.setInterval(reload, POLL_INTERVAL_MS);

    return () => window.clearInterval(interval);
  }, [jobStatus, reload]);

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
  const schematic = job.artifacts.find(
    (artifact) => artifact.kind === "SCHEMATIC",
  );
  const vcdArtifacts = job.artifacts.filter(
    (artifact) => artifact.kind === "VCD",
  );
  const selectedWaveformArtifact =
    vcdArtifacts.find((artifact) => artifact.id === selectedWaveformId) ?? null;

  async function handleViewWaveform(artifact: JobArtifact) {
    const requestId = waveformRequestRef.current + 1;
    waveformRequestRef.current = requestId;

    setSelectedWaveformId(artifact.id);
    setWaveform(null);
    setWaveformError(null);
    setWaveformLoading(true);

    try {
      const result = await getWaveform(artifact.id);
      if (requestId !== waveformRequestRef.current) {
        return;
      }
      setWaveform(result);
    } catch (cause) {
      if (requestId !== waveformRequestRef.current) {
        return;
      }
      setWaveformError(
        cause instanceof Error ? cause.message : "Failed to load waveform",
      );
    } finally {
      if (requestId === waveformRequestRef.current) {
        setWaveformLoading(false);
      }
    }
  }

  async function handleWaveformDownload(artifact: JobArtifact) {
    setWaveformError(null);
    setDownloadingWaveformId(artifact.id);

    try {
      const blob = await downloadArtifact(artifact.id);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = artifact.filename;
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (cause) {
      setWaveformError(
        cause instanceof Error ? cause.message : "Download failed",
      );
    } finally {
      setDownloadingWaveformId(null);
    }
  }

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

  const logs = logQuery.data ?? [];

  return (
    <>
      <nav className="page__crumbs" aria-label="Breadcrumb">
        <Link to="/projects">Projects</Link>
        <span aria-hidden="true">/</span>
        <Link to={`/workspaces/${job.workspace_id}`}>
          {workspaceQuery.data?.name ?? "Workspace"}
        </Link>
        <span aria-hidden="true">/</span>
        <Link
          to={`/workspaces/${job.workspace_id}/revisions/${job.revision_id}`}
        >
          Revision #{job.revision_sequence}
        </Link>
        <span aria-hidden="true">/</span>
        <span aria-current="page">{JOB_TYPE_LABELS[job.job_type]} job</span>
      </nav>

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
        {logArtifacts.length === 0 ? (
          <EmptyState
            title="No logs"
            description="This job has not produced any log output yet."
          />
        ) : logQuery.loading && logs.length === 0 ? (
          <LoadingState label="Loading logs…" />
        ) : logQuery.error ? (
          <ErrorState
            message={logQuery.error.message}
            onRetry={logQuery.reload}
          />
        ) : (
          logs.map(({ artifact, content }) => (
            <div className="job-log" key={artifact.id}>
              <h3 className="job-log__title">{artifact.filename}</h3>
              <pre className="job-log__content">{content}</pre>
            </div>
          ))
        )}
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
        {vcdArtifacts.length === 0 ? (
          <EmptyState
            title="No waveforms"
            description="This job has not produced any VCD files."
          />
        ) : (
          <ul className="waveform-list">
            {vcdArtifacts.map((artifact) => {
              const loadingThis =
                waveformLoading && selectedWaveformId === artifact.id;

              return (
                <li className="waveform-list__item" key={artifact.id}>
                  <span className="waveform-list__name">
                    {artifact.filename}
                  </span>
                  <div className="waveform-list__actions">
                    <button
                      className="button button--ghost button--small"
                      type="button"
                      onClick={() => handleViewWaveform(artifact)}
                      aria-pressed={selectedWaveformId === artifact.id}
                      aria-label={`View waveform ${artifact.filename}`}
                      disabled={loadingThis}
                    >
                      {loadingThis ? "Loading…" : "View waveform"}
                    </button>
                    <button
                      className="button button--ghost button--small"
                      type="button"
                      onClick={() => handleWaveformDownload(artifact)}
                      aria-label={`Download waveform ${artifact.filename}`}
                      disabled={downloadingWaveformId === artifact.id}
                    >
                      {downloadingWaveformId === artifact.id
                        ? "Downloading…"
                        : "Download VCD"}
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
        {waveformError && <Banner tone="error">{waveformError}</Banner>}
        {waveformLoading && <LoadingState label="Loading waveform…" />}
        {waveform && selectedWaveformArtifact && (
          <WaveformViewer
            key={selectedWaveformArtifact.id}
            waveform={waveform}
            onDownloadVcd={() =>
              handleWaveformDownload(selectedWaveformArtifact)
            }
          />
        )}
      </section>

      {schematic && (
        <section aria-labelledby="job-schematic-title">
          <h2 className="section-title" id="job-schematic-title">
            Schematic
          </h2>
          <SchematicView artifact={schematic} />
        </section>
      )}
    </>
  );
}
