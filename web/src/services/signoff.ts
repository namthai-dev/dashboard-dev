import type {
  DeliverableEnvelope,
  SignoffChecklist,
  UpdateSignoffItemInput,
} from "../types";
import { request } from "./http";

export function getSignoff(projectId: string): Promise<SignoffChecklist> {
  return request<SignoffChecklist>(`/projects/${projectId}/signoff`);
}

export function createSignoff(projectId: string): Promise<SignoffChecklist> {
  return request<SignoffChecklist>(`/projects/${projectId}/signoff`, {
    method: "POST",
  });
}

export function updateSignoffItem(
  projectId: string,
  itemId: string,
  input: UpdateSignoffItemInput,
): Promise<SignoffChecklist> {
  return request<SignoffChecklist>(
    `/projects/${projectId}/signoff/items/${itemId}`,
    { method: "PATCH", json: input },
  );
}

export function approveTapeout(
  projectId: string,
  deliverable: Partial<DeliverableEnvelope>,
): Promise<SignoffChecklist> {
  return request<SignoffChecklist>(
    `/projects/${projectId}/signoff/approve`,
    { method: "POST", json: { deliverable } },
  );
}
