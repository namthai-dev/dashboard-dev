import type {
  CreateStaRunInput,
  DeliverableEnvelope,
  StaArtifact,
  StaRun,
} from "../types";
import { request, requestBlob } from "./http";

export function createStaRun(input: CreateStaRunInput): Promise<StaRun> {
  return request<StaRun>("/sta/runs", { method: "POST", json: input });
}

export function listStaRuns(projectId: string): Promise<StaRun[]> {
  return request<StaRun[]>(`/sta/runs?project_id=${projectId}`);
}

export function getStaRun(runId: string): Promise<StaRun> {
  return request<StaRun>(`/sta/runs/${runId}`);
}

export function cancelStaRun(runId: string): Promise<StaRun> {
  return request<StaRun>(`/sta/runs/${runId}/cancel`, { method: "POST" });
}

export function prepareStaRun(
  runId: string,
  deliverable: Partial<DeliverableEnvelope>,
): Promise<StaRun> {
  return request<StaRun>(`/sta/runs/${runId}/prepare`, {
    method: "POST",
    json: { deliverable },
  });
}

export function publishStaRun(runId: string): Promise<DeliverableEnvelope> {
  return request<DeliverableEnvelope>(`/sta/runs/${runId}/publish`, {
    method: "POST",
  });
}

export function listStaArtifacts(runId: string): Promise<StaArtifact[]> {
  return request<StaArtifact[]>(`/sta/runs/${runId}/artifacts`);
}

export function downloadStaArtifact(artifactId: string): Promise<Blob> {
  return requestBlob(`/sta/run-artifacts/${artifactId}/download`);
}
