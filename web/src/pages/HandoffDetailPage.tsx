import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { Banner } from "../components/Banner";
import { NewHandoffDialog } from "../components/create/NewHandoffDialog";
import { StartStaDialog } from "../components/create/StartStaDialog";
import { StartSynthesisDialog } from "../components/create/StartSynthesisDialog";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { DftResultEvidence } from "../components/DftResultEvidence";
import { DvResultEvidence } from "../components/DvResultEvidence";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { HandoffTimeline } from "../components/HandoffTimeline";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { ReleaseEvidence } from "../components/ReleaseEvidence";
import { StaResultEvidence } from "../components/StaResultEvidence";
import { PnrResultEvidence } from "../components/PnrResultEvidence";
import { StatusBadge } from "../components/StatusBadge";
import { SynthesisResultEvidence } from "../components/SynthesisResultEvidence";
import { useApiQuery } from "../hooks/useApiQuery";
import { formatDate } from "../lib/format";
import { nextStage } from "../lib/deliverableStages";
import { createDvRun, prepareDvRun } from "../services/dv";
import { createDftRun, prepareDftRun } from "../services/dft";
import { createPnrRun, preparePnrRun } from "../services/pnr";
import {
  acceptHandoff,
  cancelHandoff,
  createHandoff,
  getHandoff,
  rejectHandoff,
  submitHandoff,
} from "../services/handoffs";
import { ApiError } from "../services/http";
import { getProject } from "../services/projects";
import { getRevision } from "../services/rtl";
import { getUsers } from "../services/users";
import { useAuth } from "../stores/auth";
import { useBreadcrumbs } from "../stores/breadcrumbs";
import type { HandoffDetail, User } from "../types";

const CONFLICT_MESSAGE =
  "This handoff changed. Review the latest state before acting.";
const FORBIDDEN_MESSAGE =
  "You do not have permission to act on this handoff.";

type ActionResult = "ok" | "conflict" | "error";

async function fetchOptional<T>(
  fetchOne: (id: string) => Promise<T>,
  id: string,
): Promise<T | null> {
  try {
    return await fetchOne(id);
  } catch (cause) {
    if (cause instanceof ApiError && cause.status === 404) {
      return null;
    }

    throw cause;
  }
}

