import { useState } from "react";

import { Banner } from "./Banner";
import { formatBytes } from "../lib/format";
import { downloadStaArtifact } from "../services/sta";
import type { DeliverableEvidence } from "../types";

interface StaResultEvidenceProps {
  evidence: DeliverableEvidence;
}

/** Renders a published STA result's timing metrics and reports. */
export function StaResultEvidence({ evidence }: StaResultEvidenceProps) {
  const metrics =
    evidence.metrics && "violating_paths" in evidence.metrics
      ? evidence.metrics
      : null;
  const artifacts = evidence.artifacts ?? [];
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleDownload(artifactId: string, filename: string) {
    setError(null);
    setDownloadingId(artifactId);
    try {
      const blob = await downloadStaArtifact(artifactId);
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
    <section className="panel" aria-labelledby="sta-evidence-title">
      <h2 className="panel__title" id="sta-evidence-title">
        Timing results
      </h2>

      {error && <Banner tone="error">{error}</Banner>}

      {metrics ? (
        <dl className="meta-list">
          <div className="meta-list__item">
            <dt>Corner</dt>
            <dd className="meta-list__mono">
              {evidence.run?.corner ?? "—"}
            </dd>
          </div>
          <div className="meta-list__item">
            <dt>WNS</dt>
            <dd>{metrics.wns ?? "—"}</dd>
          </div>
          <div className="meta-list__item">
            <dt>TNS</dt>
            <dd>{metrics.tns ?? "—"}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Violating paths</dt>
            <dd>{metrics.violating_paths ?? "—"}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Clock period</dt>
            <dd>{metrics.clock_period ?? "—"}</dd>
          </div>
        </dl>
      ) : (
        <p className="panel__note">No timing metrics recorded.</p>
      )}

      <h3 className="panel__subtitle">Reports</h3>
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
