import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { EditFlowDialog } from "../create/EditFlowDialog";
import { EmptyState } from "../EmptyState";
import { ErrorState } from "../ErrorState";
import { LoadingState } from "../LoadingState";
import { StatusBadge } from "../StatusBadge";
import { useApiQuery } from "../../hooks/useApiQuery";
import { getFlow, getFlowStatus } from "../../services/flow";
import type { FlowStageName, FlowStageState } from "../../types";

const POLL_INTERVAL_MS = 3000;

function blockerStage(blocker: string): string {
  return blocker.split(" ")[0];
}

interface ProjectFlowPanelProps {
  projectId: string;
}

/** Shows the project's configured flow, per-stage status, and blockers. */
export function ProjectFlowPanel({ projectId }: ProjectFlowPanelProps) {
  const { data, error, loading, reload } = useApiQuery(
    async () => {
      const [flow, status] = await Promise.all([
        getFlow(projectId),
        getFlowStatus(projectId),
      ]);
      return { flow, status };
    },
    [projectId],
  );

  const active = (data?.status.stages ?? []).some(
    (stage) => stage.status === "IN_PROGRESS",
  );
  useEffect(() => {
    if (!active) {
      return;
    }
    const timer = window.setInterval(reload, POLL_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [active, reload]);

  const [editing, setEditing] = useState(false);

  if (loading && !data) {
    return <LoadingState label="Loading flow…" />;
  }

  if (error) {
    return <ErrorState message={error.message} onRetry={reload} />;
  }

  if (!data) {
    return null;
  }

  const { flow, status } = data;
  const states = new Map<FlowStageName, FlowStageState>(
    status.stages.map((stage) => [stage.stage, stage]),
  );

  return (
    <section aria-labelledby="project-flow-title">
      <div className="side-panel__header">
        <h2 className="section-title" id="project-flow-title">
          Flow
        </h2>
        <button
          className="button button--ghost button--small"
          type="button"
          onClick={() => setEditing(true)}
        >
          Edit flow
        </button>
      </div>

      {flow.stages.length === 0 ? (
        <EmptyState
          title="No stages configured"
          description="Edit the flow to choose the stages this project runs."
        />
      ) : (
        <ul className="project-grid">
          {flow.stages.map((configured) => {
            const state = states.get(configured.stage);
            if (!state) {
              return null;
            }

            return (
              <li key={configured.stage}>
                <article className="project-card">
                  <h3 className="project-card__name">{configured.stage}</h3>
                  <StatusBadge status={state.status} />
                  <p className="project-card__meta">
                    Requires:{" "}
                    {configured.requires.length > 0
                      ? configured.requires.join(", ")
                      : "none"}
                  </p>
                  {state.blockers.map((blocker) => {
                    const blockerState = states.get(
                      blockerStage(blocker) as FlowStageName,
                    );
                    return (
                      <p className="project-card__meta" key={blocker}>
                        {blocker}
                        {blockerState?.handoff_id && (
                          <>
                            {" "}
                            <Link
                              className="text-link"
                              to={`/handoffs/${blockerState.handoff_id}`}
                            >
                              View handoff
                            </Link>
                          </>
                        )}
                      </p>
                    );
                  })}
                  {state.handoff_id && (
                    <p className="project-card__meta">
                      <Link
                        className="text-link"
                        to={`/handoffs/${state.handoff_id}`}
                      >
                        Open handoff
                      </Link>
                    </p>
                  )}
                </article>
              </li>
            );
          })}
        </ul>
      )}

      <EditFlowDialog
        projectId={projectId}
        flow={flow}
        open={editing}
        onOpenChange={setEditing}
        onSaved={() => reload()}
      />
    </section>
  );
}