export function HandoffDetailPage() {
  const { handoffId = "" } = useParams<{ handoffId: string }>();
  const { user } = useAuth();
  const navigate = useNavigate();

  const { data, error, loading, reload, setData } = useApiQuery(
    async () => {
      const handoff = await getHandoff(handoffId);
      const userIds = [
        handoff.submitter_user_id,
        handoff.receiver_user_id,
        ...handoff.events.map((event) => event.actor_user_id),
      ];
      const [users, revision] = await Promise.all([
        getUsers([...new Set(userIds)]),
        handoff.revision_id
          ? fetchOptional(getRevision, handoff.revision_id)
          : Promise.resolve(null),
      ]);
      const projectId = revision?.project_id ?? handoff.project_id;
      const project = projectId
        ? await fetchOptional(getProject, projectId)
        : null;

      return {
        handoff,
        users: new Map<string, User>(
          users.map((resolved) => [resolved.id, resolved]),
        ),
        revision,
        project,
      };
    },
    [handoffId],
  );

  const [pending, setPending] = useState(false);
  const [startingRun, setStartingRun] = useState(false);
  const [startingSynthesis, setStartingSynthesis] = useState(false);
  const [startingDft, setStartingDft] = useState(false);
  const [startingSta, setStartingSta] = useState(false);
  const [startingPnr, setStartingPnr] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [conflict, setConflict] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const [acceptOpen, setAcceptOpen] = useState(false);
  const [rejectOpen, setRejectOpen] = useState(false);
  const [cancelOpen, setCancelOpen] = useState(false);
  const [rejectReason, setRejectReason] = useState("");

  async function perform(
    action: () => Promise<HandoffDetail>,
    message: string,
  ): Promise<ActionResult> {
    setActionError(null);
    setConflict(null);
    setSuccessMessage(null);
    setPending(true);

    try {
      const updated = await action();
      setData((current) =>
        current ? { ...current, handoff: updated } : current,
      );
      setSuccessMessage(message);

      return "ok";
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 409) {
        setConflict(CONFLICT_MESSAGE);
        reload();

        return "conflict";
      }

      if (cause instanceof ApiError && cause.status === 403) {
        setActionError(FORBIDDEN_MESSAGE);
      } else {
        setActionError(
          cause instanceof Error ? cause.message : "Something went wrong",
        );
      }

      return "error";
    } finally {
      setPending(false);
    }
  }

  async function handleSubmit() {
    if (!data) {
      return;
    }

    await perform(() => submitHandoff(data.handoff.id), "Handoff submitted.");
  }

  async function handleAccept() {
    if (!data) {
      return;
    }

    const result = await perform(
      () => acceptHandoff(data.handoff.id),
      "Handoff accepted.",
    );
    if (result !== "error") {
      setAcceptOpen(false);
    }
  }

  async function handleReject() {
    if (!data || !rejectReason.trim()) {
      return;
    }

    const result = await perform(
      () => rejectHandoff(data.handoff.id, rejectReason.trim()),
      "Handoff rejected.",
    );
    if (result !== "error") {
      setRejectOpen(false);
      setRejectReason("");
    }
  }

  async function handleCancel() {
    if (!data) {
      return;
    }

    const result = await perform(
      () => cancelHandoff(data.handoff.id),
      "Handoff cancelled.",
    );
    if (result !== "error") {
      setCancelOpen(false);
    }
  }

  async function handleResubmit() {
    if (!data) {
      return;
    }

    setActionError(null);
    setConflict(null);
    setSuccessMessage(null);
    setPending(true);

    try {
      const projectId =
        data.handoff.project_id ?? data.revision?.project_id ?? null;
      if (!projectId) {
        setActionError("This handoff has no project to resubmit.");
        return;
      }
      const created = await createHandoff({
        deliverable_kind: data.handoff.deliverable_kind,
        deliverable_id: data.handoff.deliverable_id,
        project_id: projectId,
        stage: data.handoff.stage ?? nextStage(data.handoff.deliverable_kind),
        deliverable: data.handoff.deliverable,
        receiver_user_id: data.handoff.receiver_user_id,
      });
      navigate(`/handoffs/${created.id}`);
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 403) {
        setActionError(FORBIDDEN_MESSAGE);
      } else {
        setActionError(
          cause instanceof Error ? cause.message : "Something went wrong",
        );
      }
    } finally {
      setPending(false);
    }
  }

  async function handleStartDvRun() {
    if (!data) {
      return;
    }

    setActionError(null);
    setStartingRun(true);
    try {
      const projectId =
        data.handoff.project_id ?? data.revision?.project_id ?? null;
      if (!projectId) {
        setActionError("This handoff has no project to verify.");
        return;
      }
      const run = await createDvRun({
        project_id: projectId,
        handoff_id: data.handoff.id,
        deliverable_id: data.handoff.deliverable_id,
      });
      try {
        await prepareDvRun(run.id, data.handoff.deliverable);
      } catch {
        // The run page shows the failure and its message.
      }
      navigate(`/dv/runs/${run.id}`);
    } catch (cause) {
      setActionError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    } finally {
      setStartingRun(false);
    }
  }

  async function handleStartPnrRun() {
    if (!data) {
      return;
    }

    setActionError(null);
    setStartingPnr(true);
    try {
      const projectId =
        data.handoff.project_id ?? data.revision?.project_id ?? null;
      if (!projectId) {
        setActionError("This handoff has no project to place and route.");
        return;
      }
      const run = await createPnrRun({
        project_id: projectId,
        handoff_id: data.handoff.id,
        deliverable_id: data.handoff.deliverable_id,
      });
      try {
        await preparePnrRun(run.id, data.handoff.deliverable);
      } catch {
        // The run page shows the failure and its message.
      }
      navigate(`/pnr/runs/${run.id}`);
    } catch (cause) {
      setActionError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    } finally {
      setStartingPnr(false);
    }
  }

  async function handleStartDftRun() {
    if (!data) {
      return;
    }

    setActionError(null);
    setStartingDft(true);
    try {
      const projectId =
        data.handoff.project_id ?? data.revision?.project_id ?? null;
      if (!projectId) {
        setActionError("This handoff has no project to record evidence for.");
        return;
      }
      const run = await createDftRun({
        project_id: projectId,
        handoff_id: data.handoff.id,
        deliverable_id: data.handoff.deliverable_id,
      });
      try {
        await prepareDftRun(run.id, data.handoff.deliverable);
      } catch {
        // The run page shows the failure and its message.
      }
      navigate(`/dft/runs/${run.id}`);
    } catch (cause) {
      setActionError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    } finally {
      setStartingDft(false);
    }
  }

  useBreadcrumbs([
    { label: "Handoffs", to: "/handoffs" },
    ...(data?.project
      ? [{ label: data.project.name, to: `/projects/${data.project.id}` }]
      : []),
    ...(data?.revision
      ? [
          {
            label: data.revision.module_name,
            to: `/modules/${data.revision.module_id}`,
          },
          { label: data.revision.commit_id, to: `/revisions/${data.revision.id}` },
        ]
      : []),
    { label: "Handoff" },
  ]);

  if (loading && !data) {
    return <LoadingState label="Loading handoff…" />;
  }

  if (error instanceof ApiError && error.status === 404) {
    return (
      <EmptyState
        title="Handoff not found"
        description="This handoff may have been removed, or you may not be a party to it."
        action={
          <Link className="button button--ghost button--small" to="/handoffs">
            Back to handoffs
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

  const { handoff, users, revision, project } = data;
  const isSubmitter = user?.id === handoff.submitter_user_id;
  const isReceiver = user?.id === handoff.receiver_user_id;
  const canSubmit = handoff.status === "DRAFT" && isSubmitter;
  const canCancel =
    (handoff.status === "DRAFT" || handoff.status === "SUBMITTED") &&
    isSubmitter;
  const canDecide = handoff.status === "SUBMITTED" && isReceiver;
  const releaseRevision = handoff.deliverable.evidence?.revision;
  const canResubmit =
    handoff.status === "REJECTED" &&
    isSubmitter &&
    (handoff.project_id !== null || revision !== null);
  const hasActions = canSubmit || canCancel || canDecide || canResubmit;
  const canStartDvRun =
    handoff.status === "ACCEPTED" &&
    handoff.deliverable_kind === "HDL_REVISION" &&
    (handoff.project_id !== null || revision !== null);
  const canStartSynthesis =
    handoff.status === "ACCEPTED" &&
    handoff.deliverable_kind === "DV_RESULT" &&
    handoff.project_id !== null;
  const canStartDft =
    handoff.status === "ACCEPTED" &&
    handoff.deliverable_kind === "SYNTHESIS_RESULT" &&
    handoff.project_id !== null;
  const canStartSta =
    handoff.status === "ACCEPTED" &&
    handoff.deliverable_kind === "DFT_RESULT" &&
    handoff.project_id !== null;
  const canStartPnr =
    handoff.status === "ACCEPTED" &&
    handoff.deliverable_kind === "STA_RESULT" &&
    handoff.project_id !== null;

  const submitterEmail =
    users.get(handoff.submitter_user_id)?.email ?? "Unknown user";
  const receiverEmail =
    users.get(handoff.receiver_user_id)?.email ?? "Unknown user";
  const rejection = [...handoff.events]
    .sort((left, right) => right.sequence - left.sequence)
    .find((event) => event.event_type === "REJECTED");

  return (
    <>
      <PageHeader
        title="Handoff"
        description={`${submitterEmail} → ${receiverEmail}`}
        actions={
          <>
            <StatusBadge status={handoff.status} />
            {canStartDvRun && (
              <button
                className="button button--primary button--small"
                type="button"
                onClick={handleStartDvRun}
                disabled={startingRun}
              >
                {startingRun ? "Starting…" : "Start DV run"}
              </button>
            )}
            {canStartSynthesis && (
              <button
                className="button button--primary button--small"
                type="button"
                onClick={() => setStartingSynthesis(true)}
              >
                Start synthesis
              </button>
            )}
            {canStartDft && (
              <button
                className="button button--primary button--small"
                type="button"
                onClick={handleStartDftRun}
                disabled={startingDft}
              >
                {startingDft ? "Starting…" : "Start DFT run"}
              </button>
            )}
            {canStartSta && (
              <button
                className="button button--primary button--small"
                type="button"
                onClick={() => setStartingSta(true)}
              >
                Start STA
              </button>
            )}
            {canStartPnr && (
              <button
                className="button button--primary button--small"
                type="button"
                onClick={handleStartPnrRun}
                disabled={startingPnr}
              >
                {startingPnr ? "Starting…" : "Start PnR"}
              </button>
            )}
            {hasActions && (
              <div className="handoff-actions">
                {canSubmit && (
                  <button
                    className="button button--primary button--small"
                    type="button"
                    onClick={handleSubmit}
                    disabled={pending}
                  >
                    {pending ? "Submitting…" : "Submit"}
                  </button>
                )}
                {canDecide && (
                  <>
                    <button
                      className="button button--primary button--small"
                      type="button"
                      onClick={() => {
                        setActionError(null);
                        setAcceptOpen(true);
                      }}
                      disabled={pending}
                    >
                      Accept
                    </button>
                    <button
                      className="button button--ghost button--small"
                      type="button"
                      onClick={() => {
                        setActionError(null);
                        setRejectReason("");
                        setRejectOpen(true);
                      }}
                      disabled={pending}
                    >
                      Reject
                    </button>
                  </>
                )}
                {canResubmit && (
                  <button
                    className="button button--primary button--small"
                    type="button"
                    onClick={handleResubmit}
                    disabled={pending}
                  >
                    Resubmit
                  </button>
                )}
                {canCancel && (
                  <button
                    className="button button--ghost button--small"
                    type="button"
                    onClick={() => {
                      setActionError(null);
                      setCancelOpen(true);
                    }}
                    disabled={pending}
                  >
                    Cancel
                  </button>
                )}
              </div>
            )}
          </>
        }
      />

      {successMessage && <Banner tone="success">{successMessage}</Banner>}
      {conflict && <Banner tone="warning">{conflict}</Banner>}
      {actionError && <Banner tone="error">{actionError}</Banner>}

      {rejection && (
        <section className="panel" aria-labelledby="rejection-title">
          <h2 className="panel__title" id="rejection-title">
            Rejection reason
          </h2>
          <p className="panel__note">
            {rejection.comment ?? "No reason recorded."}
          </p>
        </section>
      )}

      <section className="panel" aria-labelledby="handoff-summary-title">
        <h2 className="panel__title" id="handoff-summary-title">
          Handoff summary
        </h2>
        <dl className="meta-list">
          <div className="meta-list__item">
            <dt>Deliverable</dt>
            <dd>
              {handoff.deliverable_kind === "SYNTHESIS_RESULT" ? (
                <>
                  <span className="meta-list__mono">Synthesis results</span>{" "}
                  <span>
                    {handoff.deliverable.evidence?.metrics &&
                    "cells" in handoff.deliverable.evidence.metrics
                      ? `${handoff.deliverable.evidence.metrics.cells ?? "?"} cells`
                      : ""}
                  </span>
                </>
              ) : handoff.deliverable_kind === "DFT_RESULT" ? (
                <>
                  <span className="meta-list__mono">DFT results</span>{" "}
                  <span>
                    {handoff.deliverable.evidence?.summary?.coverage != null
                      ? `${Math.round(
                          Number(handoff.deliverable.evidence.summary.coverage) *
                            100,
                        )}% coverage`
                      : ""}
                  </span>
                </>
              ) : handoff.deliverable_kind === "DV_RESULT" ? (
                <>
                  <span className="meta-list__mono">DV results</span>{" "}
                  <span>
                    {handoff.deliverable.evidence?.counts
                      ? `${handoff.deliverable.evidence.counts.passed}/${handoff.deliverable.evidence.counts.total} passed`
                      : ""}
                  </span>
                </>
              ) : handoff.deliverable_kind === "HDL_REVISION" ? (
                releaseRevision ? (
                  <>
                    <Link
                      className="text-link"
                      to={`/workspaces/${releaseRevision.workspace_id}/revisions/${releaseRevision.revision_id}`}
                    >
                      Workspace revision #{releaseRevision.sequence}
                    </Link>{" "}
                    <span className="meta-list__mono">HDL release</span>
                  </>
                ) : (
                  "HDL release"
                )
              ) : revision ? (
                <>
                  <Link className="text-link" to={`/revisions/${revision.id}`}>
                    {revision.commit_id}
                  </Link>{" "}
                  <span className="meta-list__mono">
                    {revision.module_name}
                  </span>
                </>
              ) : (
                "Revision unavailable"
              )}
            </dd>
          </div>
          <div className="meta-list__item">
            <dt>Submitter</dt>
            <dd>
              {submitterEmail}
              {isSubmitter && " (you)"}
            </dd>
          </div>
          <div className="meta-list__item">
            <dt>Receiver</dt>
            <dd>
              {receiverEmail}
              {isReceiver && " (you)"}
            </dd>
          </div>
          <div className="meta-list__item">
            <dt>Created</dt>
            <dd>{formatDate(handoff.created_at)}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Submitted</dt>
            <dd>
              {handoff.submitted_at
                ? formatDate(handoff.submitted_at)
                : "Not submitted"}
            </dd>
          </div>
          <div className="meta-list__item">
            <dt>Decided</dt>
            <dd>
              {handoff.decided_at ? formatDate(handoff.decided_at) : "Pending"}
            </dd>
          </div>
        </dl>

        <h3 className="panel__subtitle">Note</h3>
        <p className="panel__note">{handoff.note ?? "No note."}</p>
      </section>

      {handoff.deliverable_kind === "HDL_REVISION" &&
        handoff.deliverable.evidence && (
          <ReleaseEvidence
            releaseId={handoff.deliverable_id}
            evidence={handoff.deliverable.evidence}
          />
        )}

      {handoff.deliverable_kind === "DV_RESULT" &&
        handoff.deliverable.evidence && (
          <DvResultEvidence evidence={handoff.deliverable.evidence} />
        )}

      {handoff.deliverable_kind === "SYNTHESIS_RESULT" &&
        handoff.deliverable.evidence && (
          <SynthesisResultEvidence evidence={handoff.deliverable.evidence} />
        )}

      {handoff.deliverable_kind === "DFT_RESULT" &&
        handoff.deliverable.evidence && (
          <DftResultEvidence evidence={handoff.deliverable.evidence} />
        )}

      {handoff.deliverable_kind === "STA_RESULT" &&
        handoff.deliverable.evidence && (
          <StaResultEvidence evidence={handoff.deliverable.evidence} />
        )}

      {handoff.deliverable_kind === "PNR_RESULT" &&
        handoff.deliverable.evidence && (
          <PnrResultEvidence evidence={handoff.deliverable.evidence} />
        )}

      <section aria-labelledby="handoff-timeline-title">
        <h2 className="section-title" id="handoff-timeline-title">
          Timeline
        </h2>
        <div className="panel">
          <HandoffTimeline events={handoff.events} users={users} />
        </div>
      </section>

      <ConfirmDialog
        open={acceptOpen}
        title="Accept this handoff?"
        description="The submitter will see this deliverable as accepted."
        confirmLabel="Accept handoff"
        pending={pending}
        error={actionError}
        onConfirm={handleAccept}
        onCancel={() => setAcceptOpen(false)}
      />

      <ConfirmDialog
        open={rejectOpen}
        title="Reject this handoff?"
        description="Explain what needs to change. The submitter will see your reason."
        confirmLabel="Reject handoff"
        pending={pending}
        confirmDisabled={!rejectReason.trim()}
        error={actionError}
        onConfirm={handleReject}
        onCancel={() => {
          setRejectOpen(false);
          setRejectReason("");
        }}
      >
        <label className="field">
          <span>Reason (required)</span>
          <textarea
            value={rejectReason}
            onChange={(event) => setRejectReason(event.target.value)}
            placeholder="What needs to change?"
            maxLength={2000}
            rows={3}
          />
        </label>
      </ConfirmDialog>

      <ConfirmDialog
        open={cancelOpen}
        title="Cancel this handoff?"
        description="The handoff will close and cannot be reopened."
        confirmLabel="Cancel handoff"
        pending={pending}
        error={actionError}
        onConfirm={handleCancel}
        onCancel={() => setCancelOpen(false)}
      />

      {data && canStartSta && (
        <StartStaDialog
          handoff={handoff}
          open={startingSta}
          onOpenChange={setStartingSta}
          onStarted={(runId) => navigate(`/sta/runs/${runId}`)}
        />
      )}

      {data && canStartSynthesis && (
        <StartSynthesisDialog
          handoff={handoff}
          open={startingSynthesis}
          onOpenChange={setStartingSynthesis}
          onStarted={(runId) => navigate(`/synthesis/runs/${runId}`)}
        />
      )}
    </>
  );
}
