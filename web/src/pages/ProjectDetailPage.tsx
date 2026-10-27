import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";

import { Banner } from "../components/Banner";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { StatusBadge } from "../components/StatusBadge";
import { useApiQuery } from "../hooks/useApiQuery";
import { ApiError } from "../services/http";
import { getProject } from "../services/projects";
import { createModule, listModules } from "../services/rtl";

const NAME_MAX_LENGTH = 200;
const DESCRIPTION_MAX_LENGTH = 2000;

function revisionLabel(count: number): string {
  return count === 1 ? "1 revision" : `${count} revisions`;
}

export function ProjectDetailPage() {
  const { projectId = "" } = useParams<{ projectId: string }>();
  const { data, error, loading, reload } = useApiQuery(
    () => Promise.all([getProject(projectId), listModules(projectId)]),
    [projectId],
  );
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedName = name.trim();

    if (!trimmedName) {
      setFormError("Module name is required.");
      return;
    }

    setFormError(null);
    setSubmitting(true);

    try {
      await createModule(projectId, {
        name: trimmedName,
        description: description.trim() || null,
      });
      setName("");
      setDescription("");
      reload();
    } catch (cause) {
      setFormError(cause instanceof Error ? cause.message : "Something went wrong");
    } finally {
      setSubmitting(false);
    }
  }

  if (loading) {
    return <LoadingState label="Loading project…" />;
  }

  if (error instanceof ApiError && error.status === 404) {
    return (
      <EmptyState
        title="Project not found"
        description="This project may have been removed, or the link is incorrect."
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

  const [project, modules] = data;

  return (
    <>
      <nav className="page__crumbs" aria-label="Breadcrumb">
        <Link to="/projects">Projects</Link>
        <span aria-hidden="true">/</span>
        <span aria-current="page">{project.name}</span>
      </nav>

      <PageHeader
        title={project.name}
        description={project.description ?? undefined}
      />

      <section className="panel" aria-labelledby="new-module-title">
        <h2 className="panel__title" id="new-module-title">
          New module
        </h2>
        <form className="inline-form" onSubmit={handleSubmit}>
          <label className="field">
            <span>Name</span>
            <input
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="e.g. uart_core"
              maxLength={NAME_MAX_LENGTH}
              required
            />
          </label>
          <label className="field">
            <span>Description</span>
            <input
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="Optional"
              maxLength={DESCRIPTION_MAX_LENGTH}
            />
          </label>
          <button
            className="button button--primary"
            type="submit"
            disabled={submitting}
          >
            {submitting ? "Creating…" : "Create module"}
          </button>
        </form>
        {formError && <Banner tone="error">{formError}</Banner>}
      </section>

      <section aria-labelledby="modules-title">
        <h2 className="section-title" id="modules-title">
          Modules
        </h2>
        {modules.length === 0 ? (
          <EmptyState
            title="No modules yet"
            description="Register a module to start tracking its revisions."
          />
        ) : (
          <ul className="module-list">
            {modules.map((module) => (
              <li className="module-card" key={module.id}>
                <div className="module-card__main">
                  <h3 className="module-card__name">
                    <Link to={`/modules/${module.id}`}>{module.name}</Link>
                  </h3>
                  <p className="module-card__description">
                    {module.description ?? "No description"}
                  </p>
                </div>
                <div className="module-card__meta">
                  <StatusBadge status={module.status} />
                  <span className="module-card__revisions">
                    {revisionLabel(module.revision_count)}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
