import type {
  CreateDvRunInput,
  DeliverableEnvelope,
  DvPrepareResult,
  DvRun,
  DvTest,
  Waveform,
} from "../types";
import { request, requestBlob } from "./http";
export function listDvRuns(projectId: string): Promise<DvRun[]> {
  return request<DvRun[]>(`/dv/runs?project_id=${projectId}`);
}

export function createDvRun(input: CreateDvRunInput): Promise<DvRun> {
  return request<DvRun>("/dv/runs", { method: "POST", json: input });
}

export function getDvRun(runId: string): Promise<DvRun> {
  return request<DvRun>(`/dv/runs/${runId}`);
}

export function cancelDvRun(runId: string): Promise<DvRun> {
  return request<DvRun>(`/dv/runs/${runId}/cancel`, { method: "POST" });
}

export function prepareDvRun(
  runId: string,
  deliverable: Partial<DeliverableEnvelope>,
): Promise<DvPrepareResult> {
  return request<DvPrepareResult>(`/dv/runs/${runId}/prepare`, {
    method: "POST",
    json: { deliverable },
  });
}

export function listDvTests(runId: string): Promise<DvTest[]> {
  return request<DvTest[]>(`/dv/runs/${runId}/tests`);
}

export function downloadDvArtifact(artifactId: string): Promise<Blob> {
  return requestBlob(`/dv/run-artifacts/${artifactId}/download`);
}

export function getDvWaveform(artifactId: string): Promise<Waveform> {
  return request<Waveform>(`/dv/run-artifacts/${artifactId}/waveform`);
}

export function publishDvRun(runId: string): Promise<DeliverableEnvelope> {
  return request<DeliverableEnvelope>(`/dv/runs/${runId}/publish`, {
    method: "POST",
  });
}

export function getDvRelease(runId: string): Promise<DeliverableEnvelope> {
  return request<DeliverableEnvelope>(`/dv/runs/${runId}/release`);
}
