export interface Greeting {
  message: string;
}

export interface User {
  id: string;
  email: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface Project {
  id: string;
  name: string;
  description: string | null;
  created_by_user_id: string;
  created_at: string;
}

export type ModuleStatus = "ACTIVE" | "ARCHIVED";

export interface Module {
  id: string;
  project_id: string;
  name: string;
  description: string | null;
  owner_user_id: string;
  status: ModuleStatus;
  revision_count: number;
  created_at: string;
  updated_at: string;
}

export type ModuleSummary = Module;

export type RevisionStatus = "OPEN" | "SEALED";

export interface RevisionSummary {
  id: string;
  module_id: string;
  module_name: string;
  module_owner_user_id: string;
  project_id: string;
  commit_id: string;
  branch: string;
  status: RevisionStatus;
  created_by_user_id: string;
  created_at: string;
  sealed_at: string | null;
  artifact_count: number;
}

export interface Revision extends RevisionSummary {
  source_files: string[];
  notes: string | null;
  sealed_by_user_id: string | null;
}

export type RevisionDetail = Revision;

export interface Artifact {
  id: string;
  revision_id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  uploaded_by_user_id: string;
  created_at: string;
}

export type HandoffStatus =
  | "DRAFT"
  | "SUBMITTED"
  | "ACCEPTED"
  | "REJECTED"
  | "CANCELLED";

export type HandoffEventType =
  | "CREATED"
  | "SUBMITTED"
  | "ACCEPTED"
  | "REJECTED"
  | "CANCELLED";

export type DeliverableKind =
  | "RTL_REVISION"
  | "HDL_REVISION"
  | "DV_RESULT"
  | "SYNTHESIS_RESULT"
  | "DFT_RESULT"
  | "STA_RESULT"
  | "PNR_RESULT";

export interface DeliverableEvidenceJob {
  job_type: JobType;
  job_id: string;
  status: JobStatus;
  tool_name: string;
  tool_version: string | null;
  exit_code: number | null;
}

export interface DeliverableEvidenceArtifact {
  test?: string;
  job_id?: string;
  artifact_id: string;
  kind: ArtifactKind | DvArtifactKind;
  filename: string;
  sha256: string;
  size_bytes: number;
  bundle_path: string;
}

export interface DeliverableEvidence {
  policy?: { required_job_types?: JobType[]; required_test_status?: DvTestStatus };
  revision?: {
    workspace_id: string;
    revision_id: string;
    sequence: number;
    top_module: string | null;
    simulation_top_module: string | null;
    manifest_sha256: string;
  };
  run?: {
    run_id: string;
    project_id: string;
    handoff_id: string;
    upstream_deliverable_id: string;
    bundle_sha256: string;
    corner?: string;
  };
  counts?: { total: number; passed: number; failed: number };
  metrics?: SynthesisMetrics | StaMetrics | PnrMetrics;
  summary?: DftSummary;
  tests?: DvEvidenceTest[];
  jobs?: DeliverableEvidenceJob[];
  artifacts?: DeliverableEvidenceArtifact[];
}

export interface PnrMetrics {
  die_area: number | null;
  utilization: number | null;
  drc_violations: number | null;
  wns: number | null;
  tns?: number | null;
  clock_period?: number | null;
}

export interface StaMetrics {
  wns: number | null;
  tns: number | null;
  violating_paths: number | null;
  clock_period: number | null;
}

export interface DftSummary {
  scan_chains?: number | null;
  coverage?: number | null;
  patterns?: number | null;
  tool?: string | null;
  [key: string]: unknown;
}

export interface SynthesisMetrics {
  cells: number | null;
  wires: number | null;
  area?: number | null;
  warnings: number;
}

export interface DvEvidenceTest {
  name: string;
  top_module: string;
  status: DvTestStatus;
  exit_code: number | null;
  log_artifact_id: string | null;
  vcd_artifact_id: string | null;
}

export interface DeliverableBundle {
  object_key: string;
  sha256: string;
  size_bytes: number;
  content_type: string;
}

export interface DeliverableEnvelope {
  contract_version: number;
  deliverable_kind: DeliverableKind;
  deliverable_id: string;
  project_id: string;
  produced_by_stage: string;
  produced_by_service: string;
  source_revision_id: string;
  evidence: DeliverableEvidence;
  bundle: DeliverableBundle;
  created_by_user_id: string;
  created_at: string;
}

export interface HandoffEvent {
  id: string;
  handoff_id: string;
  sequence: number;
  event_type: HandoffEventType;
  from_status: HandoffStatus | null;
  to_status: HandoffStatus;
  actor_user_id: string;
  comment: string | null;
  created_at: string;
}

export interface Handoff {
  id: string;
  deliverable_kind: DeliverableKind;
  deliverable_id: string;
  stage: string | null;
  revision_id: string | null;
  project_id: string | null;
  deliverable: Partial<DeliverableEnvelope>;
  submitter_user_id: string;
  receiver_user_id: string;
  status: HandoffStatus;
  note: string | null;
  version: number;
  created_at: string;
  updated_at: string;
  submitted_at: string | null;
  decided_at: string | null;
}

export interface HandoffDetail extends Handoff {
  events: HandoffEvent[];
}

export interface CreateProjectInput {
  name: string;
  description?: string | null;
}

export interface CreateModuleInput {
  name: string;
  description?: string | null;
}

export interface UpdateModuleInput {
  description?: string | null;
  status?: ModuleStatus;
}

export interface CreateRevisionInput {
  commit_id: string;
  branch: string;
  source_files: string[];
  notes?: string | null;
}

export interface CreateHandoffInput {
  deliverable_kind: DeliverableKind;
  deliverable_id: string;
  project_id: string;
  stage: string;
  deliverable: Partial<DeliverableEnvelope>;
  receiver_user_id: string;
  note?: string | null;
}

export interface HandoffActionInput {
  comment?: string | null;
}

export interface HandoffRejectInput {
  comment: string;
}

export interface Workspace {
  id: string;
  project_id: string;
  name: string;
  description: string | null;
  top_module: string | null;
  simulation_top_module: string | null;
  created_by_user_id: string;
  created_at: string;
  updated_at: string;
}

export interface WorkspaceDetail extends Workspace {
  file_count: number;
  revision_count: number;
  latest_revision: WorkspaceRevision | null;
}

export interface CreateWorkspaceInput {
  name: string;
  description?: string | null;
}

export interface UpdateWorkspaceInput {
  name?: string | null;
  description?: string | null;
  top_module?: string | null;
  simulation_top_module?: string | null;
}

export type WorkspaceFileKind = "FILE" | "DIR";

export type WorkspaceFileLanguage =
  | "VERILOG"
  | "SYSTEMVERILOG"
  | "SDC"
  | "TCL"
  | "YOSYS"
  | "MARKDOWN"
  | "PLAIN";

export interface WorkspaceFile {
  id: string;
  workspace_id: string;
  path: string;
  kind: WorkspaceFileKind;
  language: WorkspaceFileLanguage | null;
  size_bytes: number;
  version: number;
  content_sha256: string | null;
  created_at: string;
  updated_at: string;
  updated_by_user_id: string;
}

export interface WorkspaceFileDetail extends WorkspaceFile {
  content: string;
}

export interface CreateWorkspaceFileInput {
  path: string;
  kind: WorkspaceFileKind;
  content?: string | null;
}

export interface UpdateWorkspaceFileInput {
  path?: string | null;
  content?: string | null;
  expected_version: number;
}

export interface WorkspaceRevisionFile {
  path: string;
  kind: WorkspaceFileKind;
  language: WorkspaceFileLanguage | null;
  size_bytes: number;
  sha256: string | null;
}

export interface WorkspaceRevision {
  id: string;
  workspace_id: string;
  sequence: number;
  message: string | null;
  top_module: string | null;
  simulation_top_module: string | null;
  file_count: number;
  created_by_user_id: string;
  created_at: string;
}

export interface WorkspaceRevisionDetail extends WorkspaceRevision {
  files: WorkspaceRevisionFile[];
}

export interface CreateWorkspaceRevisionInput {
  message?: string | null;
}

export type JobType = "COMPILE" | "SIMULATE" | "SYNTHESIZE";

export type JobStatus =
  | "QUEUED"
  | "RUNNING"
  | "SUCCEEDED"
  | "FAILED"
  | "CANCELLED";

export type ArtifactKind = "LOG" | "VCD" | "NETLIST" | "SCHEMATIC";

export interface Job {
  id: string;
  workspace_id: string;
  revision_id: string;
  revision_sequence: number;
  job_type: JobType;
  status: JobStatus;
  tool_name: string;
  tool_version: string | null;
  command: string | null;
  top_module: string | null;
  exit_code: number | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface JobDetail extends Job {
  artifacts: JobArtifact[];
}

export interface JobArtifact {
  id: string;
  job_id: string;
  kind: ArtifactKind;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  created_at: string;
}

export interface CreateJobInput {
  job_type: JobType;
  revision_id: string;
}

export type DvRunStatus = JobStatus;
export type DvTestStatus = "PENDING" | "PASS" | "FAIL";
export type DvArtifactKind = "LOG" | "VCD";

export interface DvRun {
  id: string;
  project_id: string;
  handoff_id: string;
  deliverable_id: string;
  status: DvRunStatus;
  error_message: string | null;
  version: number;
  bundle_key: string | null;
  bundle_sha256: string | null;
  bundle_size_bytes: number | null;
  created_by_user_id: string;
  created_at: string;
  updated_at: string;
}

export interface DvTest {
  id: string;
  run_id: string;
  name: string;
  top_module: string;
  status: DvTestStatus;
  exit_code: number | null;
  log_artifact_id: string | null;
  vcd_artifact_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface CreateDvRunInput {
  project_id: string;
  handoff_id: string;
  deliverable_id: string;
}

export interface DvPrepareResult {
  run: DvRun;
  tests: DvTest[];
  compile_inputs: string[];
}

export type SynthesisRunStatus = JobStatus;
export type SynthesisArtifactKind = "LOG" | "NETLIST" | "SCHEMATIC";

export interface SynthesisRun {
  id: string;
  project_id: string;
  handoff_id: string;
  deliverable_id: string;
  top_module: string;
  status: SynthesisRunStatus;
  metrics: SynthesisMetrics | null;
  error_message: string | null;
  version: number;
  bundle_key: string | null;
  bundle_sha256: string | null;
  bundle_size_bytes: number | null;
  created_by_user_id: string;
  created_at: string;
  updated_at: string;
}

export interface CreateSynthesisRunInput {
  project_id: string;
  handoff_id: string;
  deliverable_id: string;
  top_module: string;
}

export interface SynthesisArtifact {
  id: string;
  run_id: string;
  kind: SynthesisArtifactKind;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  created_at: string;
}

export type DftRunStatus =
  | "DRAFT"
  | "RUNNING"
  | "SUCCEEDED"
  | "FAILED"
  | "CANCELLED";

export type DftArtifactKind =
  | "SCAN_REPORT"
  | "COVERAGE"
  | "ATPG"
  | "LOG"
  | "OTHER";

export interface DftRun {
  id: string;
  project_id: string;
  handoff_id: string;
  deliverable_id: string;
  status: DftRunStatus;
  summary: DftSummary | null;
  error_message: string | null;
  version: number;
  bundle_key: string | null;
  bundle_sha256: string | null;
  bundle_size_bytes: number | null;
  created_by_user_id: string;
  created_at: string;
  updated_at: string;
}

export interface DftArtifact {
  id: string;
  run_id: string;
  kind: DftArtifactKind;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  uploaded_by_user_id: string;
  created_at: string;
}

export interface CreateDftRunInput {
  project_id: string;
  handoff_id: string;
  deliverable_id: string;
}

export interface UpdateDftRunInput {
  status?: DftRunStatus;
  summary?: DftSummary;
  error_message?: string;
}

export type FlowStageName =
  | "RTL"
  | "DV"
  | "SYNTHESIS"
  | "DFT"
  | "STA"
  | "PNR"
  | "SIGNOFF";

export type FlowStageStatus =
  | "NOT_STARTED"
  | "IN_PROGRESS"
  | "SUCCEEDED"
  | "BLOCKED";

export interface FlowStageConfig {
  stage: FlowStageName;
  requires: FlowStageName[];
}

export interface ProjectFlow {
  project_id: string;
  stages: FlowStageConfig[];
  version: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface FlowStageState {
  stage: FlowStageName;
  status: FlowStageStatus;
  blockers: string[];
  handoff_id: string | null;
}

export interface ProjectFlowStatus {
  project_id: string;
  version: number;
  stages: FlowStageState[];
}

export interface WaveformSignal {
  id: string;
  name: string;
  scope: string;
  width: number;
  changes: [number, string][];
}

export interface Waveform {
  timescale: string;
  end_time: number;
  truncated: boolean;
  signals: WaveformSignal[];
}

export type StaRunStatus = JobStatus;
export type StaArtifactKind = "LOG" | "REPORT" | "SCRIPT";

export interface StageInputFile {
  path: string;
  sha256: string;
}

export interface StaRunInputs {
  netlist: StageInputFile;
  constraints: StageInputFile;
}

export interface PnrRunInputs extends StaRunInputs {
  top_module: string;
}

export interface StaRun {
  id: string;
  project_id: string;
  handoff_id: string;
  deliverable_id: string;
  inputs: StaRunInputs | null;
  corner: string;
  status: StaRunStatus;
  metrics: StaMetrics | null;
  error_message: string | null;
  version: number;
  bundle_key: string | null;
  bundle_sha256: string | null;
  bundle_size_bytes: number | null;
  created_by_user_id: string;
  created_at: string;
  updated_at: string;
}

export interface StaArtifact {
  id: string;
  run_id: string;
  kind: StaArtifactKind;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  created_at: string;
}

export interface CreateStaRunInput {
  project_id: string;
  handoff_id: string;
  deliverable_id: string;
  corner: string;
}

export type PnrRunStatus = JobStatus;
export type PnrArtifactKind =
  | "DEF"
  | "GDS"
  | "LOG"
  | "REPORT"
  | "DRC"
  | "SCRIPT";

export interface PnrRun {
  id: string;
  project_id: string;
  handoff_id: string;
  deliverable_id: string;
  inputs: PnrRunInputs | null;
  status: PnrRunStatus;
  metrics: PnrMetrics | null;
  error_message: string | null;
  version: number;
  bundle_key: string | null;
  bundle_sha256: string | null;
  bundle_size_bytes: number | null;
  created_by_user_id: string;
  created_at: string;
  updated_at: string;
}

export interface PnrArtifact {
  id: string;
  run_id: string;
  kind: PnrArtifactKind;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  created_at: string;
}

export interface CreatePnrRunInput {
  project_id: string;
  handoff_id: string;
  deliverable_id: string;
}

export type ChecklistStatus = "OPEN" | "READY" | "APPROVED" | "REJECTED";
export type SignoffItemState = "PENDING" | "PASS" | "FAIL" | "WAIVED";

export interface SignoffItem {
  id: string;
  checklist_id: string;
  key: string;
  label: string;
  state: SignoffItemState;
  evidence: Record<string, unknown> | null;
  comment: string | null;
  updated_by_user_id: string;
  updated_at: string;
}

export interface SignoffChecklist {
  id: string;
  project_id: string;
  status: ChecklistStatus;
  evidence: Partial<DeliverableEnvelope> | null;
  version: number;
  created_by_user_id: string;
  created_at: string;
  updated_at: string;
  items: SignoffItem[];
}

export interface UpdateSignoffItemInput {
  state: SignoffItemState;
  evidence?: Record<string, unknown> | null;
  comment?: string | null;
}

export interface SignoffApprovalInput {
  project_id: string;
  pnr_handoff_id: string;
  checklist_id: string;
  approved_by_user_id: string;
  approved_at: string;
}

export interface SignoffApproval extends SignoffApprovalInput {
  recorded_at: string;
}
