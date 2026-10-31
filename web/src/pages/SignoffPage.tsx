import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { Banner } from "../components/Banner";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { StatusBadge } from "../components/StatusBadge";
import { TraceabilityView } from "../components/project/TraceabilityView";
import { useApiQuery } from "../hooks/useApiQuery";
import {
  getFlow,
  getFlowStatus,
  recordSignoffApproval,
} from "../services/flow";
import { getHandoff } from "../services/handoffs";
import { ApiError } from "../services/http";
import { getProject } from "../services/projects";
import {
  approveTapeout,
  getSignoff,
  updateSignoffItem,
} from "../services/signoff";
import { useAuth } from "../stores/auth";
import { useBreadcrumbs } from "../stores/breadcrumbs";
import type {
  FlowStageConfig,
  HandoffDetail,
  Project,
  SignoffChecklist,
  SignoffItem,
  SignoffItemState,
} from "../types";

async function fetchHandoff(id: string): Promise<HandoffDetail | null> {
  try {
    return await getHandoff(id);
  } catch (cause) {
    if (
      cause instanceof ApiError &&
      (cause.status === 404 || cause.status === 403)
    ) {
      return null;
    }
    throw cause;
  }
}

function ItemRow({
  projectId,
  item,
  disabled,
  onUpdated,
}: {
  projectId: string;
  item: SignoffItem;
  disabled: boolean;
  onUpdated: (checklist: SignoffChecklist) => void;
}) {
  const [state, setState] = useState<SignoffItemState>(item.state);
  const [comment, setComment] = useState(item.comment ?? "");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleUpdate() {
    setError(null);
    setPending(true);
    try {
      const checklist = await updateSignoffItem(projectId, item.id, {
        state,
        comment: comment.trim() || null,
      });
      onUpdated(checklist);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Update failed");
    } finally {
      setPending(false);
    }
  }

  return (
    <tr>
      <td>
        <span className="table__stack">
          <span className="table__title">{item.label}</span>
          <span className="table__meta">{item.key}</span>
        </span>
      </td>
      <td>
        <StatusBadge status={item.state} />
      </td>
      <td>
        {item.comment ??
          (item.evidence ? JSON.stringify(item.evidence) : "—")}
      </td>
      <td className="table__actions">
        {disabled ? (
          "Locked"
        ) : (
          <>
            <select
              aria-label={`State for ${item.label}`}
              value={state}
              onChange={(event) =>
                setState(event.target.value as SignoffItemState)
              }
            >
              <option value="PENDING">Pending</option>
              <option value="PASS">Pass</option>
              <option value="FAIL">Fail</option>
              <option value="WAIVED">Waived</option>
            </select>
            <input
              aria-label={`Comment for ${item.label}`}
              type="text"
              value={comment}
              placeholder={
                state === "WAIVED" ? "Waiver reason (required)" : "Comment"
              }
              maxLength={2000}
              onChange={(event) => setComment(event.target.value)}
            />
            <button
              className="button button--ghost button--small"
              type="button"
              onClick={() => void handleUpdate()}
              disabled={pending}
            >
              {pending ? "Saving…" : "Update"}
            </button>
            {error && <span className="form-error">{error}</span>}
          </>
        )}
      </td>
    </tr>
  );
}

