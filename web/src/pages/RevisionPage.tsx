import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { Banner } from "../components/Banner";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { useApiQuery } from "../hooks/useApiQuery";
import { formatBytes, formatDateTime } from "../lib/format";
import { ApiError } from "../services/http";
import { createJob, listJobs } from "../services/jobs";
import { getProject } from "../services/projects";
import {
  downloadRevisionZip,
  getRevision,
  getWorkspace,
} from "../services/workspaces";
import { useAuth } from "../stores/auth";
import type { JobStatus, JobType } from "../types";

const JOB_TYPE_LABELS: Record<JobType, string> = {
  COMPILE: "Compile",
  SIMULATE: "Simulate",
  SYNTHESIZE: "Synthesize",
};

const JOB_STATUS_LABELS: Record<JobStatus, string> = {
  QUEUED: "Queued",
  RUNNING: "Running",
  SUCCEEDED: "Succeeded",
  FAILED: "Failed",
  CANCELLED: "Cancelled",
};

function fileCountLabel(count: number): string {
  return count === 1 ? "1 file" : `${count} files`;
}

export function RevisionPage() {
  const { workspaceId = "", revisionId = "" } = useParams<{
    workspaceId: string;
    revisionId: string;
  }>();
  const { user } = useAuth();
  const navigate = useNavigate();

  const { data, error, loading, reload } = useApiQuery(
    async () => {
      const [revision, jobs, workspace] = await Promise.all([
        getRevision(workspaceId, revisionId),
        listJobs(workspaceId, { revision_id: revisionId }),
        getWorkspace(workspaceId),
      ]);
      const project = await getProject(workspace.project_id);

      return { revision, jobs, workspace, project };
    },
    [workspaceId, revisionId],
  );

  const [downloading, setDownloading] = useState(false);
  const [creatingJob, setCreatingJob] = useState<JobType | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  if (loading && !data) {
    return <LoadingState label="Loading revision…" />;
  }

  if (error instanceof ApiError && error.status === 404) {
    return (
      <EmptyState
        title="Revision not found"
        description="This revision may have been removed, or the link is incorrect."
        action={
          <Link className="button button--ghost button--small" to="/projects">
            Back to projects
          </Link>
        }
      />
    );
  }

  if (error) {
    return <ErrorState message={error.message} onRetry={reload} />;
  }

  if (!data) {
    return null;
  }

  const { revision, jobs, workspace, project } = data;
  const creating = creatingJob !== null;
  const synthDisabled = revision.top_module === null;

  async function handleDownloadZip() {
    setActionError(null);
    setDownloading(true);

    try {
      const blob = await downloadRevisionZip(workspace.id, revision.id);
      const filename =
        workspace.name.replace(/[^a-z0-9._-]+/gi, "-").toLowerCase() ||
        "workspace";
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `${filename}-revision-${revision.sequence}.zip`;
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (cause) {
      setActionError(
        cause instanceof Error ? cause.message : "Download failed",
      );
    } finally {
      setDownloading(false);
    }
  }

  async function handleCreateJob(jobType: JobType) {
    setActionError(null);
    setCreatingJob(jobType);

    try {
      const job = await createJob(workspace.id, {
        job_type: jobType,
        revision_id: revision.id,
      });
      navigate(`/jobs/${job.id}`);
    } catch (cause) {
      setActionError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    } finally {
      setCreatingJob(null);
    }
  }

  return (
    <>
      <nav className="page__crumbs" aria-label="Breadcrumb">
        <Link to="/projects">Projects</Link>
        <span aria-hidden="true">/</span>
        <Link to={`/projects/${project.id}`}>{project.name}</Link>
        <span aria-hidden="true">/</span>
        <Link to={`/workspaces/${workspace.id}`}>{workspace.name}</Link>
        <span aria-hidden="true">/</span>
        <span aria-current="page">Revision #{revision.sequence}</span>
      </nav>

      <PageHeader
        title={`Revision #${revision.sequence}`}
        description={revision.message ?? "No message"}
        actions={
          <>
            <button
              className="button button--ghost button--small"
              type="button"
              onClick={handleDownloadZip}
              disabled={downloading}
            >
              {downloading ? "Preparing ZIP…" : "Download ZIP"}
            </button>
            <button
              className="button button--primary button--small"
              type="button"
              onClick={() => handleCreateJob("COMPILE")}
              disabled={creating}
            >
              {creatingJob === "COMPILE" ? "Starting…" : "Compile"}
            </button>
            <button
              className="button button--primary button--small"
              type="button"
              onClick={() => handleCreateJob("SIMULATE")}
              disabled={creating}
            >
              {creatingJob === "SIMULATE" ? "Starting…" : "Simulate"}
            </button>
            <button
              className="button button--primary button--small"
              type="button"
              onClick={() => handleCreateJob("SYNTHESIZE")}
              disabled={creating || synthDisabled}
            >
              {creatingJob === "SYNTHESIZE" ? "Starting…" : "Synthesize"}
            </button>
          </>
        }
      />

      {synthDisabled && (
        <p className="panel__note revision-actions__note">
          Synthesis needs a top module. Set one in the{" "}
          <Link className="table__link" to={`/workspaces/${workspace.id}`}>
            workspace settings
          </Link>
          .
        </p>
      )}

      {actionError && <Banner tone="error">{actionError}</Banner>}

      <section
        className="panel revision-summary"
        aria-labelledby="revision-summary-title"
      >
        <h2 className="panel__title" id="revision-summary-title">
          Revision details
        </h2>
        <dl className="meta-list">
          <div className="meta-list__item">
            <dt>Top module</dt>
            <dd className="revision-summary__mono">
              {revision.top_module ?? "—"}
            </dd>
          </div>
          <div className="meta-list__item">
            <dt>Simulation top module</dt>
            <dd className="revision-summary__mono">
              {revision.simulation_top_module ?? "—"}
            </dd>
          </div>
          <div className="meta-list__item">
            <dt>Files</dt>
            <dd>{fileCountLabel(revision.file_count)}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Created</dt>
            <dd>{formatDateTime(revision.created_at)}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Created by</dt>
            <dd className="meta-list__mono">
              {revision.created_by_user_id}
              {user?.id === revision.created_by_user_id && " (you)"}
            </dd>
          </div>
        </dl>
      </section>

      <section
        className="revision-manifest"
        aria-labelledby="revision-manifest-title"
      >
        <h2 className="section-title" id="revision-manifest-title">
          Manifest
        </h2>
        {revision.files.length === 0 ? (
          <p className="panel__note">This revision has no files.</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table manifest-table">
              <thead>
                <tr>
                  <th scope="col">Path</th>
                  <th scope="col">Kind</th>
                  <th scope="col">Language</th>
                  <th scope="col">Size</th>
                  <th scope="col">SHA-256</th>
                </tr>
              </thead>
              <tbody>
                {revision.files.map((file) => (
                  <tr key={file.path}>
                    <td>
                      <span className="manifest-table__path">{file.path}</span>
                    </td>
                    <td>{file.kind === "DIR" ? "Folder" : "File"}</td>
                    <td>
                      {file.kind === "DIR" ? "—" : file.language ?? "—"}
                    </td>
                    <td>
                      {file.kind === "DIR"
                        ? "—"
                        : formatBytes(file.size_bytes)}
                    </td>
                    <td>
                      <code className="manifest-table__hash">
                        {file.kind === "DIR" ? "—" : file.sha256 ?? "—"}
                      </code>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section aria-labelledby="revision-jobs-title">
        <h2 className="section-title" id="revision-jobs-title">
          Jobs ({jobs.length})
        </h2>
        {jobs.length === 0 ? (
          <EmptyState
            title="No jobs yet"
            description="Start a compile, simulation, or synthesis run for this revision."
          />
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Type</th>
                  <th scope="col">Status</th>
                  <th scope="col">Created</th>
                  <th scope="col">
                    <span className="visually-hidden">Open</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {jobs.map((job) => (
                  <tr key={job.id}>
                    <td>{JOB_TYPE_LABELS[job.job_type]}</td>
                    <td>
                      <span
                        className={`workspace-row__status workspace-row__status--${job.status.toLowerCase()}`}
                      >
                        {JOB_STATUS_LABELS[job.status]}
                      </span>
                    </td>
                    <td>{formatDateTime(job.created_at)}</td>
                    <td className="table__actions">
                      <Link
                        className="table__link"
                        to={`/jobs/${job.id}`}
                        aria-label={`Open ${JOB_TYPE_LABELS[job.job_type]} job for revision #${job.revision_sequence}`}
                      >
                        Open
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
