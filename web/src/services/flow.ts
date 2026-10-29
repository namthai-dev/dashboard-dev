import type {
  FlowStageConfig,
  ProjectFlow,
  ProjectFlowStatus,
} from "../types";
import { request } from "./http";

export function getFlow(projectId: string): Promise<ProjectFlow> {
  return request<ProjectFlow>(`/projects/${projectId}/flow`);
}

export function putFlow(
  projectId: string,
  stages: FlowStageConfig[],
): Promise<ProjectFlow> {
  return request<ProjectFlow>(`/projects/${projectId}/flow`, {
    method: "PUT",
    json: { stages },
  });
}

export function getFlowStatus(projectId: string): Promise<ProjectFlowStatus> {
  return request<ProjectFlowStatus>(`/projects/${projectId}/flow/status`);
}
