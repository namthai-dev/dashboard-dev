import { useState } from "react";
import { Link } from "react-router-dom";

import { NewProjectDialog } from "../components/create/NewProjectDialog";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { Button } from "../components/ui/button";
import { useApiQuery } from "../hooks/useApiQuery";
import { formatDate } from "../lib/format";
import { listProjects } from "../services/projects";
import { useBreadcrumbs } from "../stores/breadcrumbs";

export function ProjectsPage() {
  const { data, error, loading, reload } = useApiQuery(listProjects, []);
  const [creating, setCreating] = useState(false);

  useBreadcrumbs([{ label: "Projects" }]);

  return (
    <>
      <PageHeader
        title="Projects"
        description="Follow every design flow from RTL to tapeout."
        actions={
          <Button onClick={() => setCreating(true)}>New project</Button>
        }
      />

      {loading && <LoadingState label="Loading projects…" />}
      {!loading && error && (
        <ErrorState message={error.message} onRetry={reload} />
      )}
      {!loading && !error && data?.length === 0 && (
        <EmptyState
          title="No projects yet"
          description="Create your first project to start tracking a design flow."
          action={
            <Button variant="outline" onClick={() => setCreating(true)}>
              New project
            </Button>
          }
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

      <NewProjectDialog
        open={creating}
        onOpenChange={setCreating}
        onCreated={reload}
      />
    </>
  );
}
