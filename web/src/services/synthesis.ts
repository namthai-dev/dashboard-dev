import type {
  CreateSynthesisRunInput,
  DeliverableEnvelope,
  SynthesisArtifact,
  SynthesisRun,
} from "../types";
import { request, requestBlob } from "./http";

export function createSynthesisRun(
  input: CreateSynthesisRunInput,
): Promise<SynthesisRun> {
  return request<SynthesisRun>("/synthesis/runs", {
    method: "POST",
    json: input,
  });
}

export function listSynthesisRuns(projectId: string): Promise<SynthesisRun[]> {
  return request<SynthesisRun[]>(`/synthesis/runs?project_id=${projectId}`);
}

export function getSynthesisRun(runId: string): Promise<SynthesisRun> {
  return request<SynthesisRun>(`/synthesis/runs/${runId}`);
}

export function cancelSynthesisRun(runId: string): Promise<SynthesisRun> {
  return request<SynthesisRun>(`/synthesis/runs/${runId}/cancel`, {
    method: "POST",
  });
}

export function prepareSynthesisRun(
  runId: string,
  deliverable: Partial<DeliverableEnvelope>,
): Promise<{ run: SynthesisRun }> {
  return request<{ run: SynthesisRun }>(`/synthesis/runs/${runId}/prepare`, {
    method: "POST",
    json: { deliverable },
  });
}

export function publishSynthesisRun(
  runId: string,
): Promise<DeliverableEnvelope> {
  return request<DeliverableEnvelope>(`/synthesis/runs/${runId}/publish`, {
    method: "POST",
  });
}

export function downloadSynthesisArtifact(artifactId: string): Promise<Blob> {
  return requestBlob(`/synthesis/run-artifacts/${artifactId}/download`);
}

export function listSynthesisArtifacts(
  runId: string,
): Promise<SynthesisArtifact[]> {
  return request<SynthesisArtifact[]>(`/synthesis/runs/${runId}/artifacts`);
}
