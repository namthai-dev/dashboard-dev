import type {
  CreateWorkspaceFileInput,
  CreateWorkspaceInput,
  CreateWorkspaceRevisionInput,
  UpdateWorkspaceFileInput,
  UpdateWorkspaceInput,
  Workspace,
  WorkspaceDetail,
  WorkspaceFile,
  WorkspaceFileDetail,
  WorkspaceRevision,
  WorkspaceRevisionDetail,
} from "../types";
import { request, requestBlob } from "./http";

export function listWorkspaces(projectId: string): Promise<Workspace[]> {
  return request<Workspace[]>(`/projects/${projectId}/workspaces`);
}

export function createWorkspace(
  projectId: string,
  input: CreateWorkspaceInput,
): Promise<Workspace> {
  return request<Workspace>(`/projects/${projectId}/workspaces`, {
    method: "POST",
    json: input,
  });
}

export function getWorkspace(workspaceId: string): Promise<WorkspaceDetail> {
  return request<WorkspaceDetail>(`/workspaces/${workspaceId}`);
}

export function updateWorkspace(
  workspaceId: string,
  input: UpdateWorkspaceInput,
): Promise<WorkspaceDetail> {
  return request<WorkspaceDetail>(`/workspaces/${workspaceId}`, {
    method: "PATCH",
    json: input,
  });
}

export function listFiles(workspaceId: string): Promise<WorkspaceFile[]> {
  return request<WorkspaceFile[]>(`/workspaces/${workspaceId}/files`);
}

export function getFile(
  workspaceId: string,
  fileId: string,
): Promise<WorkspaceFileDetail> {
  return request<WorkspaceFileDetail>(
    `/workspaces/${workspaceId}/files/${fileId}`,
  );
}

export function createFile(
  workspaceId: string,
  input: CreateWorkspaceFileInput,
): Promise<WorkspaceFileDetail> {
  return request<WorkspaceFileDetail>(`/workspaces/${workspaceId}/files`, {
    method: "POST",
    json: input,
  });
}

export function updateFile(
  workspaceId: string,
  fileId: string,
  input: UpdateWorkspaceFileInput,
): Promise<WorkspaceFileDetail> {
  return request<WorkspaceFileDetail>(
    `/workspaces/${workspaceId}/files/${fileId}`,
    { method: "PATCH", json: input },
  );
}

export function deleteFile(
  workspaceId: string,
  fileId: string,
): Promise<void> {
  return request<void>(`/workspaces/${workspaceId}/files/${fileId}`, {
    method: "DELETE",
  });
}

export function listRevisions(
  workspaceId: string,
): Promise<WorkspaceRevision[]> {
  return request<WorkspaceRevision[]>(
    `/workspaces/${workspaceId}/revisions`,
  );
}

export function createRevision(
  workspaceId: string,
  input: CreateWorkspaceRevisionInput,
): Promise<WorkspaceRevisionDetail> {
  return request<WorkspaceRevisionDetail>(
    `/workspaces/${workspaceId}/revisions`,
    { method: "POST", json: input },
  );
}

export function getRevision(
  workspaceId: string,
  revisionId: string,
): Promise<WorkspaceRevisionDetail> {
  return request<WorkspaceRevisionDetail>(
    `/workspaces/${workspaceId}/revisions/${revisionId}`,
  );
}

export function downloadRevisionZip(
  workspaceId: string,
  revisionId: string,
): Promise<Blob> {
  return requestBlob(
    `/workspaces/${workspaceId}/revisions/${revisionId}/download`,
  );
}

export function downloadWorkspaceZip(workspaceId: string): Promise<Blob> {
  return requestBlob(`/workspaces/${workspaceId}/download`);
}
