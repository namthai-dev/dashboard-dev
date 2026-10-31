import { getAccessToken } from "../lib/sessionToken";
import type {
  CreateDftRunInput,
  DeliverableEnvelope,
  DftArtifact,
  DftArtifactKind,
  DftRun,
  UpdateDftRunInput,
} from "../types";
import { ApiError, request, requestBlob } from "./http";

export function createDftRun(input: CreateDftRunInput): Promise<DftRun> {
  return request<DftRun>("/dft/runs", { method: "POST", json: input });
}

export function listDftRuns(projectId: string): Promise<DftRun[]> {
  return request<DftRun[]>(`/dft/runs?project_id=${projectId}`);
}

export function getDftRun(runId: string): Promise<DftRun> {
  return request<DftRun>(`/dft/runs/${runId}`);
}

export function updateDftRun(
  runId: string,
  input: UpdateDftRunInput,
): Promise<DftRun> {
  return request<DftRun>(`/dft/runs/${runId}`, { method: "PATCH", json: input });
}

export function cancelDftRun(runId: string): Promise<DftRun> {
  return request<DftRun>(`/dft/runs/${runId}/cancel`, { method: "POST" });
}

export function prepareDftRun(
  runId: string,
  deliverable: Partial<DeliverableEnvelope>,
): Promise<DftRun> {
  return request<DftRun>(`/dft/runs/${runId}/prepare`, {
    method: "POST",
    json: { deliverable },
  });
}

export function publishDftRun(runId: string): Promise<DeliverableEnvelope> {
  return request<DeliverableEnvelope>(`/dft/runs/${runId}/publish`, {
    method: "POST",
  });
}

export function listDftArtifacts(runId: string): Promise<DftArtifact[]> {
  return request<DftArtifact[]>(`/dft/runs/${runId}/artifacts`);
}

export function downloadDftArtifact(artifactId: string): Promise<Blob> {
  return requestBlob(`/dft/artifacts/${artifactId}/download`);
}

/**
 * Uploads one evidence file, reporting progress from 0 to 100.
 *
 * Uses XMLHttpRequest because fetch has no upload-progress events.
 */
export function uploadDftArtifact(
  runId: string,
  kind: DftArtifactKind,
  file: File,
  onProgress: (percent: number) => void,
): Promise<DftArtifact> {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    form.append("kind", kind);
    form.append("file", file);

    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/api/v1/dft/runs/${runId}/artifacts`);
    const token = getAccessToken();
    if (token) {
      xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    }
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) {
        onProgress(Math.round((event.loaded / event.total) * 100));
      }
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(JSON.parse(xhr.responseText) as DftArtifact);
        return;
      }
      let detail = `Request failed with status ${xhr.status}`;
      try {
        const body = JSON.parse(xhr.responseText) as { detail?: unknown };
        if (typeof body.detail === "string") {
          detail = body.detail;
        }
      } catch {
        // Keep the status-based message for a non-JSON body.
      }
      reject(new ApiError(xhr.status, detail));
    };
    xhr.onerror = () =>
      reject(new ApiError(0, "Cannot reach the server. Check your connection."));
    xhr.send(form);
  });
}
