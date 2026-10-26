import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ArtifactUpload } from "../components/ArtifactUpload";
import { Banner } from "../components/Banner";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { StatusBadge } from "../components/StatusBadge";
import { useApiQuery } from "../hooks/useApiQuery";
import { formatBytes, formatDate } from "../lib/format";
import { ApiError } from "../services/http";
import { getProject } from "../services/projects";
import {
  downloadArtifact,
  getRevision,
  listArtifacts,
  sealRevision,
} from "../services/rtl";
import { useAuth } from "../stores/auth";
import type { Artifact } from "../types";

function artifactLabel(count: number): string {
  return count === 1 ? "1 artifact" : `${count} artifacts`;
}

export function RevisionDetailPage() {
  const { revisionId = "" } = useParams<{ revisionId: string }>();
  const { user } = useAuth();
  const { data, error, loading, reload, setData } = useApiQuery(
    async () => {
      const revision = await getRevision(revisionId);
      const [project, artifacts] = await Promise.all([
        getProject(revision.project_id),
        listArtifacts(revision.id),
      ]);
      return { revision, project, artifacts };
    },
    [revisionId],
  );

  const [sealOpen, setSealOpen] = useState(false);
  const [sealing, setSealing] = useState(false);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  async function handleSeal() {
    if (!data) {
      return;
    }

    setActionError(null);
    setSuccessMessage(null);
    setSealing(true);

    try {
      const sealed = await sealRevision(data.revision.id);
      setData((current) =>
        current ? { ...current, revision: sealed } : current,
      );
      setSuccessMessage("Revision sealed.");
    } catch (cause) {
      setActionError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    } finally {
      setSealing(false);
      setSealOpen(false);
    }
  }

  async function handleDownload(artifact: Artifact) {
    setActionError(null);
    setDownloadingId(artifact.id);

    try {
      await downloadArtifact(artifact.id, artifact.filename);
    } catch (cause) {
      setActionError(
        cause instanceof Error ? cause.message : "Download failed",
      );
    } finally {
      setDownloadingId(null);
    }
  }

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

  const { revision, project, artifacts } = data;
  const canSeal =
    revision.status === "OPEN" &&
    (user?.id === revision.created_by_user_id ||
      user?.id === revision.module_owner_user_id);

  return (
    <>
      <nav className="page__crumbs" aria-label="Breadcrumb">
        <Link to="/projects">Projects</Link>
        <span aria-hidden="true">/</span>
        <Link to={`/projects/${project.id}`}>{project.name}</Link>
        <span aria-hidden="true">/</span>
        <Link to={`/modules/${revision.module_id}`}>
          {revision.module_name}
        </Link>
        <span aria-hidden="true">/</span>
        <span aria-current="page">{revision.commit_id}</span>
      </nav>

      <PageHeader
        title={revision.commit_id}
        description={`${revision.module_name} · branch ${revision.branch}`}
        actions={
          <>
            <StatusBadge status={revision.status} />
            {canSeal && (
              <button
                className="button button--primary button--small"
                type="button"
                onClick={() => {
                  setActionError(null);
                  setSuccessMessage(null);
                  setSealOpen(true);
                }}
              >
                Seal revision
              </button>
            )}
          </>
        }
      />

      {successMessage && <Banner tone="success">{successMessage}</Banner>}
      {actionError && <Banner tone="error">{actionError}</Banner>}

      <section className="panel" aria-labelledby="revision-details-title">
        <h2 className="panel__title" id="revision-details-title">
          Revision details
        </h2>
        <dl className="meta-list">
          <div className="meta-list__item">
            <dt>Branch</dt>
            <dd>{revision.branch}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Created</dt>
            <dd>{formatDate(revision.created_at)}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Sealed</dt>
            <dd>
              {revision.sealed_at ? formatDate(revision.sealed_at) : "Not sealed"}
            </dd>
          </div>
          <div className="meta-list__item">
            <dt>Artifacts</dt>
            <dd>{artifactLabel(artifacts.length)}</dd>
          </div>
        </dl>

        <h3 className="panel__subtitle">Source files</h3>
        {revision.source_files.length === 0 ? (
          <p className="panel__note">No source files recorded.</p>
        ) : (
          <ul className="file-list">
            {revision.source_files.map((file) => (
              <li key={file}>{file}</li>
            ))}
          </ul>
        )}

        <h3 className="panel__subtitle">Notes</h3>
        <p className="panel__note">{revision.notes ?? "No notes."}</p>
      </section>

      <section aria-labelledby="artifacts-title">
        <h2 className="section-title" id="artifacts-title">
          Artifacts ({artifacts.length})
        </h2>

        {revision.status === "OPEN" && (
          <div className="panel" aria-labelledby="upload-artifact-title">
            <h3 className="panel__title" id="upload-artifact-title">
              Upload artifact
            </h3>
            <ArtifactUpload revisionId={revision.id} onUploaded={reload} />
          </div>
        )}

        {artifacts.length === 0 ? (
          <EmptyState
            title="No artifacts yet"
            description={
              revision.status === "OPEN"
                ? "Upload a deliverable to attach it to this revision."
                : "This revision was sealed without artifacts."
            }
          />
        ) : (
          <ul className="artifact-list">
            {artifacts.map((artifact) => (
              <li className="artifact-row" key={artifact.id}>
                <div className="artifact-row__main">
                  <h3 className="artifact-row__name">{artifact.filename}</h3>
                  <p className="artifact-row__meta">
                    <span>{formatBytes(artifact.size_bytes)}</span>
                    <span>{formatDate(artifact.created_at)}</span>
                  </p>
                  <code className="artifact-row__hash">
                    SHA-256 {artifact.sha256}
                  </code>
                </div>
                <button
                  className="button button--ghost button--small"
                  type="button"
                  onClick={() => handleDownload(artifact)}
                  disabled={downloadingId === artifact.id}
                >
                  {downloadingId === artifact.id ? "Downloading…" : "Download"}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <ConfirmDialog
        open={sealOpen}
        title="Seal this revision?"
        description="Sealing locks the revision: its artifacts can no longer be added to."
        confirmLabel="Seal revision"
        pending={sealing}
        onConfirm={handleSeal}
        onCancel={() => setSealOpen(false)}
      />
    </>
  );
}
