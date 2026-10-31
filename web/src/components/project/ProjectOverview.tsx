import { Link } from "react-router-dom";

import { EmptyState } from "../EmptyState";
import { StatusBadge } from "../StatusBadge";
import { Button } from "../ui/button";
import { ProjectFlowPanel } from "./ProjectFlowPanel";
import { useApiQuery } from "../../hooks/useApiQuery";
import { formatDate, formatDateTime } from "../../lib/format";
import { getUsers } from "../../services/users";
import type {
  DftRun,
  DftRunStatus,
  DvRun,
  JobStatus,
  PnrRun,
  Project,
  StaRun,
  SynthesisRun,
  Workspace,
} from "../../types";

interface ProjectOverviewProps {
  project: Project;
  workspaces: Workspace[];
  dvRuns: DvRun[];
  synthesisRuns: SynthesisRun[];
  dftRuns: DftRun[];
  staRuns: StaRun[];
  pnrRuns: PnrRun[];
  moduleCount: number;
  onNewWorkspace: () => void;
}

interface StageRun {
  id: string;
  status: JobStatus | DftRunStatus;
  created_at: string;
}

interface StageRunsProps {
  title: string;
  id: string;
  runs: StageRun[];
  runPathPrefix: string;
  emptyTitle: string;
  emptyDescription: string;
  linkLabel: string;
}

/**
 * One stage's run table, mirroring the DV section's loading-free
 * empty/table behaviour. Runs arrive with the project payload, so there
 * is no per-section loading state.
 */
function StageRuns({
  title,
  id,
  runs,
  runPathPrefix,
  emptyTitle,
  emptyDescription,
  linkLabel,
}: StageRunsProps) {
  return (
    <section aria-labelledby={`${id}-title`}>
      <h2 className="section-title" id={`${id}-title`}>
        {title}
      </h2>
      {runs.length === 0 ? (
        <EmptyState title={emptyTitle} description={emptyDescription} />
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Status</th>
                <th scope="col">Created</th>
                <th scope="col">
                  <span className="visually-hidden">Open</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {runs.map((run) => (
                <tr key={run.id}>
                  <td>
                    <StatusBadge status={run.status} />
                  </td>
                  <td>{formatDateTime(run.created_at)}</td>
                  <td className="table__actions">
                    <Link
                      className="table__link"
                      to={`${runPathPrefix}/${run.id}`}
                      aria-label={linkLabel}
                    >
                      View
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function lastWorkspaceUpdate(workspaces: Workspace[]): string | null {
  if (workspaces.length === 0) {
    return null;
  }

  return workspaces
    .map((workspace) => workspace.updated_at)
    .sort()
    .at(-1) ?? null;
}

/**
 * Project metadata and its HDL workspaces.
 *
 * Only fields the project payload actually carries are shown; there is no
 * project status, stage, or aggregate job count to display.
 */
export function ProjectOverview({
  project,
  workspaces,
  dvRuns,
  synthesisRuns,
  dftRuns,
  staRuns,
  pnrRuns,
  moduleCount,
  onNewWorkspace,
}: ProjectOverviewProps) {
  const ownerQuery = useApiQuery(
    () => getUsers([project.created_by_user_id]),
    [project.created_by_user_id],
  );
  const owner = ownerQuery.data?.[0]?.email ?? project.created_by_user_id;
  const lastUpdate = lastWorkspaceUpdate(workspaces);

  return (
    <>
      <section className="panel" aria-labelledby="project-details-title">
        <h2 className="panel__title" id="project-details-title">
          Details
        </h2>
        <dl className="meta-list">
          <div className="meta-list__item">
            <dt>Owner</dt>
            <dd>{owner}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Created</dt>
            <dd>{formatDate(project.created_at)}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Modules</dt>
            <dd>{moduleCount}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Workspaces</dt>
            <dd>{workspaces.length}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Last workspace update</dt>
            <dd>{lastUpdate ? formatDateTime(lastUpdate) : "—"}</dd>
          </div>
        </dl>
      </section>

      <ProjectFlowPanel projectId={project.id} />

      <section aria-labelledby="project-workspaces-title">
        <h2 className="section-title" id="project-workspaces-title">
          HDL Workspaces
        </h2>
        {workspaces.length === 0 ? (
          <EmptyState
            title="No HDL workspaces yet"
            description="Create a workspace to write HDL sources and run EDA jobs."
            action={
              <Button variant="outline" onClick={onNewWorkspace}>
                New workspace
              </Button>
            }
          />
        ) : (
          <ul className="project-grid">
            {workspaces.map((workspace) => (
              <li key={workspace.id}>
                <Link className="project-card" to={`/workspaces/${workspace.id}`}>
                  <h3 className="project-card__name">{workspace.name}</h3>
                  <p className="project-card__description">
                    {workspace.description ?? "No description"}
                  </p>
                  <p className="project-card__meta">
                    Top module: {workspace.top_module ?? "Not set"}
                  </p>
                  <p className="project-card__meta">
                    Updated {formatDate(workspace.updated_at)}
                  </p>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="project-dv-runs-title">
        <h2 className="section-title" id="project-dv-runs-title">
          Verification runs
        </h2>
        {dvRuns.length === 0 ? (
          <EmptyState
            title="No DV runs yet"
            description="Accept an HDL deliverable handoff to start a verification run."
          />
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Status</th>
                  <th scope="col">Created</th>
                  <th scope="col">
                    <span className="visually-hidden">Open</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {dvRuns.map((run) => (
                  <tr key={run.id}>
                    <td>
                      <StatusBadge status={run.status} />
                    </td>
                    <td>{formatDateTime(run.created_at)}</td>
                    <td className="table__actions">
                      <Link
                        className="table__link"
                        to={`/dv/runs/${run.id}`}
                        aria-label="Open DV run"
                      >
                        View
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <StageRuns
        title="Synthesis runs"
        id="project-synthesis-runs"
        runs={synthesisRuns}
        runPathPrefix="/synthesis/runs"
        emptyTitle="No synthesis runs yet"
        emptyDescription="Accept a verification deliverable handoff to start a synthesis run."
        linkLabel="Open synthesis run"
      />

      <StageRuns
        title="DFT runs"
        id="project-dft-runs"
        runs={dftRuns}
        runPathPrefix="/dft/runs"
        emptyTitle="No DFT runs yet"
        emptyDescription="Accept a synthesis deliverable handoff to start a DFT run."
        linkLabel="Open DFT run"
      />

      <StageRuns
        title="STA runs"
        id="project-sta-runs"
        runs={staRuns}
        runPathPrefix="/sta/runs"
        emptyTitle="No STA runs yet"
        emptyDescription="Accept a DFT deliverable handoff to start a STA run."
        linkLabel="Open STA run"
      />

      <StageRuns
        title="PnR runs"
        id="project-pnr-runs"
        runs={pnrRuns}
        runPathPrefix="/pnr/runs"
        emptyTitle="No PnR runs yet"
        emptyDescription="Accept a STA deliverable handoff to start a PnR run."
        linkLabel="Open PnR run"
      />
    </>
  );
}
