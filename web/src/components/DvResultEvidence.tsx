import { useState } from "react";

import { Banner } from "./Banner";
import { StatusBadge } from "./StatusBadge";
import { formatBytes } from "../lib/format";
import { downloadDvArtifact } from "../services/dv";
import type { DeliverableEvidence } from "../types";

interface DvResultEvidenceProps {
  evidence: DeliverableEvidence;
}

/** Renders a published DV result's per-test outcomes and artifacts. */
export function DvResultEvidence({ evidence }: DvResultEvidenceProps) {
  const tests = evidence.tests ?? [];
  const artifacts = evidence.artifacts ?? [];
  const counts = evidence.counts ?? {
    total: tests.length,
    passed: tests.filter((test) => test.status === "PASS").length,
    failed: tests.filter((test) => test.status === "FAIL").length,
  };
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleDownload(artifactId: string, filename: string) {
    setError(null);
    setDownloadingId(artifactId);
    try {
      const blob = await downloadDvArtifact(artifactId);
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
    <section className="panel" aria-labelledby="dv-evidence-title">
      <h2 className="panel__title" id="dv-evidence-title">
        Verification results
      </h2>
      <p className="panel__note">
        {counts.passed} of {counts.total} testcases passed.
      </p>

      {error && <Banner tone="error">{error}</Banner>}

      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">Testcase</th>
              <th scope="col">Top module</th>
              <th scope="col">Status</th>
              <th scope="col">Exit code</th>
            </tr>
          </thead>
          <tbody>
            {tests.map((test) => (
              <tr key={test.name}>
                <td>{test.name}</td>
                <td className="meta-list__mono">{test.top_module}</td>
                <td>
                  <StatusBadge status={test.status} />
                </td>
                <td>{test.exit_code ?? "—"}</td>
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
              {artifact.test ? `${artifact.test} · ` : ""}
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
