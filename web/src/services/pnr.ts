import type {
  CreatePnrRunInput,
  DeliverableEnvelope,
  PnrArtifact,
  PnrRun,
} from "../types";
import { request, requestBlob } from "./http";

export function createPnrRun(input: CreatePnrRunInput): Promise<PnrRun> {
  return request<PnrRun>("/pnr/runs", { method: "POST", json: input });
}

export function listPnrRuns(projectId: string): Promise<PnrRun[]> {
  return request<PnrRun[]>(`/pnr/runs?project_id=${projectId}`);
}

export function getPnrRun(runId: string): Promise<PnrRun> {
  return request<PnrRun>(`/pnr/runs/${runId}`);
}

export function cancelPnrRun(runId: string): Promise<PnrRun> {
  return request<PnrRun>(`/pnr/runs/${runId}/cancel`, { method: "POST" });
}

export function preparePnrRun(
  runId: string,
  deliverable: Partial<DeliverableEnvelope>,
): Promise<PnrRun> {
  return request<PnrRun>(`/pnr/runs/${runId}/prepare`, {
    method: "POST",
    json: { deliverable },
  });
}

export function publishPnrRun(runId: string): Promise<DeliverableEnvelope> {
  return request<DeliverableEnvelope>(`/pnr/runs/${runId}/publish`, {
    method: "POST",
  });
}

export function listPnrArtifacts(runId: string): Promise<PnrArtifact[]> {
  return request<PnrArtifact[]>(`/pnr/runs/${runId}/artifacts`);
}

export function downloadPnrArtifact(artifactId: string): Promise<Blob> {
  return requestBlob(`/pnr/run-artifacts/${artifactId}/download`);
}
