import type {
  CreateJobInput,
  Job,
  JobDetail,
  JobStatus,
  JobType,
  Waveform,
} from "../types";
import { request, requestBlob } from "./http";

export interface JobListFilters {
  job_type?: JobType;
  status?: JobStatus;
  revision_id?: string;
}

export function listJobs(
  workspaceId: string,
  filters: JobListFilters = {},
): Promise<Job[]> {
  const params = new URLSearchParams();
  if (filters.job_type) {
    params.set("job_type", filters.job_type);
  }
  if (filters.status) {
    params.set("status", filters.status);
  }
  if (filters.revision_id) {
    params.set("revision_id", filters.revision_id);
  }

  const query = params.toString();

  return request<Job[]>(
    `/workspaces/${workspaceId}/jobs${query ? `?${query}` : ""}`,
  );
}

export function createJob(
  workspaceId: string,
  input: CreateJobInput,
): Promise<Job> {
  return request<Job>(`/workspaces/${workspaceId}/jobs`, {
    method: "POST",
    json: input,
  });
}

export function getJob(jobId: string): Promise<JobDetail> {
  return request<JobDetail>(`/jobs/${jobId}`);
}

export function cancelJob(jobId: string): Promise<Job> {
  return request<Job>(`/jobs/${jobId}/cancel`, { method: "POST" });
}

export function downloadArtifact(artifactId: string): Promise<Blob> {
  return requestBlob(`/job-artifacts/${artifactId}/download`);
}

export function getWaveform(artifactId: string): Promise<Waveform> {
  return request<Waveform>(`/job-artifacts/${artifactId}/waveform`);
}
