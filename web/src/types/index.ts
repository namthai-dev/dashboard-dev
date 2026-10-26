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
  revision_id: string;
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
  revision_id: string;
  receiver_user_id: string;
  note?: string | null;
}

export interface HandoffActionInput {
  comment?: string | null;
}

export interface HandoffRejectInput {
  comment: string;
}
