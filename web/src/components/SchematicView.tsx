import { useEffect, useState } from "react";

import { ErrorState } from "./ErrorState";
import { LoadingState } from "./LoadingState";
import { downloadArtifact } from "../services/jobs";
import type { JobArtifact } from "../types";

export function SchematicView({ artifact }: { artifact: JobArtifact }) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    let objectUrl: string | null = null;

    setUrl(null);
    setError(null);

    downloadArtifact(artifact.id)
      .then((blob) => {
        if (!active) {
          return;
        }
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      })
      .catch((cause: unknown) => {
        if (!active) {
          return;
        }
        setError(
          cause instanceof Error ? cause.message : "Failed to load schematic",
        );
      });

    return () => {
      active = false;
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl);
      }
    };
  }, [artifact.id, attempt]);

  if (error) {
    return (
      <ErrorState message={error} onRetry={() => setAttempt((value) => value + 1)} />
    );
  }

  if (!url) {
    return <LoadingState label="Loading schematic…" />;
  }

  return (
    <div className="schematic-view">
      <img
        className="schematic-view__image"
        src={url}
        alt={`Schematic for ${artifact.filename}`}
      />
      <a
        className="button button--ghost button--small schematic-view__download"
        href={url}
        download={artifact.filename}
      >
        Download schematic
      </a>
    </div>
  );
}
