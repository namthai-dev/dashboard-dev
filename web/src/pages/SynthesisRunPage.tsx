import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { Banner } from "../components/Banner";
import { ConfirmDialog } from "../components/ConfirmDialog";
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
import { getProject } from "../services/projects";
import {
  cancelSynthesisRun,
  downloadSynthesisArtifact,
  getSynthesisRun,
  listSynthesisArtifacts,
  publishSynthesisRun,
} from "../services/synthesis";
import { useBreadcrumbs } from "../stores/breadcrumbs";
import type {
  DeliverableEnvelope,
  HandoffDetail,
  Project,
  SynthesisArtifact,
  SynthesisRun,
} from "../types";

const POLL_INTERVAL_MS = 2000;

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

function isActive(run: SynthesisRun | undefined): boolean {
  return run?.status === "QUEUED" || run?.status === "RUNNING";
}

function ArtifactPreview({
  artifact,
}: {
  artifact: SynthesisArtifact;
}) {
  const [text, setText] = useState<string | null>(null);
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    let objectUrl: string | null = null;

    downloadSynthesisArtifact(artifact.id)
      .then(async (blob) => {
        if (!active) {
          return;
        }
        if (artifact.kind === "SCHEMATIC") {
          objectUrl = URL.createObjectURL(blob);
          setImageUrl(objectUrl);
        } else {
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
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl);
      }
    };
  }, [artifact.id, artifact.kind]);

  if (error) {
    return <ErrorState message={error} onRetry={() => undefined} />;
  }
  if (imageUrl) {
    return (
      <div className="schematic-view">
        <img
          className="schematic-view__image"
          src={imageUrl}
          alt={`Schematic for ${artifact.filename}`}
        />
      </div>
    );
  }
  if (text !== null) {
    return <pre className="job-log__content">{text}</pre>;
  }
  return <LoadingState label="Loading artifact…" />;
}

export function SynthesisRunPage() {
  const { runId = "" } = useParams<{ runId: string }>();
  const navigate = useNavigate();

  const { data, error, loading, reload } = useApiQuery(
    async () => {
      const run = await getSynthesisRun(runId);
      const [artifacts, project, handoff] = await Promise.all([
        listSynthesisArtifacts(run.id),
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
  const [cancelOpen, setCancelOpen] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [cancelError, setCancelError] = useState<string | null>(null);
  const [publishing, setPublishing] = useState(false);
  const [publishError, setPublishError] = useState<string | null>(null);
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
    { label: "Synthesis run" },
  ]);

  async function handleCancel() {
    setCancelError(null);
    setCancelling(true);
    try {
      await cancelSynthesisRun(runId);
      setCancelOpen(false);
      reload();
    } catch (cause) {
      setCancelError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    } finally {
      setCancelling(false);
    }
  }

  async function handlePublish() {
    setPublishError(null);
    setPublishing(true);
    try {
      const envelope = await publishSynthesisRun(runId);
      setRelease(envelope);
      setHandoffOpen(true);
    } catch (cause) {
      setPublishError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    } finally {
      setPublishing(false);
    }
  }

  if (loading && !data) {
    return <LoadingState label="Loading synthesis run…" />;
  }

  if (error instanceof ApiError && error.status === 404) {
    return (
      <EmptyState
        title="Synthesis run not found"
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
        title="Synthesis run"
        description={data.project ? data.project.name : "Logic synthesis run"}
        actions={
          <>
            <StatusBadge status={run.status} />
            <button
              className="button button--primary button--small"
              type="button"
              onClick={handlePublish}
              disabled={run.status !== "SUCCEEDED" || publishing}
            >
              {publishing ? "Publishing…" : "Publish & hand off"}
            </button>
            <button
              className="button button--ghost button--small"
              type="button"
              onClick={() => {
                setCancelError(null);
                setCancelOpen(true);
              }}
              disabled={run.status !== "QUEUED" || cancelling}
            >
              Cancel run
            </button>
          </>
        }
      />

      {run.error_message && <Banner tone="error">{run.error_message}</Banner>}
      {publishError && <Banner tone="error">{publishError}</Banner>}

      <section className="panel" aria-labelledby="synthesis-summary-title">
        <h2 className="panel__title" id="synthesis-summary-title">
          Run summary
        </h2>
        <dl className="meta-list">
          <div className="meta-list__item">
            <dt>Top module</dt>
            <dd className="meta-list__mono">{run.top_module}</dd>
          </div>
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

      <section className="panel" aria-labelledby="synthesis-qor-title">
        <h2 className="panel__title" id="synthesis-qor-title">
          Quality of results
        </h2>
        {run.metrics ? (
          <dl className="meta-list">
            <div className="meta-list__item">
              <dt>Cells</dt>
              <dd>{run.metrics.cells ?? "—"}</dd>
            </div>
            <div className="meta-list__item">
              <dt>Wires</dt>
              <dd>{run.metrics.wires ?? "—"}</dd>
            </div>
            <div className="meta-list__item">
              <dt>Area</dt>
              <dd>{run.metrics.area ?? "—"}</dd>
            </div>
            <div className="meta-list__item">
              <dt>Warnings</dt>
              <dd>{run.metrics.warnings}</dd>
            </div>
          </dl>
        ) : (
          <p className="panel__note">Metrics appear when the run succeeds.</p>
        )}
      </section>

      <section aria-labelledby="synthesis-artifacts-title">
        <h2 className="section-title" id="synthesis-artifacts-title">
          Artifacts
        </h2>
        {artifacts.length === 0 ? (
          <EmptyState
            title="No artifacts yet"
            description="The Yosys log, netlist, and schematic appear after synthesis."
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
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {selected && (
        <section className="panel">
          <h2 className="panel__title">{selected.filename}</h2>
          <ArtifactPreview key={selected.id} artifact={selected} />
        </section>
      )}

      {release && (
        <NewHandoffDialog
          deliverableKind="SYNTHESIS_RESULT"
          deliverableId={release.deliverable_id}
          projectId={release.project_id}
          deliverable={release}
          open={handoffOpen}
          onOpenChange={setHandoffOpen}
          onCreated={(handoffId) => navigate(`/handoffs/${handoffId}`)}
        />
      )}

      <ConfirmDialog
        open={cancelOpen}
        title="Cancel this synthesis run?"
        description="A queued run will not execute."
        confirmLabel="Cancel run"
        pending={cancelling}
        error={cancelError}
        onConfirm={handleCancel}
        onCancel={() => setCancelOpen(false)}
      />
    </>
  );
}
