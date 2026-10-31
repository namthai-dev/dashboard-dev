import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { NewModuleDialog } from "../components/create/NewModuleDialog";
import { NewWorkspaceDialog } from "../components/create/NewWorkspaceDialog";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { ModulesSection } from "../components/project/ModulesSection";
import { ProjectOverview } from "../components/project/ProjectOverview";
import { Button } from "../components/ui/button";
import { useApiQuery } from "../hooks/useApiQuery";
import { ApiError } from "../services/http";
import { listDftRuns } from "../services/dft";
import { listDvRuns } from "../services/dv";
import { listPnrRuns } from "../services/pnr";
import { getProject } from "../services/projects";
import { listModules } from "../services/rtl";
import { listStaRuns } from "../services/sta";
import { listSynthesisRuns } from "../services/synthesis";
import { listWorkspaces } from "../services/workspaces";
import { useBreadcrumbs } from "../stores/breadcrumbs";

type ProjectTab = "overview" | "modules";

export function ProjectDetailPage() {
  const { projectId = "" } = useParams<{ projectId: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const tab: ProjectTab =
    searchParams.get("tab") === "modules" ? "modules" : "overview";

  const { data, error, loading, reload } = useApiQuery(
    () =>
      Promise.all([
        getProject(projectId),
        listModules(projectId),
        listWorkspaces(projectId),
        listDvRuns(projectId),
        listSynthesisRuns(projectId),
        listDftRuns(projectId),
        listStaRuns(projectId),
        listPnrRuns(projectId),
      ]),
    [projectId],
  );

  const [creatingModule, setCreatingModule] = useState(false);
  const [creatingWorkspace, setCreatingWorkspace] = useState(false);

  const project = data?.[0];
  useBreadcrumbs([
    { label: "Projects", to: "/projects" },
    { label: project?.name ?? "Project" },
  ]);

  function tabPath(target: ProjectTab): string {
    const params = new URLSearchParams(searchParams);
    if (target === "overview") {
      params.delete("tab");
    } else {
      params.set("tab", target);
    }
    const query = params.toString();

    return `/projects/${projectId}${query ? `?${query}` : ""}`;
  }

  if (loading && !data) {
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

  const [
    projectRecord,
    modules,
    workspaces,
    dvRuns,
    synthesisRuns,
    dftRuns,
    staRuns,
    pnrRuns,
  ] = data;

  return (
    <>
      <PageHeader
        title={projectRecord.name}
        description={projectRecord.description ?? undefined}
        actions={
          <>
            <Link
              className="button button--ghost button--small"
              to={`/projects/${projectId}/signoff`}
            >
              Signoff
            </Link>
            <Button variant="outline" onClick={() => setCreatingModule(true)}>
              New module
            </Button>
            <Button onClick={() => setCreatingWorkspace(true)}>
              New workspace
            </Button>
          </>
        }
      />

      <nav className="tabs" aria-label="Project sections">
        <Link
          className="tabs__link"
          to={tabPath("overview")}
          aria-current={tab === "overview" ? "page" : undefined}
        >
          Overview
        </Link>
        <Link
          className="tabs__link"
          to={tabPath("modules")}
          aria-current={tab === "modules" ? "page" : undefined}
        >
          Modules
        </Link>
      </nav>

      {tab === "overview" ? (
        <ProjectOverview
          project={projectRecord}
          workspaces={workspaces}
          dvRuns={dvRuns}
          synthesisRuns={synthesisRuns}
          dftRuns={dftRuns}
          staRuns={staRuns}
          pnrRuns={pnrRuns}
          moduleCount={modules.length}
          onNewWorkspace={() => setCreatingWorkspace(true)}
        />
      ) : (
        <ModulesSection
          modules={modules}
          onNewModule={() => setCreatingModule(true)}
        />
      )}

      <NewModuleDialog
        projectId={projectId}
        open={creatingModule}
        onOpenChange={setCreatingModule}
        onCreated={reload}
      />
      <NewWorkspaceDialog
        projectId={projectId}
        open={creatingWorkspace}
        onOpenChange={setCreatingWorkspace}
        onCreated={reload}
      />
    </>
  );
}
