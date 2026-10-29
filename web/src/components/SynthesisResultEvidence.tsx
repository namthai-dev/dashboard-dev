import { useState } from "react";

import { Banner } from "./Banner";
import { formatBytes } from "../lib/format";
import { downloadSynthesisArtifact } from "../services/synthesis";
import type { DeliverableEvidence } from "../types";

interface SynthesisResultEvidenceProps {
  evidence: DeliverableEvidence;
}

/** Renders a published synthesis result's metrics and artifacts. */
export function SynthesisResultEvidence({
  evidence,
}: SynthesisResultEvidenceProps) {
  const artifacts = evidence.artifacts ?? [];
  const metrics =
    evidence.metrics && "cells" in evidence.metrics
      ? evidence.metrics
      : null;
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleDownload(artifactId: string, filename: string) {
    setError(null);
    setDownloadingId(artifactId);
    try {
      const blob = await downloadSynthesisArtifact(artifactId);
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
    <section className="panel" aria-labelledby="synthesis-evidence-title">
      <h2 className="panel__title" id="synthesis-evidence-title">
        Synthesis results
      </h2>

      {error && <Banner tone="error">{error}</Banner>}

      {metrics ? (
        <dl className="meta-list">
          <div className="meta-list__item">
            <dt>Cells</dt>
            <dd>{metrics.cells ?? "—"}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Wires</dt>
            <dd>{metrics.wires ?? "—"}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Area</dt>
            <dd>{metrics.area ?? "—"}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Warnings</dt>
            <dd>{metrics.warnings}</dd>
          </div>
        </dl>
      ) : (
        <p className="panel__note">No metrics recorded.</p>
      )}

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
