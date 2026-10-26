import type { CreateModuleInput, Module, ModuleSummary } from "../types";
import { request } from "./http";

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
