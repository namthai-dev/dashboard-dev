import { useRef, useState, type FormEvent } from "react";

import { formatBytes } from "../lib/format";
import { uploadArtifact } from "../services/rtl";
import { Banner } from "./Banner";

interface ArtifactUploadProps {
  revisionId: string;
  onUploaded: () => void;
}

export function ArtifactUpload({
  revisionId,
  onUploaded,
}: ArtifactUploadProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) {
      return;
    }

    setError(null);
    setSuccess(null);
    setUploading(true);

    try {
      await uploadArtifact(revisionId, file);
      setSuccess(`Uploaded ${file.name}.`);
      setFile(null);
      if (inputRef.current) {
        inputRef.current.value = "";
      }
      onUploaded();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  }

  return (
    <form className="artifact-upload" onSubmit={handleSubmit}>
      <div className="artifact-upload__row">
        <input
          ref={inputRef}
          type="file"
          aria-label="Artifact file"
          onChange={(event) => {
            setFile(event.target.files?.[0] ?? null);
            setError(null);
            setSuccess(null);
          }}
        />
        <span className="artifact-upload__selection">
          {file ? (
            <>
              <strong>{file.name}</strong> · {formatBytes(file.size)}
            </>
          ) : (
            "No file selected"
          )}
        </span>
      </div>
      <div>
        <button
          className="button button--primary button--small"
          type="submit"
          disabled={!file || uploading}
        >
          {uploading ? "Uploading…" : "Upload artifact"}
        </button>
      </div>
      {success && (
        <p
          className="artifact-upload__success"
          role="status"
          aria-live="polite"
        >
          {success}
        </p>
      )}
      {error && <Banner tone="error">{error}</Banner>}
    </form>
  );
}
