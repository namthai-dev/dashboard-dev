import type {
  Artifact,
  CreateModuleInput,
  CreateRevisionInput,
  Module,
  ModuleSummary,
  RevisionDetail,
  RevisionSummary,
  UpdateModuleInput,
} from "../types";
import { request, requestBlob } from "./http";

export function listModules(projectId: string): Promise<ModuleSummary[]> {
  return request<ModuleSummary[]>(`/projects/${projectId}/modules`);
}

export function createModule(
  projectId: string,
  input: CreateModuleInput,
): Promise<Module> {
  return request<Module>(`/projects/${projectId}/modules`, {
    method: "POST",
    json: input,
  });
}

export function getModule(moduleId: string): Promise<Module> {
  return request<Module>(`/modules/${moduleId}`);
}

export function updateModule(
  moduleId: string,
  input: UpdateModuleInput,
): Promise<Module> {
  return request<Module>(`/modules/${moduleId}`, {
    method: "PATCH",
    json: input,
  });
}

export function listRevisions(moduleId: string): Promise<RevisionSummary[]> {
  return request<RevisionSummary[]>(`/modules/${moduleId}/revisions`);
}

export function createRevision(
  moduleId: string,
  input: CreateRevisionInput,
): Promise<RevisionDetail> {
  return request<RevisionDetail>(`/modules/${moduleId}/revisions`, {
    method: "POST",
    json: input,
  });
}

export function getRevision(revisionId: string): Promise<RevisionDetail> {
  return request<RevisionDetail>(`/revisions/${revisionId}`);
}

export function getRevisions(ids: string[]): Promise<RevisionSummary[]> {
  if (ids.length === 0) {
    return Promise.resolve([]);
  }

  const params = new URLSearchParams();
  for (const id of ids) {
    params.append("ids", id);
  }

  return request<RevisionSummary[]>(`/revisions?${params.toString()}`);
}

export function sealRevision(revisionId: string): Promise<RevisionDetail> {
  return request<RevisionDetail>(`/revisions/${revisionId}/seal`, {
    method: "POST",
  });
}

export function listArtifacts(revisionId: string): Promise<Artifact[]> {
  return request<Artifact[]>(`/revisions/${revisionId}/artifacts`);
}

export function uploadArtifact(
  revisionId: string,
  file: File,
): Promise<Artifact> {
  const form = new FormData();
  form.append("file", file);

  return request<Artifact>(`/revisions/${revisionId}/artifacts`, {
    method: "POST",
    form,
  });
}

export async function downloadArtifact(
  artifactId: string,
  filename: string,
): Promise<void> {
  const blob = await requestBlob(`/artifacts/${artifactId}/download`);
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}
