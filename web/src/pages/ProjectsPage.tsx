import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { Banner } from "../components/Banner";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { useApiQuery } from "../hooks/useApiQuery";
import { createProject, listProjects } from "../services/projects";

const NAME_MAX_LENGTH = 200;
const DESCRIPTION_MAX_LENGTH = 2000;

function formatDate(value: string): string {
  return new Date(value).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function ProjectsPage() {
  const { data, error, loading, reload } = useApiQuery(listProjects, []);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedName = name.trim();

    if (!trimmedName) {
      setFormError("Project name is required.");
      return;
    }

    setFormError(null);
    setSubmitting(true);

    try {
      await createProject({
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

  return (
    <>
      <PageHeader
        title="Projects"
        description="Follow every design flow from RTL to tapeout."
      />

      <section className="panel" aria-labelledby="new-project-title">
        <h2 className="panel__title" id="new-project-title">
          New project
        </h2>
        <form className="inline-form" onSubmit={handleSubmit}>
          <label className="field">
            <span>Name</span>
            <input
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="e.g. Nova SoC"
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
            {submitting ? "Creating…" : "Create project"}
          </button>
        </form>
        {formError && <Banner tone="error">{formError}</Banner>}
      </section>

      <section aria-labelledby="projects-title">
        <h2 className="section-title" id="projects-title">
          All projects
        </h2>
        {loading && <LoadingState label="Loading projects…" />}
        {!loading && error && (
          <ErrorState message={error.message} onRetry={reload} />
        )}
        {!loading && !error && data?.length === 0 && (
          <EmptyState
            title="No projects yet"
            description="Create your first project to start tracking a design flow."
          />
        )}
        {!loading && !error && data && data.length > 0 && (
          <ul className="project-grid">
            {data.map((project) => (
              <li key={project.id}>
                <Link className="project-card" to={`/projects/${project.id}`}>
                  <h3 className="project-card__name">{project.name}</h3>
                  <p className="project-card__description">
                    {project.description ?? "No description"}
                  </p>
                  <p className="project-card__meta">
                    Created {formatDate(project.created_at)}
                  </p>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
