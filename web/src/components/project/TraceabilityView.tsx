import { Link } from "react-router-dom";

import { StatusBadge } from "../StatusBadge";
import { formatDate } from "../../lib/format";
import type {
  FlowStageConfig,
  HandoffDetail,
  SignoffChecklist,
} from "../../types";

const RUN_ROUTES: Record<string, (runId: string) => string> = {
  DV_RESULT: (runId) => `/dv/runs/${runId}`,
  SYNTHESIS_RESULT: (runId) => `/synthesis/runs/${runId}`,
  DFT_RESULT: (runId) => `/dft/runs/${runId}`,
  STA_RESULT: (runId) => `/sta/runs/${runId}`,
  PNR_RESULT: (runId) => `/pnr/runs/${runId}`,
};

interface TraceabilityViewProps {
  stages: FlowStageConfig[];
  handoffs: Map<string, HandoffDetail | null>;
  checklist: SignoffChecklist;
}

/** Resolves each flow stage to its handoff, run, and artifacts. */
export function TraceabilityView({
  stages,
  handoffs,
  checklist,
}: TraceabilityViewProps) {
  return (
    <section className="panel" aria-labelledby="traceability-title">
      <h2 className="panel__title" id="traceability-title">
        End-to-end traceability
      </h2>

      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">Stage</th>
              <th scope="col">Deliverable</th>
              <th scope="col">Status</th>
              <th scope="col">Run</th>
              <th scope="col">Artifacts</th>
            </tr>
          </thead>
          <tbody>
            {stages.map((configured) => {
              const handoff = handoffs.get(configured.stage) ?? null;
              const runId = handoff?.deliverable.evidence?.run?.run_id;
              const route = handoff
                ? RUN_ROUTES[handoff.deliverable_kind]
                : undefined;

              return (
                <tr key={configured.stage}>
                  <td>{configured.stage}</td>
                  <td>
                    {handoff ? (
                      <Link
                        className="text-link"
                        to={`/handoffs/${handoff.id}`}
                      >
                        {handoff.deliverable_kind}
                      </Link>
                    ) : (
                      "No handoff"
                    )}
                  </td>
                  <td>
                    {handoff ? (
                      <StatusBadge status={handoff.status} />
                    ) : (
                      "—"
                    )}
                  </td>
                  <td>
                    {handoff && runId && route ? (
                      <Link className="text-link" to={route(runId)}>
                        Open run
                      </Link>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td>
                    {handoff?.deliverable.evidence?.artifacts?.length ?? 0}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <h3 className="panel__subtitle">Tapeout</h3>
      <p className="panel__note">
        Checklist {checklist.status.toLowerCase()} · version{" "}
        {checklist.version}
        {checklist.status === "APPROVED"
          ? ` · approved ${formatDate(checklist.updated_at)}`
          : ""}
      </p>
    </section>
  );
}
