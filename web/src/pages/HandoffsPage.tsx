import type { ChangeEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { Banner } from "../components/Banner";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { StatusBadge } from "../components/StatusBadge";
import { useApiQuery } from "../hooks/useApiQuery";
import { useBreadcrumbs } from "../stores/breadcrumbs";
import { formatDate } from "../lib/format";
import { listHandoffs } from "../services/handoffs";
import { getRevisions } from "../services/rtl";
import { getUsers } from "../services/users";
import type { HandoffStatus, RevisionSummary, User } from "../types";

type Box = "inbox" | "sent";

const STATUS_OPTIONS: { value: HandoffStatus; label: string }[] = [
  { value: "DRAFT", label: "Draft" },
  { value: "SUBMITTED", label: "Submitted" },
  { value: "ACCEPTED", label: "Accepted" },
  { value: "REJECTED", label: "Rejected" },
  { value: "CANCELLED", label: "Cancelled" },
];

function unique(values: string[]): string[] {
  return [...new Set(values)];
}

export function HandoffsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const box: Box = searchParams.get("box") === "sent" ? "sent" : "inbox";
  const requestedStatus = searchParams.get("status");
  const status =
    STATUS_OPTIONS.find((option) => option.value === requestedStatus)?.value ??
    null;

  useBreadcrumbs([{ label: "Handoffs" }]);

  const { data, error, loading, reload } = useApiQuery(
    async () => {
      const handoffs = await listHandoffs({ box, status });
      const revisionIds = unique(
        handoffs
          .map((handoff) => handoff.revision_id)
          .filter((id): id is string => id !== null),
      );
      const userIds = unique(
        handoffs.map((handoff) =>
          box === "sent"
            ? handoff.receiver_user_id
            : handoff.submitter_user_id,
        ),
      );

      const [revisionResult, userResult] = await Promise.allSettled([
        getRevisions(revisionIds),
        getUsers(userIds),
      ]);

      const warnings: string[] = [];
      if (revisionResult.status === "rejected") {
        warnings.push("Some revisions could not be loaded.");
      }
      if (userResult.status === "rejected") {
        warnings.push("Some users could not be loaded.");
      }

      return {
        handoffs,
        revisions: new Map<string, RevisionSummary>(
          revisionResult.status === "fulfilled"
            ? revisionResult.value.map((revision) => [revision.id, revision])
            : [],
        ),
        users: new Map<string, User>(
          userResult.status === "fulfilled"
            ? userResult.value.map((user) => [user.id, user])
            : [],
        ),
        warnings,
      };
    },
    [box, status],
  );

  function tabPath(target: Box): string {
    const params = new URLSearchParams(searchParams);
    if (target === "inbox") {
      params.delete("box");
    } else {
      params.set("box", target);
    }

    const query = params.toString();

    return `/handoffs${query ? `?${query}` : ""}`;
  }

  function handleStatusChange(event: ChangeEvent<HTMLSelectElement>) {
    const params = new URLSearchParams(searchParams);
    if (event.target.value) {
      params.set("status", event.target.value);
    } else {
      params.delete("status");
    }
    setSearchParams(params);
  }

  function clearStatus() {
    const params = new URLSearchParams(searchParams);
    params.delete("status");
    setSearchParams(params);
  }

  return (
    <>
      <PageHeader
        title="Handoffs"
        description="Review deliverables sent between design stages."
      />

      <div className="handoff-toolbar">
        <nav className="tabs" aria-label="Handoff boxes">
          <Link
            className="tabs__link"
            to={tabPath("inbox")}
            aria-current={box === "inbox" ? "page" : undefined}
          >
            Inbox
          </Link>
          <Link
            className="tabs__link"
            to={tabPath("sent")}
            aria-current={box === "sent" ? "page" : undefined}
          >
            Sent
          </Link>
        </nav>
        <label className="field field--compact">
          <span>Status</span>
          <select value={status ?? ""} onChange={handleStatusChange}>
            <option value="">All statuses</option>
            {STATUS_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      {loading && <LoadingState label="Loading handoffs…" />}

      {!loading && error && (
        <ErrorState message={error.message} onRetry={reload} />
      )}

      {!loading && !error && data && (
        <>
          {data.warnings.map((warning) => (
            <Banner key={warning} tone="warning">
              {warning}
            </Banner>
          ))}

          {data.handoffs.length === 0 ? (
            status ? (
              <EmptyState
                title="No handoffs match this filter"
                description="Try a different status or clear the filter."
                action={
                  <button
                    className="button button--ghost button--small"
                    type="button"
                    onClick={clearStatus}
                  >
                    Clear filter
                  </button>
                }
              />
            ) : (
              <EmptyState
                title={box === "inbox" ? "Inbox is empty" : "No sent handoffs"}
                description={
                  box === "inbox"
                    ? "Handoffs sent to you appear here once submitted."
                    : "Handoffs you create appear here."
                }
              />
            )
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">Status</th>
                    <th scope="col">Module / commit</th>
                    <th scope="col">{box === "inbox" ? "From" : "To"}</th>
                    <th scope="col">Updated</th>
                    <th scope="col">
                      <span className="visually-hidden">Open</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {data.handoffs.map((handoff) => {
                    const revision = handoff.revision_id
                      ? data.revisions.get(handoff.revision_id)
                      : undefined;
                    const releaseRevision =
                      handoff.deliverable.evidence?.revision;
                    const counterpartId =
                      box === "sent"
                        ? handoff.receiver_user_id
                        : handoff.submitter_user_id;
                    const counterpart = data.users.get(counterpartId);

                    return (
                      <tr key={handoff.id}>
                        <td>
                          <StatusBadge status={handoff.status} />
                        </td>
                        <td>
                          {revision ? (
                            <span className="table__stack">
                              <span className="table__title">
                                {revision.module_name}
                              </span>
                              <span className="table__meta">
                                {revision.commit_id}
                              </span>
                            </span>
                          ) : releaseRevision ? (
                            <span className="table__stack">
                              <span className="table__title">HDL release</span>
                              <span className="table__meta">
                                Workspace revision #{releaseRevision.sequence}
                              </span>
                            </span>
                          ) : handoff.deliverable_kind === "DV_RESULT" ? (
                            <span className="table__stack">
                              <span className="table__title">DV results</span>
                              <span className="table__meta">
                                {handoff.deliverable.evidence?.counts
                                  ? `${handoff.deliverable.evidence.counts.passed}/${handoff.deliverable.evidence.counts.total} passed`
                                  : "Verification results"}
                              </span>
                            </span>
                          ) : handoff.deliverable_kind === "SYNTHESIS_RESULT" ? (
                            <span className="table__stack">
                              <span className="table__title">
                                Synthesis results
                              </span>
                              <span className="table__meta">
                                {handoff.deliverable.evidence?.metrics &&
                                "cells" in handoff.deliverable.evidence.metrics
                                  ? `${handoff.deliverable.evidence.metrics.cells ?? "?"} cells`
                                  : "QoR metrics"}
                              </span>
                            </span>
                          ) : handoff.deliverable_kind === "PNR_RESULT" ? (
                            <span className="table__stack">
                              <span className="table__title">PnR results</span>
                              <span className="table__meta">
                                {handoff.deliverable.evidence?.metrics &&
                                "die_area" in handoff.deliverable.evidence.metrics &&
                                handoff.deliverable.evidence.metrics.die_area != null
                                  ? `${handoff.deliverable.evidence.metrics.die_area} um²`
                                  : "Physical results"}
                              </span>
                            </span>
                          ) : handoff.deliverable_kind === "STA_RESULT" ? (
                            <span className="table__stack">
                              <span className="table__title">STA results</span>
                              <span className="table__meta">
                                {handoff.deliverable.evidence?.metrics &&
                                "violating_paths" in handoff.deliverable.evidence.metrics &&
                                handoff.deliverable.evidence.metrics.wns != null
                                  ? `WNS ${handoff.deliverable.evidence.metrics.wns}`
                                  : "Timing reports"}
                              </span>
                            </span>
                          ) : handoff.deliverable_kind === "DFT_RESULT" ? (
                            <span className="table__stack">
                              <span className="table__title">DFT results</span>
                              <span className="table__meta">
                                {handoff.deliverable.evidence?.summary?.coverage !=
                                null
                                  ? `${Math.round(
                                      Number(
                                        handoff.deliverable.evidence.summary
                                          .coverage,
                                      ) * 100,
                                    )}% coverage`
                                  : "Scan evidence"}
                              </span>
                            </span>
                          ) : (
                            <span className="table__meta">
                              Deliverable unavailable
                            </span>
                          )}
                        </td>
                        <td>{counterpart?.email ?? "Unknown user"}</td>
                        <td>{formatDate(handoff.updated_at)}</td>
                        <td className="table__actions">
                          <Link
                            className="table__link"
                            to={`/handoffs/${handoff.id}`}
                            aria-label={`Open handoff for ${
                              revision?.commit_id ?? "this revision"
                            }`}
                          >
                            View
                          </Link>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </>
  );
}
