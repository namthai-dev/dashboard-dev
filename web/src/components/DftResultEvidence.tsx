import { useState } from "react";

import { Banner } from "./Banner";
import { formatBytes } from "../lib/format";
import { downloadDftArtifact } from "../services/dft";
import type { DeliverableEvidence } from "../types";

interface DftResultEvidenceProps {
  evidence: DeliverableEvidence;
}

/** Renders a published DFT result's summary and evidence artifacts. */
export function DftResultEvidence({ evidence }: DftResultEvidenceProps) {
  const artifacts = evidence.artifacts ?? [];
  const summary = evidence.summary;
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleDownload(artifactId: string, filename: string) {
    setError(null);
    setDownloadingId(artifactId);
    try {
      const blob = await downloadDftArtifact(artifactId);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename;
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
    <section className="panel" aria-labelledby="dft-evidence-title">
      <h2 className="panel__title" id="dft-evidence-title">
        DFT results
      </h2>

      {error && <Banner tone="error">{error}</Banner>}

      {summary ? (
        <dl className="meta-list">
          <div className="meta-list__item">
            <dt>Scan chains</dt>
            <dd>{summary.scan_chains ?? "—"}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Coverage</dt>
            <dd>{summary.coverage ?? "—"}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Patterns</dt>
            <dd>{summary.patterns ?? "—"}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Tool</dt>
            <dd>{summary.tool ?? "—"}</dd>
          </div>
        </dl>
      ) : (
        <p className="panel__note">No summary recorded.</p>
      )}

      <h3 className="panel__subtitle">Evidence</h3>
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
                onClick={() =>
                  void handleDownload(artifact.artifact_id, artifact.filename)
                }
                disabled={downloadingId === artifact.artifact_id}
              >
                {downloadingId === artifact.artifact_id
                  ? "Downloading…"
                  : "Download"}
              </button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
