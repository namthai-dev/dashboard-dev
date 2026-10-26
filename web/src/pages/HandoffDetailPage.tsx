import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { Banner } from "../components/Banner";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { HandoffTimeline } from "../components/HandoffTimeline";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { StatusBadge } from "../components/StatusBadge";
import { useApiQuery } from "../hooks/useApiQuery";
import { formatDate } from "../lib/format";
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
        fetchOptional(getRevision, handoff.revision_id),
      ]);
      const project = revision
        ? await fetchOptional(getProject, revision.project_id)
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
      const created = await createHandoff({
        revision_id: data.handoff.revision_id,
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
  const canResubmit = handoff.status === "REJECTED" && isSubmitter;
  const hasActions = canSubmit || canCancel || canDecide || canResubmit;

  const submitterEmail =
    users.get(handoff.submitter_user_id)?.email ?? "Unknown user";
  const receiverEmail =
    users.get(handoff.receiver_user_id)?.email ?? "Unknown user";
  const rejection = [...handoff.events]
    .sort((left, right) => right.sequence - left.sequence)
    .find((event) => event.event_type === "REJECTED");

  return (
    <>
      <nav className="page__crumbs" aria-label="Breadcrumb">
        <Link to="/projects">Projects</Link>
        {project && (
          <>
            <span aria-hidden="true">/</span>
            <Link to={`/projects/${project.id}`}>{project.name}</Link>
          </>
        )}
        {revision && (
          <>
            <span aria-hidden="true">/</span>
            <Link to={`/modules/${revision.module_id}`}>
              {revision.module_name}
            </Link>
            <span aria-hidden="true">/</span>
            <Link to={`/revisions/${revision.id}`}>{revision.commit_id}</Link>
          </>
        )}
        <span aria-hidden="true">/</span>
        <span aria-current="page">Handoff</span>
      </nav>

      <PageHeader
        title="Handoff"
        description={`${submitterEmail} → ${receiverEmail}`}
        actions={
          <>
            <StatusBadge status={handoff.status} />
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
            <dt>Revision</dt>
            <dd>
              {revision ? (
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
    </>
  );
}
