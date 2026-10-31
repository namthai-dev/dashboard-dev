import type {
  FlowStageConfig,
  ProjectFlow,
  ProjectFlowStatus,
  SignoffApproval,
  SignoffApprovalInput,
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

export function recordSignoffApproval(
  projectId: string,
  input: SignoffApprovalInput,
): Promise<SignoffApproval> {
  return request<SignoffApproval>(
    `/projects/${projectId}/flow/signoff-approval`,
    { method: "POST", json: input },
  );
}
