import type {
  CreateHandoffInput,
  Handoff,
  HandoffDetail,
  HandoffStatus,
} from "../types";
import { request } from "./http";

export type HandoffBox = "inbox" | "sent" | "all";

export interface HandoffListFilters {
  box?: HandoffBox;
  status?: HandoffStatus | null;
  revisionId?: string | null;
}

function optionalComment(comment?: string | null) {
  return comment ? { comment } : undefined;
}

export function listHandoffs({
  box,
  status,
  revisionId,
}: HandoffListFilters = {}): Promise<Handoff[]> {
  const params = new URLSearchParams();
  if (box) {
    params.set("box", box);
  }
  if (status) {
    params.set("status", status);
  }
  if (revisionId) {
    params.set("revision_id", revisionId);
  }

  const query = params.toString();

  return request<Handoff[]>(`/handoffs${query ? `?${query}` : ""}`);
}

export function createHandoff(
  input: CreateHandoffInput,
): Promise<HandoffDetail> {
  return request<HandoffDetail>("/handoffs", { method: "POST", json: input });
}

export function getHandoff(handoffId: string): Promise<HandoffDetail> {
  return request<HandoffDetail>(`/handoffs/${handoffId}`);
}

export function submitHandoff(
  handoffId: string,
  comment?: string | null,
): Promise<HandoffDetail> {
  return request<HandoffDetail>(`/handoffs/${handoffId}/submit`, {
    method: "POST",
    json: optionalComment(comment),
  });
}

export function acceptHandoff(
  handoffId: string,
  comment?: string | null,
): Promise<HandoffDetail> {
  return request<HandoffDetail>(`/handoffs/${handoffId}/accept`, {
    method: "POST",
    json: optionalComment(comment),
  });
}

export function rejectHandoff(
  handoffId: string,
  comment: string,
): Promise<HandoffDetail> {
  return request<HandoffDetail>(`/handoffs/${handoffId}/reject`, {
    method: "POST",
    json: { comment },
  });
}

export function cancelHandoff(
  handoffId: string,
  comment?: string | null,
): Promise<HandoffDetail> {
  return request<HandoffDetail>(`/handoffs/${handoffId}/cancel`, {
    method: "POST",
    json: optionalComment(comment),
  });
}
