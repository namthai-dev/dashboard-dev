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
import {
  cancelDftRun,
  downloadDftArtifact,
  getDftRun,
  listDftArtifacts,
  publishDftRun,
  updateDftRun,
  uploadDftArtifact,
} from "../services/dft";
import { getHandoff } from "../services/handoffs";
import { ApiError } from "../services/http";
import { getProject } from "../services/projects";
import { useBreadcrumbs } from "../stores/breadcrumbs";
import type {
  DeliverableEnvelope,
  DftArtifact,
  DftArtifactKind,
  DftRun,
  DftSummary,
  HandoffDetail,
  Project,
} from "../types";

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

const ARTIFACT_KINDS: DftArtifactKind[] = [
  "SCAN_REPORT",
  "COVERAGE",
  "ATPG",
  "LOG",
  "OTHER",
];

function numberOrNull(value: string): number | null {
  if (!value.trim()) {
    return null;
  }
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function SummaryForm({
  run,
  onSaved,
}: {
  run: DftRun;
  onSaved: () => void;
}) {
  const [scanChains, setScanChains] = useState(
    run.summary?.scan_chains?.toString() ?? "",
  );
  const [coverage, setCoverage] = useState(
    run.summary?.coverage?.toString() ?? "",
  );
  const [patterns, setPatterns] = useState(
    run.summary?.patterns?.toString() ?? "",
  );
  const [tool, setTool] = useState(run.summary?.tool?.toString() ?? "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const canEdit = run.status === "DRAFT" || run.status === "RUNNING";

  async function handleSave() {
    const summary: DftSummary = {
      scan_chains: numberOrNull(scanChains),
      coverage: numberOrNull(coverage),
      patterns: numberOrNull(patterns),
      tool: tool.trim() || null,
    };
    setSaving(true);
    setError(null);
    try {
      await updateDftRun(run.id, { summary });
      onSaved();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Something went wrong");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="panel" aria-labelledby="dft-summary-title">
      <h2 className="panel__title" id="dft-summary-title">
        DFT summary
      </h2>

      {error && <Banner tone="error">{error}</Banner>}

      <div className="create-dialog__fields">
        <label className="field">
          <span>Scan chains</span>
          <input
            type="number"
            min={0}
            value={scanChains}
            onChange={(event) => setScanChains(event.target.value)}
          />
        </label>
        <label className="field">
          <span>Coverage (0–1)</span>
          <input
            type="number"
            step="0.001"
            min={0}
            max={1}
            value={coverage}
            onChange={(event) => setCoverage(event.target.value)}
          />
        </label>
        <label className="field">
          <span>ATPG patterns</span>
          <input
            type="number"
            min={0}
            value={patterns}
            onChange={(event) => setPatterns(event.target.value)}
          />
        </label>
        <label className="field">
          <span>Tool and version</span>
          <input
            type="text"
            maxLength={200}
            value={tool}
            onChange={(event) => setTool(event.target.value)}
          />
        </label>
      </div>

      <button
        className="button button--primary button--small"
        type="button"
        onClick={() => void handleSave()}
        disabled={saving || !canEdit}
      >
        {saving ? "Saving…" : "Save summary"}
      </button>
      {!canEdit && (
        <p className="panel__note">
          This run is closed; its summary can no longer change.
        </p>
      )}
    </section>
  );
}

function EvidenceUpload({
  run,
  onUploaded,
}: {
  run: DftRun;
  onUploaded: () => void;
}) {
  const [kind, setKind] = useState<DftArtifactKind>("SCAN_REPORT");
  const [file, setFile] = useState<File | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const canEdit = run.status === "DRAFT" || run.status === "RUNNING";

  async function handleUpload() {
    if (!file) {
      setError("Choose a file to upload.");
      return;
    }
    setError(null);
    setProgress(0);
    try {
      await uploadDftArtifact(run.id, kind, file, setProgress);
      setFile(null);
      setProgress(null);
      onUploaded();
    } catch (cause) {
      setProgress(null);
      setError(cause instanceof Error ? cause.message : "Upload failed");
    }
  }

  if (!canEdit) {
    return null;
  }

  return (
    <section className="panel" aria-labelledby="dft-upload-title">
      <h2 className="panel__title" id="dft-upload-title">
        Add evidence
      </h2>

      {error && <Banner tone="error">{error}</Banner>}

      <div className="create-dialog__fields">
        <label className="field">
          <span>Kind</span>
          <select
            value={kind}
            onChange={(event) =>
              setKind(event.target.value as DftArtifactKind)
            }
          >
            {ARTIFACT_KINDS.map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>File</span>
          <input
            type="file"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          />
        </label>
      </div>

      <button
        className="button button--primary button--small"
        type="button"
        onClick={() => void handleUpload()}
        disabled={progress !== null || !file}
      >
        {progress !== null ? `Uploading ${progress}%` : "Upload evidence"}
      </button>
    </section>
  );
}

export function DftRunPage() {
  const { runId = "" } = useParams<{ runId: string }>();
  const navigate = useNavigate();

  const { data, error, loading, reload } = useApiQuery(
    async () => {
      const run = await getDftRun(runId);
      const [artifacts, project, handoff] = await Promise.all([
        listDftArtifacts(run.id),
        fetchOptional<Project>(getProject, run.project_id),
        fetchOptional<HandoffDetail>(getHandoff, run.handoff_id),
      ]);
      return { run, artifacts, project, handoff };
    },
    [runId],
  );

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
    { label: "DFT run" },
  ]);

  async function applyStatus(status: DftRun["status"]) {
    setActionError(null);
    try {
      await updateDftRun(runId, {
        status,
        error_message: status === "FAILED" ? "Marked failed by the engineer" : undefined,
      });
      reload();
    } catch (cause) {
      setActionError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    }
  }

  async function handleCancel() {
    setActionError(null);
    try {
      await cancelDftRun(runId);
      reload();
    } catch (cause) {
      setActionError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    }
  }

  async function handleDownload(artifact: DftArtifact) {
    setActionError(null);
    try {
      const blob = await downloadDftArtifact(artifact.id);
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
      const envelope = await publishDftRun(runId);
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
    return <LoadingState label="Loading DFT run…" />;
  }

  if (error instanceof ApiError && error.status === 404) {
    return (
      <EmptyState
        title="DFT run not found"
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
  const canEdit = run.status === "DRAFT" || run.status === "RUNNING";

  return (
    <>
      <PageHeader
        title="DFT run"
        description={data.project ? data.project.name : "Design for test run"}
        actions={
          <>
            <StatusBadge status={run.status} />
            {run.status === "DRAFT" && (
              <button
                className="button button--primary button--small"
                type="button"
                onClick={() => void applyStatus("RUNNING")}
              >
                Start run
              </button>
            )}
            {run.status === "RUNNING" && (
              <>
                <button
                  className="button button--primary button--small"
                  type="button"
                  onClick={() => void applyStatus("SUCCEEDED")}
                >
                  Mark succeeded
                </button>
                <button
                  className="button button--ghost button--small"
                  type="button"
                  onClick={() => void applyStatus("FAILED")}
                >
                  Mark failed
                </button>
              </>
            )}
            {canEdit && (
              <button
                className="button button--ghost button--small"
                type="button"
                onClick={() => void handleCancel()}
              >
                Cancel run
              </button>
            )}
            {run.status === "SUCCEEDED" && (
              <button
                className="button button--primary button--small"
                type="button"
                onClick={() => void handlePublish()}
                disabled={publishing}
              >
                {publishing ? "Publishing…" : "Publish & hand off"}
              </button>
            )}
          </>
        }
      />

      {run.error_message && <Banner tone="error">{run.error_message}</Banner>}
      {actionError && <Banner tone="error">{actionError}</Banner>}

      <section className="panel" aria-labelledby="dft-run-summary-title">
        <h2 className="panel__title" id="dft-run-summary-title">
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
            <dt>Upstream bundle</dt>
            <dd>{run.bundle_key ? "Linked" : "Not linked"}</dd>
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

      <SummaryForm key={run.version} run={run} onSaved={reload} />

      <EvidenceUpload run={run} onUploaded={reload} />

      <section aria-labelledby="dft-artifacts-title">
        <h2 className="section-title" id="dft-artifacts-title">
          Evidence
        </h2>
        {artifacts.length === 0 ? (
          <EmptyState
            title="No evidence yet"
            description="Upload scan, coverage, ATPG, or log evidence for this run."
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

      {release && (
        <NewHandoffDialog
          deliverableKind="DFT_RESULT"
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
