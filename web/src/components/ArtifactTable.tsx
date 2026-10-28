import { useState } from "react";

import { Banner } from "./Banner";
import { formatBytes } from "../lib/format";
import { downloadArtifact } from "../services/jobs";
import type { JobArtifact } from "../types";

const KIND_LABELS: Record<JobArtifact["kind"], string> = {
  LOG: "Log",
  VCD: "Waveform",
  NETLIST: "Netlist",
  SCHEMATIC: "Schematic",
};

export function ArtifactTable({ artifacts }: { artifacts: JobArtifact[] }) {
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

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
      {error && <Banner tone="error">{error}</Banner>}
      <div className="table-wrap">
        <table className="data-table artifact-table">
          <thead>
            <tr>
              <th scope="col">Kind</th>
              <th scope="col">Filename</th>
              <th scope="col">Size</th>
              <th scope="col">
                <span className="visually-hidden">Download</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {artifacts.map((artifact) => (
              <tr key={artifact.id}>
                <td>{KIND_LABELS[artifact.kind]}</td>
                <td>
                  <span className="artifact-table__filename">
                    {artifact.filename}
                  </span>
                </td>
                <td>{formatBytes(artifact.size_bytes)}</td>
                <td className="table__actions">
                  <button
                    className="button button--ghost button--small"
                    type="button"
                    onClick={() => handleDownload(artifact)}
                    disabled={downloadingId === artifact.id}
                    aria-label={`Download ${artifact.filename}`}
                  >
                    {downloadingId === artifact.id ? "Downloading…" : "Download"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