export function SignoffPage() {
  const { projectId = "" } = useParams<{ projectId: string }>();
  const { user } = useAuth();

  const { data, error, loading, reload } = useApiQuery(
    async () => {
      const [project, flow, status, checklist] = await Promise.all([
        getProject(projectId),
        getFlow(projectId),
        getFlowStatus(projectId),
        getSignoff(projectId),
      ]);
      const handoffIds = status.stages
        .map((stage) => stage.handoff_id)
        .filter((id): id is string => id !== null);
      const resolved = await Promise.all(handoffIds.map(fetchHandoff));
      const handoffs = new Map<string, HandoffDetail | null>();
      status.stages.forEach((stage) => {
        if (stage.handoff_id) {
          handoffs.set(
            stage.stage,
            resolved[handoffIds.indexOf(stage.handoff_id)] ?? null,
          );
        }
      });
      return { project, flow, status, checklist, handoffs };
    },
    [projectId],
  );

  const [checklist, setChecklist] = useState<SignoffChecklist | null>(null);
  const [approving, setApproving] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [approved, setApproved] = useState(false);

  useBreadcrumbs([
    { label: "Projects", to: "/projects" },
    ...(data?.project
      ? [{ label: data.project.name, to: `/projects/${data.project.id}` }]
      : []),
    { label: "Signoff" },
  ]);

  if (loading && !data) {
    return <LoadingState label="Loading signoff…" />;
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

  const current = checklist ?? data.checklist;
  const unsettled = current.items.filter(
    (item) =>
      item.state === "PENDING" ||
      item.state === "FAIL" ||
      (item.state === "WAIVED" && !(item.comment ?? "").trim()),
  );
  const acceptedPnr = [...data.handoffs.values()].find(
    (handoff) =>
      handoff?.status === "ACCEPTED" &&
      handoff.deliverable_kind === "PNR_RESULT",
  );

  async function handleApprove() {
    if (!acceptedPnr) {
      setActionError("No accepted PnR deliverable is available.");
      return;
    }
    if (!user) {
      setActionError("You must be signed in to approve tapeout.");
      return;
    }
    setActionError(null);
    setApproving(true);
    try {
      const updated = await approveTapeout(
        projectId,
        acceptedPnr.deliverable,
      );
      setChecklist(updated);
      setApproved(true);
      try {
        await recordSignoffApproval(projectId, {
          project_id: projectId,
          pnr_handoff_id: acceptedPnr.id,
          checklist_id: updated.id,
          approved_by_user_id: user.id,
          approved_at: updated.updated_at,
        });
        reload();
      } catch (cause) {
        setActionError(
          cause instanceof Error ? cause.message : "Flow update failed",
        );
      }
    } catch (cause) {
      setActionError(
        cause instanceof Error ? cause.message : "Approval failed",
      );
    } finally {
      setApproving(false);
    }
  }

  const locked = current.status === "APPROVED";

  return (
    <>
      <PageHeader
        title="Signoff and tapeout"
        description={data.project.name}
        actions={
          <>
            <StatusBadge status={current.status} />
            <button
              className="button button--primary button--small"
              type="button"
              onClick={() => void handleApprove()}
              disabled={
                current.status !== "READY" || approving || !acceptedPnr
              }
            >
              {approving ? "Approving…" : "Approve tapeout"}
            </button>
          </>
        }
      />

      {approved && <Banner tone="success">Tapeout approved.</Banner>}
      {actionError && <Banner tone="error">{actionError}</Banner>}

      <section className="panel" aria-labelledby="gate-title">
        <h2 className="panel__title" id="gate-title">
          Tapeout gate
        </h2>
        {current.status === "APPROVED" ? (
          <p className="panel__note">
            Approved with the recorded PnR evidence snapshot.
          </p>
        ) : unsettled.length > 0 ? (
          <ul className="panel__note">
            {unsettled.map((item) => (
              <li key={item.id}>
                {item.label}:{" "}
                {item.state === "WAIVED"
                  ? "waived without a comment"
                  : item.state.toLowerCase()}
              </li>
            ))}
          </ul>
        ) : !acceptedPnr ? (
          <p className="panel__note">
            No accepted PnR handoff is available to gate tapeout.
          </p>
        ) : (
          <p className="panel__note">
            Every item is settled and the PnR result is accepted. Tapeout can
            be approved.
          </p>
        )}
      </section>

      <section aria-labelledby="checklist-title">
        <h2 className="section-title" id="checklist-title">
          Checklist
        </h2>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Item</th>
                <th scope="col">State</th>
                <th scope="col">Comment / evidence</th>
                <th scope="col">
                  <span className="visually-hidden">Update</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {current.items.map((item) => (
                <ItemRow
                  key={item.id}
                  projectId={projectId}
                  item={item}
                  disabled={locked}
                  onUpdated={(updated) => setChecklist(updated)}
                />
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <TraceabilityView
        stages={data.flow.stages as FlowStageConfig[]}
        handoffs={data.handoffs}
        checklist={current}
      />

      <p className="panel__note">
        <Link className="text-link" to={`/projects/${projectId}`}>
          Back to project
        </Link>
      </p>
    </>
  );
}
