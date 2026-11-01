import { render, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { listHandoffs } from "../services/handoffs";
import { getJob, listJobs } from "../services/jobs";
import { getProject } from "../services/projects";
import { getRevision, listArtifacts } from "../services/rtl";
import { getUsers } from "../services/users";
import {
  getRevision as getWorkspaceRevision,
  getWorkspace,
} from "../services/workspaces";
import { BreadcrumbProvider } from "../stores/breadcrumbs";
import type {
  Artifact,
  JobDetail,
  Project,
  RevisionDetail,
  WorkspaceDetail,
  WorkspaceRevisionDetail,
} from "../types";
import { JobPage } from "./JobPage";
import { RevisionDetailPage } from "./RevisionDetailPage";
import { RevisionPage } from "./RevisionPage";

vi.mock("../services/jobs", () => ({
  cancelJob: vi.fn(),
  createJob: vi.fn(),
  getJob: vi.fn(),
  listJobs: vi.fn(),
}));
vi.mock("../services/projects", () => ({
  getProject: vi.fn(),
}));
vi.mock("../services/workspaces", () => ({
  downloadRevisionZip: vi.fn(),
  getRevision: vi.fn(),
  getWorkspace: vi.fn(),
}));
vi.mock("../services/rtl", () => ({
  downloadArtifact: vi.fn(),
  getRevision: vi.fn(),
  listArtifacts: vi.fn(),
  sealRevision: vi.fn(),
}));
vi.mock("../services/handoffs", () => ({
  listHandoffs: vi.fn(),
}));
vi.mock("../services/users", () => ({
  getUsers: vi.fn(),
}));
vi.mock("../stores/auth", () => ({
  useAuth: () => ({ user: { id: "user-1", email: "user@example.com" } }),
}));

const PROJECT: Project = {
  id: "project-1",
  name: "Counter SoC",
  description: null,
  created_by_user_id: "user-1",
  created_at: "2026-01-01T00:00:00Z",
};

const WORKSPACE: WorkspaceDetail = {
  id: "workspace-1",
  project_id: PROJECT.id,
  name: "counter",
  description: null,
  top_module: "counter",
  simulation_top_module: "counter_tb",
  created_by_user_id: "user-1",
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
  file_count: 2,
  revision_count: 1,
  latest_revision: null,
};

const WORKSPACE_REVISION: WorkspaceRevisionDetail = {
  id: "workspace-revision-1",
  workspace_id: WORKSPACE.id,
  sequence: 3,
  message: "Add counter",
  top_module: "counter",
  simulation_top_module: "counter_tb",
  file_count: 2,
  created_by_user_id: "user-1",
  created_at: "2026-01-01T00:00:00Z",
  files: [],
};

const REVISION: RevisionDetail = {
  id: "revision-1",
  module_id: "module-1",
  module_name: "counter",
  module_owner_user_id: "user-1",
  project_id: PROJECT.id,
  commit_id: "abc123",
  branch: "main",
  status: "OPEN",
  created_by_user_id: "user-1",
  created_at: "2026-01-01T00:00:00Z",
  sealed_at: null,
  artifact_count: 0,
  source_files: [],
  notes: null,
  sealed_by_user_id: null,
};

const JOB: JobDetail = {
  id: "job-1",
  workspace_id: WORKSPACE.id,
  revision_id: WORKSPACE_REVISION.id,
  revision_sequence: WORKSPACE_REVISION.sequence,
  job_type: "COMPILE",
  status: "SUCCEEDED",
  tool_name: "iverilog",
  tool_version: "12.0",
  command: "iverilog rtl/counter.v",
  top_module: "counter",
  exit_code: 0,
  error_message: null,
  created_at: "2026-01-01T00:00:00Z",
  started_at: "2026-01-01T00:00:01Z",
  finished_at: "2026-01-01T00:00:02Z",
  artifacts: [] satisfies Artifact[],
};

function renderPage(path: string, pattern: string, element: ReactElement) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <BreadcrumbProvider>
        <Routes>
          <Route path={pattern} element={element} />
        </Routes>
      </BreadcrumbProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.mocked(getJob).mockResolvedValue(JOB);
  vi.mocked(getWorkspace).mockResolvedValue(WORKSPACE);
  vi.mocked(getWorkspaceRevision).mockResolvedValue(WORKSPACE_REVISION);
  vi.mocked(listJobs).mockResolvedValue([]);
  vi.mocked(getProject).mockResolvedValue(PROJECT);
  vi.mocked(getRevision).mockResolvedValue(REVISION);
  vi.mocked(listArtifacts).mockResolvedValue([]);
  vi.mocked(listHandoffs).mockResolvedValue([]);
  vi.mocked(getUsers).mockResolvedValue([]);
});

describe("pages calling useBreadcrumbs", () => {
  it("renders the job page after the job query resolves", async () => {
    renderPage("/jobs/job-1", "/jobs/:jobId", <JobPage />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "Compile job" }),
    ).toBeDefined();
  });

  it("renders the workspace revision page after the query resolves", async () => {
    renderPage(
      "/workspaces/workspace-1/revisions/workspace-revision-1",
      "/workspaces/:workspaceId/revisions/:revisionId",
      <RevisionPage />,
    );

    expect(
      await screen.findByRole("heading", { level: 1, name: "Revision #3" }),
    ).toBeDefined();
  });

  it("renders the RTL revision page after the query resolves", async () => {
    renderPage("/revisions/revision-1", "/revisions/:revisionId", <RevisionDetailPage />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "abc123" }),
    ).toBeDefined();
  });
});
