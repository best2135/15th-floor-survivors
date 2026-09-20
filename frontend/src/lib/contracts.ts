export type Member = {
  id: string;
  name: string;
  email: string;
  role: "coordinator" | "member";
};

export type Workspace = {
  name: string;
  current_member: Member;
  members: Member[];
};

export type Invitation = {
  id: string;
  email: string;
  expires_at: string;
};

export type CollaborationSessionSummary = {
  id: string;
  title: string;
  workflow: "prompt" | "structured";
  permission_mode: "read_only" | "workspace_write";
  status: "active" | "archived";
  created_by: Member;
  participant_ids: string[];
  source_idea_id: string | null;
  source_idea_revision: number | null;
  created_at: string;
  last_event_at: string | null;
};

export type SessionEvent = {
  id: string;
  sequence: number;
  event_key: string;
  kind:
    | "message"
    | "prompt_request"
    | "prompt_status"
    | "agent_message"
    | "permission_request"
    | "idea"
    | "system";
  author: Member | null;
  body: string;
  data: Record<string, unknown>;
  created_at: string;
};

export type BranchLease = {
  id: string;
  repository: string;
  branch: string;
  plan_item_id: string | null;
  prompt_request_id: string | null;
  owner: Member;
  environment_key: string | null;
  base_branch: string;
  base_commit: string | null;
  head_commit: string | null;
  ahead_count: number;
  behind_count: number;
  working_tree_clean: boolean;
  run_active: boolean;
  status:
    | "reserved"
    | "active"
    | "review"
    | "merged"
    | "needs_attention"
    | "reassigned"
    | "abandoned";
  pending_branch: string | null;
  move_requested_by_id: string | null;
  move_approved_by_id: string | null;
  move_request_key: string | null;
  last_error: string | null;
  freshness_at: string | null;
  created_at: string;
  confirmed_at: string | null;
  updated_at: string;
  closed_at: string | null;
};

export type PromptRequest = {
  id: string;
  request_key: string;
  requester: Member;
  target: Member;
  prompt: string;
  permission_mode: "read_only" | "workspace_write";
  status:
    | "waiting_for_owner"
    | "approved"
    | "declined"
    | "starting"
    | "running"
    | "needs_input"
    | "cancellation_requested"
    | "completed"
    | "failed"
    | "cancelled"
    | "interrupted";
  created_at: string;
  decided_at: string | null;
  attempts: {
    id: string;
    number: number;
    environment_id: string | null;
    backend: "legacy" | "t3";
    changed_files: {
      path: string;
      kind: string;
      additions: number;
      deletions: number;
    }[];
    checkpoint_ref: string | null;
    external_turn_id: string | null;
    status:
      | "starting"
      | "running"
      | "needs_input"
      | "completed"
      | "failed"
      | "cancelled"
      | "interrupted";
    started_at: string;
    completed_at: string | null;
  }[];
  branch_lease: BranchLease | null;
};

export type SessionIdea = {
  id: string;
  author: Member;
  title: string;
  body: string;
  status: "draft" | "accepted" | "rejected";
  revision: number;
  created_at: string;
  updated_at: string;
};

export type PermissionRequest = {
  id: string;
  prompt_request_id: string;
  attempt_id: string;
  owner: Member;
  kind: "command" | "file_change";
  summary: string;
  status: "waiting" | "approved" | "declined";
  created_at: string;
  resolved_at: string | null;
};

export type CollaborationSession = {
  session: CollaborationSessionSummary;
  participants: Member[];
  events: SessionEvent[];
  prompt_requests: PromptRequest[];
  permission_requests: PermissionRequest[];
  ideas: SessionIdea[];
  source_idea: SessionIdea | null;
  promotion: {
    promoted_by: Member;
    event_ids: string[];
    idea_ids: string[];
    context: {
      messages?: { kind: string; author: string; body: string }[];
      ideas?: { title: string; body: string; author: string }[];
    };
    created_at: string;
  } | null;
  warnings: string[];
};

export type LocalEnvironment = {
  id: string;
  member: Member;
  label: string;
  platform: "windows" | "linux";
  connection: "connected" | "offline";
  capabilities: string[];
  usage_state:
    "available" | "low" | "exhausted" | "stale" | "unknown" | "private";
  session_remaining: number | null;
  session_resets_at: string | null;
  weekly_remaining: number | null;
  weekly_resets_at: string | null;
  usage_checked_at: string | null;
  last_seen_at: string;
};

