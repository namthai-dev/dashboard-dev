import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { Banner } from "../components/Banner";
import { NewHandoffDialog } from "../components/create/NewHandoffDialog";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { StatusBadge } from "../components/StatusBadge";
import { useApiQuery } from "../hooks/useApiQuery";
import { formatBytes, formatDateTime } from "../lib/format";
import { getHandoff } from "../services/handoffs";
import { ApiError } from "../services/http";
import {
  cancelPnrRun,
  downloadPnrArtifact,
  getPnrRun,
  listPnrArtifacts,
  publishPnrRun,
} from "../services/pnr";
import { getProject } from "../services/projects";
import { useBreadcrumbs } from "../stores/breadcrumbs";
import type {
  DeliverableEnvelope,
  HandoffDetail,
  PnrArtifact,
  PnrRun,
  Project,
} from "../types";

const POLL_INTERVAL_MS = 2000;
const TEXT_KINDS = new Set(["LOG", "REPORT", "DRC", "SCRIPT"]);

async function fetchOptional<T>(
  fetchOne: (id: string) => Promise<T>,
  id: string,
): Promise<T | null> {
  try {
    return await fetchOne(id);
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

function isActive(run: PnrRun | undefined): boolean {
  return run?.status === "QUEUED" || run?.status === "RUNNING";
}

function ArtifactText({ artifact }: { artifact: PnrArtifact }) {
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    downloadPnrArtifact(artifact.id)
      .then(async (blob) => {
        if (active) {
          setText(await blob.text());
        }
      })
      .catch((cause: unknown) => {
        if (active) {
          setError(
            cause instanceof Error ? cause.message : "Failed to load artifact",
          );
        }
      });
    return () => {
      active = false;
    };
  }, [artifact.id]);

  if (error) {
    return <ErrorState message={error} onRetry={() => undefined} />;
  }
  if (text === null) {
    return <LoadingState label="Loading artifact…" />;
  }
  return <pre className="job-log__content">{text}</pre>;
}

