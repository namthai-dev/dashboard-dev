import { useState } from "react";

import { Banner } from "./Banner";
import { EmptyState } from "./EmptyState";
import { ErrorState } from "./ErrorState";
import { LoadingState } from "./LoadingState";
import { SchematicView } from "./SchematicView";
import { WaveformViewer } from "./WaveformViewer";
import { useApiQuery } from "../hooks/useApiQuery";
import { downloadArtifact, getWaveform } from "../services/jobs";
import type { JobArtifact, Waveform } from "../types";

/** Renders every log artifact a job produced. */
export function JobLogs({ artifacts }: { artifacts: JobArtifact[] }) {
  const logArtifacts = artifacts.filter((artifact) => artifact.kind === "LOG");
  const logIds = logArtifacts.map((artifact) => artifact.id).join(",");

  const logQuery = useApiQuery(
    async () =>
      Promise.all(
        logArtifacts.map(async (artifact) => ({
          artifact,
          content: await (await downloadArtifact(artifact.id)).text(),
        })),
      ),
    [logIds],
  );

  if (logArtifacts.length === 0) {
    return (
      <EmptyState
        title="No logs"
        description="This job has not produced any log output yet."
      />
    );
  }

  if (logQuery.loading && !logQuery.data) {
    return <LoadingState label="Loading logs…" />;
  }

  if (logQuery.error) {
    return (
      <ErrorState message={logQuery.error.message} onRetry={logQuery.reload} />
    );
  }

  return (
    <>
      {logQuery.data?.map(({ artifact, content }) => (
        <div className="job-log" key={artifact.id}>
          <h3 className="job-log__title">{artifact.filename}</h3>
          <pre className="job-log__content">{content}</pre>
        </div>
      ))}
    </>
  );
}

/** Lists a job's VCD artifacts and renders the selected waveform inline. */
export function JobWaveforms({ artifacts }: { artifacts: JobArtifact[] }) {
  const vcdArtifacts = artifacts.filter((artifact) => artifact.kind === "VCD");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [waveform, setWaveform] = useState<Waveform | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);

  const selected = vcdArtifacts.find((artifact) => artifact.id === selectedId);

  if (vcdArtifacts.length === 0) {
    return (
      <EmptyState
        title="No waveforms"
        description="This job has not produced any VCD files."
      />
    );
  }

  async function handleView(artifact: JobArtifact) {
    setSelectedId(artifact.id);
    setWaveform(null);
    setError(null);
    setLoading(true);

    try {
      setWaveform(await getWaveform(artifact.id));
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : "Failed to load waveform",
      );
    } finally {
      setLoading(false);
    }
  }

  async function handleDownload(artifact: JobArtifact) {
    setError(null);
    setDownloadingId(artifact.id);

    try {
      const blob = await downloadArtifact(artifact.id);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = artifact.filename;
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Download failed");
    } finally {
      setDownloadingId(null);
    }
  }

  return (
    <>
      <ul className="waveform-list">
        {vcdArtifacts.map((artifact) => {
          const loadingThis = loading && selectedId === artifact.id;

          return (
            <li className="waveform-list__item" key={artifact.id}>
              <span className="waveform-list__name">{artifact.filename}</span>
              <div className="waveform-list__actions">
                <button
                  className="button button--ghost button--small"
                  type="button"
                  onClick={() => void handleView(artifact)}
                  aria-pressed={selectedId === artifact.id}
                  aria-label={`View waveform ${artifact.filename}`}
                  disabled={loadingThis}
                >
                  {loadingThis ? "Loading…" : "View waveform"}
                </button>
                <button
                  className="button button--ghost button--small"
                  type="button"
                  onClick={() => void handleDownload(artifact)}
                  aria-label={`Download waveform ${artifact.filename}`}
                  disabled={downloadingId === artifact.id}
                >
                  {downloadingId === artifact.id ? "Downloading…" : "Download VCD"}
                </button>
              </div>
            </li>
          );
        })}
      </ul>
      {error && <Banner tone="error">{error}</Banner>}
      {loading && <LoadingState label="Loading waveform…" />}
      {waveform && selected && (
        <WaveformViewer
          key={selected.id}
          waveform={waveform}
          onDownloadVcd={() => void handleDownload(selected)}
        />
      )}
    </>
  );
}

/** Renders a job's synthesized schematic when it produced one. */
export function JobSchematic({ artifacts }: { artifacts: JobArtifact[] }) {
  const schematic = artifacts.find(
    (artifact) => artifact.kind === "SCHEMATIC",
  );

  return schematic ? <SchematicView artifact={schematic} /> : null;
}
