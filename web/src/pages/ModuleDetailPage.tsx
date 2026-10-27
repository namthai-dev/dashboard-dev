import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";

import { Banner } from "../components/Banner";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { StatusBadge } from "../components/StatusBadge";
import { useApiQuery } from "../hooks/useApiQuery";
import { formatDate } from "../lib/format";
import { ApiError } from "../services/http";
import { getProject } from "../services/projects";
import {
  createRevision,
  getModule,
  listRevisions,
  updateModule,
} from "../services/rtl";
import { useAuth } from "../stores/auth";

const COMMIT_ID_MAX_LENGTH = 100;
const BRANCH_MAX_LENGTH = 200;
const NOTES_MAX_LENGTH = 4000;

function revisionLabel(count: number): string {
  return count === 1 ? "1 revision" : `${count} revisions`;
}

function artifactLabel(count: number): string {
  return count === 1 ? "1 artifact" : `${count} artifacts`;
}

export function ModuleDetailPage() {
  const { moduleId = "" } = useParams<{ moduleId: string }>();
  const { user } = useAuth();
  const { data, error, loading, reload, setData } = useApiQuery(
    async () => {
      const module = await getModule(moduleId);
      const [project, revisions] = await Promise.all([
        getProject(module.project_id),
        listRevisions(module.id),
      ]);
      return { module, project, revisions };
    },
    [moduleId],
  );

  const [commitId, setCommitId] = useState("");
  const [branch, setBranch] = useState("");
  const [sourceFiles, setSourceFiles] = useState("");
  const [notes, setNotes] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [statusPending, setStatusPending] = useState(false);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  async function handleCreateRevision(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedCommit = commitId.trim();
    const trimmedBranch = branch.trim();

    if (!trimmedCommit) {
      setFormError("Commit ID is required.");
      return;
    }

    if (!trimmedBranch) {
      setFormError("Branch is required.");
      return;
    }

    setFormError(null);
    setSubmitting(true);

    try {
      await createRevision(moduleId, {
        commit_id: trimmedCommit,
        branch: trimmedBranch,
        source_files: sourceFiles
          .split("\n")
          .map((line) => line.trim())
          .filter((line) => line.length > 0),
        notes: notes.trim() || null,
      });
      setCommitId("");
      setBranch("");
      setSourceFiles("");
      setNotes("");
      reload();
    } catch (cause) {
      setFormError(cause instanceof Error ? cause.message : "Something went wrong");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleToggleStatus() {
    if (!data) {
      return;
    }

    const nextStatus = data.module.status === "ACTIVE" ? "ARCHIVED" : "ACTIVE";
    setStatusError(null);
    setStatusMessage(null);
    setStatusPending(true);

    try {
      const updated = await updateModule(data.module.id, { status: nextStatus });
      setData((current) =>
        current ? { ...current, module: updated } : current,
      );
      setStatusMessage(
        nextStatus === "ARCHIVED" ? "Module archived." : "Module restored.",
      );
    } catch (cause) {
      setStatusError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    } finally {
      setStatusPending(false);
    }
  }

  if (loading && !data) {
    return <LoadingState label="Loading module…" />;
  }

  if (error instanceof ApiError && error.status === 404) {
    return (
      <EmptyState
        title="Module not found"
        description="This module may have been removed, or the link is incorrect."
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

  const { module, project, revisions } = data;
  const isOwner = user?.id === module.owner_user_id;

  return (
    <>
      <nav className="page__crumbs" aria-label="Breadcrumb">
        <Link to="/projects">Projects</Link>
        <span aria-hidden="true">/</span>
        <Link to={`/projects/${project.id}`}>{project.name}</Link>
        <span aria-hidden="true">/</span>
        <span aria-current="page">{module.name}</span>
      </nav>

      <PageHeader
        title={module.name}
        description={module.description ?? undefined}
        actions={
          isOwner ? (
            <button
              className="button button--ghost button--small"
              type="button"
              onClick={handleToggleStatus}
              disabled={statusPending}
            >
              {statusPending
                ? "Saving…"
                : module.status === "ACTIVE"
                  ? "Archive module"
                  : "Restore module"}
            </button>
          ) : undefined
        }
      />

      {statusMessage && <Banner tone="success">{statusMessage}</Banner>}
      {statusError && <Banner tone="error">{statusError}</Banner>}

      <section className="panel" aria-label="Module details">
        <dl className="meta-list">
          <div className="meta-list__item">
            <dt>Status</dt>
            <dd>
              <StatusBadge status={module.status} />
            </dd>
          </div>
          <div className="meta-list__item">
            <dt>Owner</dt>
            <dd className="meta-list__mono">
              {module.owner_user_id}
              {isOwner && " (you)"}
            </dd>
          </div>
          <div className="meta-list__item">
            <dt>Revisions</dt>
            <dd>{revisionLabel(module.revision_count)}</dd>
          </div>
        </dl>
      </section>

      <section className="panel" aria-labelledby="new-revision-title">
        <h2 className="panel__title" id="new-revision-title">
          New revision
        </h2>
        <form className="revision-form" onSubmit={handleCreateRevision}>
          <label className="field">
            <span>Commit ID</span>
            <input
              value={commitId}
              onChange={(event) => setCommitId(event.target.value)}
              placeholder="e.g. 4f2a9c1"
              maxLength={COMMIT_ID_MAX_LENGTH}
              required
            />
          </label>
          <label className="field">
            <span>Branch</span>
            <input
              value={branch}
              onChange={(event) => setBranch(event.target.value)}
              placeholder="e.g. main"
              maxLength={BRANCH_MAX_LENGTH}
              required
            />
          </label>
          <label className="field revision-form__wide">
            <span>Source files (one per line)</span>
            <textarea
              value={sourceFiles}
              onChange={(event) => setSourceFiles(event.target.value)}
              placeholder={"rtl/uart_core.sv\nrtl/uart_baud.sv"}
              rows={4}
            />
          </label>
          <label className="field revision-form__wide">
            <span>Notes</span>
            <textarea
              value={notes}
              onChange={(event) => setNotes(event.target.value)}
              placeholder="Optional"
              maxLength={NOTES_MAX_LENGTH}
              rows={3}
            />
          </label>
          <div className="revision-form__wide">
            <button
              className="button button--primary"
              type="submit"
              disabled={submitting}
            >
              {submitting ? "Creating…" : "Create revision"}
            </button>
          </div>
        </form>
        {formError && <Banner tone="error">{formError}</Banner>}
      </section>

      <section aria-labelledby="revisions-title">
        <h2 className="section-title" id="revisions-title">
          Revisions
        </h2>
        {revisions.length === 0 ? (
          <EmptyState
            title="No revisions yet"
            description="Record a revision to start attaching artifacts."
          />
        ) : (
          <ul className="revision-list">
            {revisions.map((revision) => (
              <li key={revision.id}>
                <Link
                  className="revision-card"
                  to={`/revisions/${revision.id}`}
                >
                  <div className="revision-card__main">
                    <span className="revision-card__commit">
                      {revision.commit_id}
                    </span>
                    <span className="revision-card__branch">
                      {revision.branch}
                    </span>
                  </div>
                  <div className="revision-card__meta">
                    <StatusBadge status={revision.status} />
                    <span>{artifactLabel(revision.artifact_count)}</span>
                    <span>{formatDate(revision.created_at)}</span>
                  </div>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