export type ContextPackage = {
  id: string;
  revision: number;
  approved_spec: { title: string; task_description: string };
  acceptance_criteria: string[];
  context: string;
  contracts: string[];
  dependencies: string[];
  upstream_evidence: string[];
  blockers: string[];
  valid: boolean;
  repository_instructions: string[];
};

export type ClaimSummary = {
  id: string;
  status: "active" | "released" | "invalidated";
  member_id: string;
  work_session_id: string;
  branch: string;
  worktree: string;
  branch_lease: BranchLease | null;
  claimed_at: string;
  acknowledged_context_revision: number | null;
  activity: {
    id: string;
    member_id: string;
    label: string;
    summary: string;
    last_reported_at: string;
    freshness: "recent" | "unknown";
  };
  task: {
    id: string;
    key: string;
    title: string;
    owner_member_id: string;
    linear_identifier: string;
  };
  context: ContextPackage;
};

export type ReviewHandoffSummary = {
  id: string;
  claim_id: string;
  member_id: string;
  task: ClaimSummary["task"];
  pull_number: number;
  pull_request_url: string;
  base_branch: string;
  head_branch: string;
  head_sha: string;
  status: "awaiting_review" | "merged";
  verification_evidence: string[];
  required_checks: string[];
  required_checks_known: boolean;
  checks: { name: string; status: string; conclusion: string | null }[];
  peer_review: { login: string; state: string; url: string } | null;
  policy_status: "pending" | "compliant" | "violation";
  policy_violations: string[];
  merge_commit_sha: string | null;
  linear_sync_state:
    "not_started" | "pending" | "synced" | "failed" | "uncertain";
  last_error: string | null;
  submitted_at: string;
  refreshed_at: string | null;
  merged_at: string | null;
};

export type TaskReport = {
  id: string;
  kind: "progress" | "blocker";
  blocker_kind: "implementation" | "scope" | "contract" | null;
  summary: string;
  changed_files: string[];
  contracts: string[];
  evidence: string[];
  created_at: string;
  author: { id: string; name: string };
  freshness: "recent" | "unknown";
  overlaps: {
    task_id: string;
    key: string;
    title: string;
    reasons: string[];
  }[];
};

export type Decision = {
  id: string;
  kind: "scope" | "contract";
  status: "open" | "resolved";
  summary: string;
  evidence: string[];
  affected_tasks: { id: string; key: string; title: string }[];
  reported_by: { id: string; name: string };
  created_at: string;
  resolution: string | null;
  resolved_by: { id: string; name: string } | null;
  resolved_at: string | null;
};

export type Reassignment = {
  id: string;
  task_id: string;
  request_key: string;
  previous_owner: Pick<Member, "id" | "name">;
  new_owner: Pick<Member, "id" | "name">;
  unfinished_work: string;
  state: "pending" | "synced" | "failed" | "uncertain";
  attempts: number;
  last_error: string | null;
  created_at: string;
  completed_at: string | null;
};

export type Reassessment = {
  id: string;
  source: "linear" | "decision";
  status: "pending" | "approved";
  summary: string;
  changed_fields: string[];
  affected_tasks: { id: string; key: string; title: string }[];
  previous_owner: Member;
  proposed_owner: Member;
  created_at: string;
  approved_at: string | null;
};

export type TaskDetail = {
  task: {
    id: string;
    key: string;
    title: string;
    description: string;
    acceptance_criteria: string[];
    contracts: string[];
    linear_identifier: string | null;
    linear_url: string | null;
  };
  owner: Member;
  context: ContextPackage;
  claim: ClaimSummary | null;
  reports: TaskReport[];
  decisions: Decision[];
  reassignment: Reassignment | null;
  handoff: ReviewHandoffSummary | null;
  dependencies: {
    task_id: string;
    key: string;
    title: string;
    linear_identifier: string | null;
    status: "waiting" | "early_start" | "merged";
    reason: string;
    contract: string | null;
    shared_contracts: string[];
    evidence_url: string | null;
  }[];
  eligibility: {
    eligible: boolean;
    reason: string;
  };
  reassessment: Reassessment | null;
  context_diff: {
    field: string;
    before: string;
    after: string;
  }[];
};