export function PnrRunPage() {
  const { runId = "" } = useParams<{ runId: string }>();
  const navigate = useNavigate();

  const { data, error, loading, reload } = useApiQuery(
    async () => {
      const run = await getPnrRun(runId);
      const [artifacts, project, handoff] = await Promise.all([
        listPnrArtifacts(run.id),
        fetchOptional<Project>(getProject, run.project_id),
        fetchOptional<HandoffDetail>(getHandoff, run.handoff_id),
      ]);
      return { run, artifacts, project, handoff };
    },
    [runId],
  );

  const active = isActive(data?.run);
  useEffect(() => {
    if (!active) {
      return;
    }
    const timer = window.setInterval(reload, POLL_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [active, reload]);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [publishing, setPublishing] = useState(false);
  const [release, setRelease] = useState<DeliverableEnvelope | null>(null);
  const [handoffOpen, setHandoffOpen] = useState(false);

  useBreadcrumbs([
    { label: "Projects", to: "/projects" },
    ...(data?.project
      ? [{ label: data.project.name, to: `/projects/${data.project.id}` }]
      : []),
    ...(data?.handoff
      ? [{ label: "Handoff", to: `/handoffs/${data.handoff.id}` }]
      : []),
    { label: "PnR run" },
  ]);

  async function handleCancel() {
    setActionError(null);
    try {
      await cancelPnrRun(runId);
      reload();
    } catch (cause) {
      setActionError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    }
  }

  async function handleDownload(artifact: PnrArtifact) {
    setActionError(null);
    try {
      const blob = await downloadPnrArtifact(artifact.id);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = artifact.filename;
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (cause) {
      setActionError(
        cause instanceof Error ? cause.message : "Download failed",
      );
    }
  }

  async function handlePublish() {
    setActionError(null);
    setPublishing(true);
    try {
      const envelope = await publishPnrRun(runId);
      setRelease(envelope);
      setHandoffOpen(true);
    } catch (cause) {
      setActionError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    } finally {
      setPublishing(false);
    }
  }

  if (loading && !data) {
    return <LoadingState label="Loading PnR run…" />;
  }

  if (error instanceof ApiError && error.status === 404) {
    return (
      <EmptyState
        title="PnR run not found"
        description="This run may have been removed, or the link is incorrect."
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

  const { run, artifacts } = data;
  const selected = artifacts.find((artifact) => artifact.id === selectedId);

  return (
    <>
      <PageHeader
        title="PnR run"
        description={data.project ? data.project.name : "Place and route run"}
        actions={
          <>
            <StatusBadge status={run.status} />
            <button
              className="button button--primary button--small"
              type="button"
              onClick={() => void handlePublish()}
              disabled={run.status !== "SUCCEEDED" || publishing}
            >
              {publishing ? "Publishing…" : "Publish & hand off"}
            </button>
            <button
              className="button button--ghost button--small"
              type="button"
              onClick={() => void handleCancel()}
              disabled={run.status !== "QUEUED"}
            >
              Cancel run
            </button>
          </>
        }
      />

      {run.error_message && <Banner tone="error">{run.error_message}</Banner>}
      {actionError && <Banner tone="error">{actionError}</Banner>}

      <section className="panel" aria-labelledby="pnr-summary-title">
        <h2 className="panel__title" id="pnr-summary-title">
          Run summary
        </h2>
        <dl className="meta-list">
          <div className="meta-list__item">
            <dt>Handoff</dt>
            <dd>
              {data.handoff ? (
                <Link className="text-link" to={`/handoffs/${data.handoff.id}`}>
                  Open handoff
                </Link>
              ) : (
                "Unavailable"
              )}
            </dd>
          </div>
          <div className="meta-list__item">
            <dt>Bundle size</dt>
            <dd>
              {run.bundle_size_bytes
                ? formatBytes(run.bundle_size_bytes)
                : "—"}
            </dd>
          </div>
          <div className="meta-list__item">
            <dt>Created</dt>
            <dd>{formatDateTime(run.created_at)}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Updated</dt>
            <dd>{formatDateTime(run.updated_at)}</dd>
          </div>
        </dl>
      </section>

      <section className="panel" aria-labelledby="pnr-inputs-title">
        <h2 className="panel__title" id="pnr-inputs-title">
          Inputs
        </h2>
        {run.inputs ? (
          <dl className="meta-list">
            <div className="meta-list__item">
              <dt>Netlist</dt>
              <dd className="meta-list__mono">{run.inputs.netlist.path}</dd>
            </div>
            <div className="meta-list__item">
              <dt>Netlist SHA-256</dt>
              <dd className="meta-list__hash">
                {run.inputs.netlist.sha256}
              </dd>
            </div>
            <div className="meta-list__item">
              <dt>Constraints</dt>
              <dd className="meta-list__mono">
                {run.inputs.constraints.path}
              </dd>
            </div>
            <div className="meta-list__item">
              <dt>Constraints SHA-256</dt>
              <dd className="meta-list__hash">
                {run.inputs.constraints.sha256}
              </dd>
            </div>
            <div className="meta-list__item">
              <dt>Top module</dt>
              <dd className="meta-list__mono">{run.inputs.top_module}</dd>
            </div>
          </dl>
        ) : (
          <p className="panel__note">
            Inputs are recorded when the worker resolves the deliverable
            bundle.
          </p>
        )}
      </section>

      <section className="panel" aria-labelledby="pnr-metrics-title">
        <h2 className="panel__title" id="pnr-metrics-title">
          Physical results
        </h2>
        {run.metrics ? (
          <dl className="meta-list">
            <div className="meta-list__item">
              <dt>Die area</dt>
              <dd>{run.metrics.die_area ?? "—"}</dd>
            </div>
            <div className="meta-list__item">
              <dt>Utilization</dt>
              <dd>
                {run.metrics.utilization != null
                  ? `${run.metrics.utilization}%`
                  : "—"}
              </dd>
            </div>
            <div className="meta-list__item">
              <dt>DRC violations</dt>
              <dd>{run.metrics.drc_violations ?? "—"}</dd>
            </div>
            <div className="meta-list__item">
              <dt>WNS</dt>
              <dd>{run.metrics.wns ?? "—"}</dd>
            </div>
          </dl>
        ) : (
          <p className="panel__note">Metrics appear when the run succeeds.</p>
        )}
      </section>

      <section aria-labelledby="pnr-artifacts-title">
        <h2 className="section-title" id="pnr-artifacts-title">
          Artifacts
        </h2>
        {artifacts.length === 0 ? (
          <EmptyState
            title="No artifacts yet"
            description="DEF, GDS, and the reports appear after the flow completes."
          />
        ) : (
          <ul className="waveform-list">
            {artifacts.map((artifact) => (
              <li className="waveform-list__item" key={artifact.id}>
                <span className="waveform-list__name">
                  {artifact.kind} · {artifact.filename} ·{" "}
                  {formatBytes(artifact.size_bytes)}
                </span>
                <div className="waveform-list__actions">
                  {TEXT_KINDS.has(artifact.kind) && (
                    <button
                      className="button button--ghost button--small"
                      type="button"
                      onClick={() =>
                        setSelectedId(
                          selectedId === artifact.id ? null : artifact.id,
                        )
                      }
                      aria-pressed={selectedId === artifact.id}
                    >
                      {selectedId === artifact.id ? "Hide" : "View"}
                    </button>
                  )}
                  <button
                    className="button button--ghost button--small"
                    type="button"
                    onClick={() => void handleDownload(artifact)}
                  >
                    Download
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {selected && (
        <section className="panel">
          <h2 className="panel__title">{selected.filename}</h2>
          <ArtifactText key={selected.id} artifact={selected} />
        </section>
      )}

      {release && (
        <NewHandoffDialog
          deliverableKind="PNR_RESULT"
          deliverableId={release.deliverable_id}
          projectId={release.project_id}
          deliverable={release}
          open={handoffOpen}
          onOpenChange={setHandoffOpen}
          onCreated={(handoffId) => navigate(`/handoffs/${handoffId}`)}
        />
      )}
    </>
  );
}
