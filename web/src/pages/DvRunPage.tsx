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
import { WaveformViewer } from "../components/WaveformViewer";
import { useApiQuery } from "../hooks/useApiQuery";
import { formatBytes, formatDateTime } from "../lib/format";
import {
  cancelDvRun,
  downloadDvArtifact,
  getDvRun,
  getDvWaveform,
  listDvTests,
  publishDvRun,
} from "../services/dv";
import { getHandoff } from "../services/handoffs";
import { ApiError } from "../services/http";
import { getProject } from "../services/projects";
import { useBreadcrumbs } from "../stores/breadcrumbs";
import type {
  DeliverableEnvelope,
  DvRun,
  DvTest,
  HandoffDetail,
  Project,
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

function isActive(run: DvRun | undefined): boolean {
  return run?.status === "QUEUED" || run?.status === "RUNNING";
}

function TestOutput({ test }: { test: DvTest }) {
  const logQuery = useApiQuery(
    async () =>
      test.log_artifact_id
        ? (await downloadDvArtifact(test.log_artifact_id)).text()
        : null,
    [test.id, test.log_artifact_id],
  );
  const waveformQuery = useApiQuery(
    async () =>
      test.vcd_artifact_id
        ? getDvWaveform(test.vcd_artifact_id)
        : null,
    [test.id, test.vcd_artifact_id],
  );

  return (
    <section className="panel" aria-labelledby="dv-test-output-title">
      <h2 className="panel__title" id="dv-test-output-title">
        {test.name}
      </h2>

      <h3 className="panel__subtitle">Log</h3>
      {!test.log_artifact_id && (
        <p className="panel__note">No log recorded for this testcase.</p>
      )}
      {logQuery.loading && test.log_artifact_id && (
        <LoadingState label="Loading log…" />
      )}
      {logQuery.error && (
        <ErrorState
          message={logQuery.error.message}
          onRetry={logQuery.reload}
        />
      )}
      {logQuery.data !== undefined && logQuery.data !== null && (
        <pre className="job-log__content">{logQuery.data}</pre>
      )}

      <h3 className="panel__subtitle">Waveform</h3>
      {!test.vcd_artifact_id && (
        <p className="panel__note">No VCD waveform was recorded.</p>
      )}
      {waveformQuery.loading && test.vcd_artifact_id && (
        <LoadingState label="Loading waveform…" />
      )}
      {waveformQuery.error && (
        <ErrorState
          message={waveformQuery.error.message}
          onRetry={waveformQuery.reload}
        />
      )}
      {waveformQuery.data && <WaveformViewer waveform={waveformQuery.data} />}
    </section>
  );
}

export function DvRunPage() {
  const { runId = "" } = useParams<{ runId: string }>();
  const navigate = useNavigate();

  const { data, error, loading, reload } = useApiQuery(
    async () => {
      const run = await getDvRun(runId);
      const [tests, project, handoff] = await Promise.all([
        listDvTests(run.id),
        fetchOptional<Project>(getProject, run.project_id),
        fetchOptional<HandoffDetail>(getHandoff, run.handoff_id),
      ]);
      return { run, tests, project, handoff };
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

  const [selectedTestId, setSelectedTestId] = useState<string | null>(null);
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
    { label: "DV run" },
  ]);

  async function handleCancel() {
    setCancelError(null);
    setCancelling(true);
    try {
      await cancelDvRun(runId);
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
      const envelope = await publishDvRun(runId);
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
    return <LoadingState label="Loading DV run…" />;
  }

  if (error instanceof ApiError && error.status === 404) {
    return (
      <EmptyState
        title="DV run not found"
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

  const { run, tests } = data;
  const selectedTest = tests.find((test) => test.id === selectedTestId) ?? null;
  const passed = tests.filter((test) => test.status === "PASS").length;

  return (
    <>
      <PageHeader
        title="DV run"
        description={
          data.project ? data.project.name : "Design verification run"
        }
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

      <section className="panel" aria-labelledby="dv-run-summary-title">
        <h2 className="panel__title" id="dv-run-summary-title">
          Run summary
        </h2>
        <dl className="meta-list">
          <div className="meta-list__item">
            <dt>Progress</dt>
            <dd>
              {passed} of {tests.length} testcases passed
            </dd>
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
            <dt>Bundle SHA-256</dt>
            <dd className="meta-list__mono">
              {run.bundle_sha256 ?? "Not prepared"}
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

      <section aria-labelledby="dv-tests-title">
        <h2 className="section-title" id="dv-tests-title">
          Testcases
        </h2>
        {tests.length === 0 ? (
          <EmptyState
            title="No testcases yet"
            description="Testcases appear after the run's bundle is prepared."
          />
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Testcase</th>
                  <th scope="col">Top module</th>
                  <th scope="col">Status</th>
                  <th scope="col">Exit code</th>
                  <th scope="col">
                    <span className="visually-hidden">Open</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {tests.map((test) => (
                  <tr key={test.id}>
                    <td>{test.name}</td>
                    <td className="meta-list__mono">{test.top_module}</td>
                    <td>
                      <StatusBadge status={test.status} />
                    </td>
                    <td>{test.exit_code ?? "—"}</td>
                    <td className="table__actions">
                      <button
                        className="table__link"
                        type="button"
                        onClick={() =>
                          setSelectedTestId(
                            selectedTestId === test.id ? null : test.id,
                          )
                        }
                        aria-pressed={selectedTestId === test.id}
                      >
                        {selectedTestId === test.id ? "Hide" : "View"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {selectedTest && <TestOutput key={selectedTest.id} test={selectedTest} />}

      {release && (
        <NewHandoffDialog
          deliverableKind="DV_RESULT"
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
        title="Cancel this DV run?"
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
