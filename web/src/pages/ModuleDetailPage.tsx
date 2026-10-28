import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { Banner } from "../components/Banner";
import { NewModuleRevisionDialog } from "../components/create/NewModuleRevisionDialog";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { StatusBadge } from "../components/StatusBadge";
import { Button } from "../components/ui/button";
import { useApiQuery } from "../hooks/useApiQuery";
import { formatDate } from "../lib/format";
import { ApiError } from "../services/http";
import { getProject } from "../services/projects";
import { getModule, listRevisions, updateModule } from "../services/rtl";
import { useAuth } from "../stores/auth";
import { useBreadcrumbs } from "../stores/breadcrumbs";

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

  const [creatingRevision, setCreatingRevision] = useState(false);
  const [statusPending, setStatusPending] = useState(false);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  useBreadcrumbs([
    { label: "Projects", to: "/projects" },
    { label: data?.project.name ?? "Project", to: data ? `/projects/${data.project.id}` : undefined },
    { label: data?.module.name ?? "Module" },
  ]);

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
      setData((current) => (current ? { ...current, module: updated } : current));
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

  const { module, revisions } = data;
  const isOwner = user?.id === module.owner_user_id;

  return (
    <>
      <PageHeader
        title={module.name}
        description={module.description ?? undefined}
        actions={
          <>
            {isOwner && (
              <Button
                variant="outline"
                onClick={handleToggleStatus}
                disabled={statusPending}
              >
                {statusPending
                  ? "Saving…"
                  : module.status === "ACTIVE"
                    ? "Archive module"
                    : "Restore module"}
              </Button>
            )}
            <Button onClick={() => setCreatingRevision(true)}>
              New revision
            </Button>
          </>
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

      <section aria-labelledby="revisions-title">
        <h2 className="section-title" id="revisions-title">
          Revisions
        </h2>
        {revisions.length === 0 ? (
          <EmptyState
            title="No revisions yet"
            description="Record a revision to associate source with artifacts."
            action={
              <Button variant="outline" onClick={() => setCreatingRevision(true)}>
                New revision
              </Button>
            }
          />
        ) : (
          <ul className="revision-list">
            {revisions.map((revision) => (
              <li className="revision-card" key={revision.id}>
                <div className="revision-card__main">
                  <h3 className="revision-card__title">
                    <Link to={`/revisions/${revision.id}`}>
                      {revision.commit_id}
                    </Link>
                  </h3>
                  <p className="revision-card__branch">
                    {revision.branch} · {artifactLabel(revision.artifact_count)}
                  </p>
                </div>
                <div className="revision-card__meta">
                  <StatusBadge status={revision.status} />
                  <span>{formatDate(revision.created_at)}</span>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <NewModuleRevisionDialog
        moduleId={moduleId}
        open={creatingRevision}
        onOpenChange={setCreatingRevision}
        onCreated={reload}
      />
    </>
  );
}
