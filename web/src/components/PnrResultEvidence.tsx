import { useState } from "react";

import { Banner } from "./Banner";
import { formatBytes } from "../lib/format";
import { downloadPnrArtifact } from "../services/pnr";
import type { DeliverableEvidence } from "../types";

interface PnrResultEvidenceProps {
  evidence: DeliverableEvidence;
}

/** Renders a published PnR result's physical metrics and artifacts. */
export function PnrResultEvidence({ evidence }: PnrResultEvidenceProps) {
  const metrics =
    evidence.metrics && "die_area" in evidence.metrics
      ? evidence.metrics
      : null;
  const artifacts = evidence.artifacts ?? [];
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleDownload(artifactId: string, filename: string) {
    setError(null);
    setDownloadingId(artifactId);
    try {
      const blob = await downloadPnrArtifact(artifactId);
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
    <section className="panel" aria-labelledby="pnr-evidence-title">
      <h2 className="panel__title" id="pnr-evidence-title">
        Physical results
      </h2>

      {error && <Banner tone="error">{error}</Banner>}

      {metrics ? (
        <dl className="meta-list">
          <div className="meta-list__item">
            <dt>Die area</dt>
            <dd>{metrics.die_area ?? "—"}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Utilization</dt>
            <dd>
              {metrics.utilization != null
                ? `${metrics.utilization}%`
                : "—"}
            </dd>
          </div>
          <div className="meta-list__item">
            <dt>DRC violations</dt>
            <dd>{metrics.drc_violations ?? "—"}</dd>
          </div>
          <div className="meta-list__item">
            <dt>WNS</dt>
            <dd>{metrics.wns ?? "—"}</dd>
          </div>
        </dl>
      ) : (
        <p className="panel__note">No physical metrics recorded.</p>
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
