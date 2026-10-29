import { useEffect, useState } from "react";

import { Banner } from "./Banner";
import { ErrorState } from "./ErrorState";
import { LoadingState } from "./LoadingState";
import { WaveformViewer } from "./WaveformViewer";
import { formatBytes } from "../lib/format";
import {
  downloadRelease,
  downloadReleaseArtifact,
  getReleaseWaveform,
} from "../services/workspaces";
import type {
  DeliverableEvidence,
  DeliverableEvidenceArtifact,
  Waveform,
} from "../types";

interface ArtifactPreviewProps {
  releaseId: string;
  artifact: DeliverableEvidenceArtifact;
}

function ArtifactPreview({ releaseId, artifact }: ArtifactPreviewProps) {
  const [text, setText] = useState<string | null>(null);
  const [waveform, setWaveform] = useState<Waveform | null>(null);
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    let objectUrl: string | null = null;
    setText(null);
    setWaveform(null);
    setImageUrl(null);
    setError(null);

    async function load() {
      if (artifact.kind === "VCD") {
        const parsed = await getReleaseWaveform(releaseId, artifact.artifact_id);
        if (active) {
          setWaveform(parsed);
        }
        return;
      }

      const blob = await downloadReleaseArtifact(
        releaseId,
        artifact.artifact_id,
      );
      if (!active) {
        return;
      }
      if (artifact.kind === "SCHEMATIC") {
        objectUrl = URL.createObjectURL(blob);
        setImageUrl(objectUrl);
      } else {
        setText(await blob.text());
      }
    }

    load().catch((cause: unknown) => {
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
  }, [artifact.artifact_id, artifact.kind, releaseId]);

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
  if (waveform) {
    return <WaveformViewer waveform={waveform} />;
  }
  if (text !== null) {
    return <pre className="job-log__content">{text}</pre>;
  }
  return <LoadingState label="Loading artifact…" />;
}

interface ReleaseEvidenceProps {
  releaseId: string;
  evidence: DeliverableEvidence;
}

/** Renders a published HDL release's jobs, artifacts, and bundle. */
export function ReleaseEvidence({ releaseId, evidence }: ReleaseEvidenceProps) {
  const jobs = evidence.jobs ?? [];
  const artifacts = evidence.artifacts ?? [];
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const selected = artifacts.find(
    (artifact) => artifact.artifact_id === selectedId,
  );

  async function handleDownloadBundle() {
    setError(null);
    setDownloading(true);
    try {
      const blob = await downloadRelease(releaseId);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `deliverable-${releaseId}.zip`;
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Download failed");
    } finally {
      setDownloading(false);
    }
  }

  return (
    <section className="panel" aria-labelledby="release-evidence-title">
      <div className="side-panel__header">
        <h2 className="panel__title" id="release-evidence-title">
          Release evidence
        </h2>
        <button
          className="button button--ghost button--small"
          type="button"
          onClick={() => void handleDownloadBundle()}
          disabled={downloading}
        >
          {downloading ? "Preparing…" : "Download bundle"}
        </button>
      </div>

      {error && <Banner tone="error">{error}</Banner>}

      {evidence.policy && (
        <p className="panel__note">
          Required jobs:{" "}
          {evidence.policy.required_job_types?.join(", ") || "none"}
        </p>
      )}

      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">Job</th>
              <th scope="col">Tool</th>
              <th scope="col">Exit code</th>
            </tr>
          </thead>
          <tbody>
            {jobs.map((job) => (
              <tr key={job.job_id}>
                <td>{job.job_type}</td>
                <td>
                  {job.tool_name}
                  {job.tool_version ? ` ${job.tool_version}` : ""}
                </td>
                <td>{job.exit_code ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h3 className="panel__subtitle">Artifacts</h3>
      <ul className="waveform-list">
        {artifacts.map((artifact) => (
          <li className="waveform-list__item" key={artifact.artifact_id}>
            <span className="waveform-list__name">
              {artifact.kind} · {artifact.filename} ·{" "}
              {formatBytes(artifact.size_bytes)}
            </span>
            <div className="waveform-list__actions">
              <button
                className="button button--ghost button--small"
                type="button"
                onClick={() => setSelectedId(artifact.artifact_id)}
                aria-pressed={selectedId === artifact.artifact_id}
              >
                View
              </button>
            </div>
          </li>
        ))}
      </ul>

      {selected && (
        <ArtifactPreview
          key={selected.artifact_id}
          releaseId={releaseId}
          artifact={selected}
        />
      )}
    </section>
  );
}
