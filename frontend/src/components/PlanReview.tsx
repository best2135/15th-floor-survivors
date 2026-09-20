import { useEffect, useState, type FormEvent } from "react";
import { ArrowUpRight, Check, Loader2, RefreshCw, Save } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { GitHubSetup } from "@/components/GitHubSetup";
import { api } from "@/lib/api";
import type {
  BranchLease,
  CollaborationSession,
  Member,
} from "@/lib/contracts";

type LinearUser = Member;
type LinearTeam = { id: string; name: string; members: LinearUser[] };
type LinearConnection = {
  connected: boolean;
  team: { id: string; name: string } | null;
  mappings: {
    member_id: string;
    linear_user_id: string;
    linear_name: string;
    linear_email: string;
  }[];
};

type PlanTask = {
  id: string;
  key: string;
  position: number;
  title: string;
  description: string;
  acceptance_criteria: string[];
  suggested_owner_member_id: string;
  owner_rationale: string;
  context: string;
  contracts: string[];
  dependencies: string[];
  linear_identifier: string | null;
  linear_url: string | null;
};

type Plan = {
  id: string;
  collaboration_session_id: string | null;
  title: string;
  status: "draft" | "approved";
  revision: number;
  approved_revision: number | null;
  sync_state:
    "not_started" | "pending" | "syncing" | "synced" | "failed" | "uncertain";
  sync_error: string | null;
  tasks: PlanTask[];
};

function lines(value: string): string[] {
  return value
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

function suggestedMappings(
  team: LinearTeam | undefined,
  members: Member[],
): Record<string, string> {
  return Object.fromEntries(
    members.map((member) => [
      member.id,
      team?.members.find((candidate) => candidate.email === member.email)?.id ??
        "",
    ]),
  );
}

export function PlanReview({
  members,
  coordinator,
  refreshVersion,
  onTaskSelect,
}: {
  members: Member[];
  coordinator: boolean;
  refreshVersion: number;
  onTaskSelect: (taskId: string) => void;
}) {
  const [connection, setConnection] = useState<LinearConnection | null>(null);
  const [plans, setPlans] = useState<Plan[]>([]);
  const [draft, setDraft] = useState<Plan | null>(null);
  const [teams, setTeams] = useState<LinearTeam[]>([]);
  const [apiKey, setApiKey] = useState("");
  const [teamId, setTeamId] = useState("");
  const [mappings, setMappings] = useState<Record<string, string>>({});
  const [showConnection, setShowConnection] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [continuationLease, setContinuationLease] =
    useState<BranchLease | null>(null);
  const [continuationTaskId, setContinuationTaskId] = useState("");

  async function refresh() {
    const [nextConnection, nextPlans] = await Promise.all([
      api<LinearConnection>("/linear/connection"),
      api<Plan[]>("/plans"),
    ]);
    setConnection(nextConnection);
    setPlans(nextPlans);
    setDraft(
      (current) =>
        nextPlans.find((plan) => plan.id === current?.id) ??
        nextPlans[0] ??
        null,
    );
  }

  useEffect(() => {
    refresh()
      .catch((reason: Error) => setError(reason.message))
      .finally(() => setLoading(false));
  }, [refreshVersion]);

  useEffect(() => {
    if (!draft?.collaboration_session_id || draft.status !== "draft") {
      setContinuationLease(null);
      setContinuationTaskId("");
      return;
    }
    api<CollaborationSession>(
      `/collaboration-sessions/${draft.collaboration_session_id}`,
    )
      .then((session) => {
        const lease = session.prompt_requests.find(
          (prompt) => prompt.branch_lease,
        )?.branch_lease;
        setContinuationLease(lease || null);
        setContinuationTaskId(
          lease
            ? draft.tasks.find(
                (task) => task.suggested_owner_member_id === lease.owner.id,
              )?.id || ""
            : "",
        );
      })
      .catch(() => {
        setContinuationLease(null);
        setContinuationTaskId("");
      });
  }, [draft?.id, draft?.collaboration_session_id, draft?.status]);

  function selectTeam(id: string) {
    const team = teams.find((candidate) => candidate.id === id);
    setTeamId(id);
    setMappings(suggestedMappings(team, members));
  }

  async function inspectLinear(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const inspection = await api<{ teams: LinearTeam[] }>(
        "/linear/inspect",
        "POST",
        { api_key: apiKey },
      );
      if (inspection.teams.length === 0) {
        throw new Error("This API key does not have access to a Linear team.");
      }
      setTeams(inspection.teams);
      const firstTeam = inspection.teams[0];
      if (firstTeam) {
        setTeamId(firstTeam.id);
        setMappings(suggestedMappings(firstTeam, members));
      }
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function connectLinear() {
    setBusy(true);
    setError("");
    try {
      const next = await api<LinearConnection>("/linear/connection", "POST", {
        api_key: apiKey,
        team_id: teamId,
        mappings: members.map((member) => ({
          member_id: member.id,
          linear_user_id: mappings[member.id],
        })),
      });
      setConnection(next);
      setApiKey("");
      setTeams([]);
      setShowConnection(false);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function updateTask(index: number, update: Partial<PlanTask>) {
    if (!draft) return;
    setDraft({
      ...draft,
      tasks: draft.tasks.map((task, taskIndex) =>
        taskIndex === index ? { ...task, ...update } : task,
      ),
    });
  }

  function storePlan(updated: Plan) {
    setDraft(updated);
    setPlans((current) =>
      current.map((plan) => (plan.id === updated.id ? updated : plan)),
    );
  }

  async function savePlan() {
    if (!draft) return;
    setBusy(true);
    setError("");
    try {
      const updated = await api<Plan>(`/plans/${draft.id}`, "PATCH", {
        revision: draft.revision,
        title: draft.title,
        tasks: draft.tasks.map((task) => ({
          key: task.key,
          title: task.title,
          description: task.description,
          acceptance_criteria: task.acceptance_criteria,
          suggested_owner_member_id: task.suggested_owner_member_id,
          owner_rationale: task.owner_rationale,
          context: task.context,
          contracts: task.contracts,
          dependencies: task.dependencies,
        })),
      });
      storePlan(updated);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function publish(path: "approve" | "sync") {
    if (!draft) return;
    setBusy(true);
    setError("");
    try {
      const updated = await api<Plan>(
        `/plans/${draft.id}/${path}`,
        "POST",
        path === "approve" && continuationLease
          ? { continuation_task_id: continuationTaskId }
          : {},
      );
      storePlan(updated);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <div className="status" role="status">
        <Loader2 className="spin" /> Loading plan review…
      </div>
    );
  }

  const selectedTeam = teams.find((team) => team.id === teamId);
  const completeMappings = members.every((member) => mappings[member.id]);

  return (
    <div className="plan-page">
      <div className="page-heading">
        <div>
          <h1>Plan review</h1>
          <p>Edit Codex proposals before publishing them to Linear.</p>
        </div>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Refresh plans"
          onClick={() => {
            setError("");
            void refresh().catch((reason: Error) => setError(reason.message));
          }}
        >
          <RefreshCw size={15} />
        </Button>
      </div>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      {!connection?.connected || showConnection ? (
        <Card className="linear-setup-card">
          <CardHeader>
            <CardTitle>Connect Linear</CardTitle>
            <CardDescription>
              Use a restricted personal API key for this private workspace. The
              key is encrypted and stays on the server.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {coordinator ? (
              <form className="linear-setup" onSubmit={inspectLinear}>
                <label>
                  Linear API key
                  <Input
                    type="password"
                    value={apiKey}
                    onChange={(event) => setApiKey(event.target.value)}
                    minLength={20}
                    maxLength={256}
                    autoComplete="off"
                    required
                  />
                </label>
                <Button type="submit" variant="secondary" disabled={busy}>
                  {busy && <Loader2 className="spin" />}Load Linear workspace
                </Button>
                {teams.length > 0 && (
                  <div className="linear-mapping">
                    <label>
                      Linear team
                      <Select value={teamId} onValueChange={selectTeam}>
                        <SelectTrigger>
                          <SelectValue placeholder="Select a team" />
                        </SelectTrigger>
                        <SelectContent>
                          {teams.map((team) => (
                            <SelectItem key={team.id} value={team.id}>
                              {team.name}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </label>
                    {members.map((member) => (
                      <label key={member.id}>
                        {member.name}
                        <Select
                          value={mappings[member.id] || ""}
                          onValueChange={(value) =>
                            setMappings((current) => ({
                              ...current,
                              [member.id]: value,
                            }))
                          }
                        >
                          <SelectTrigger>
                            <SelectValue placeholder="Map a Linear member" />
                          </SelectTrigger>
                          <SelectContent>
                            {selectedTeam?.members.map((candidate) => (
                              <SelectItem
                                key={candidate.id}
                                value={candidate.id}
                              >
                                {candidate.name} · {candidate.email}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </label>
                    ))}
                    <Button
                      type="button"
                      disabled={busy || !completeMappings}
                      onClick={connectLinear}
                    >
                      <Check size={15} />
                      Connect selected team
                    </Button>
                  </div>
                )}
              </form>
            ) : (
              <p className="field-help">
                Your coordinator needs to connect the Linear team.
              </p>
            )}
          </CardContent>
        </Card>
      ) : (
        <div className="linear-connected">
          <Badge variant="outline" className="status-pill status-joined">
            Connected
          </Badge>
          <span>{connection.team?.name}</span>
          <span className="connection-count">
            {connection.mappings.length}{" "}
            {connection.mappings.length === 1 ? "member" : "members"} mapped
          </span>
          {coordinator && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setShowConnection(true)}
            >
              Reconnect
            </Button>
          )}
        </div>
      )}

      <GitHubSetup members={members} coordinator={coordinator} />

      {plans.length === 0 ? (
        <div className="plan-empty">
          <h2>No plan proposals yet</h2>
          <p>
            Ask the coordinator&apos;s Codex to use <code>submit_plan</code>.
            The proposal will appear here as a draft.
          </p>
        </div>
      ) : (
        <>
          <div className="plan-toolbar">
            <Select
              value={draft?.id}
              onValueChange={(id) =>
                setDraft(plans.find((plan) => plan.id === id) ?? null)
              }
            >
              <SelectTrigger aria-label="Select plan proposal">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {plans.map((plan) => (
                  <SelectItem key={plan.id} value={plan.id}>
                    {plan.title}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            {draft && (
              <div className="plan-state">
                <Badge
                  variant="outline"
                  className={`status-pill ${
                    draft.status === "approved"
                      ? "status-joined"
                      : "status-idle"
                  }`}
                >
                  {draft.status === "approved" ? "Approved" : "Draft"}
                </Badge>
                <Badge
                  variant="outline"
                  className={`status-pill sync-${draft.sync_state}`}
                >
                  {draft.sync_state.replace("_", " ")}
                </Badge>
              </div>
            )}
          </div>

          {draft && (
            <div className="plan-editor">
              <label className="plan-title-field">
                Plan title
                <Input
                  value={draft.title}
                  onChange={(event) =>
                    setDraft({ ...draft, title: event.target.value })
                  }
                  disabled={!coordinator || draft.status !== "draft"}
                />
              </label>
              {draft.tasks.map((task, index) => (
                <Card className="plan-task" key={task.id}>
                  <CardHeader>
                    <div>
                      <Badge variant="outline">{task.key}</Badge>
                      <CardTitle>{task.title}</CardTitle>
                    </div>
                    <div className="plan-task-actions">
                      {draft.status === "approved" && (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => onTaskSelect(task.id)}
                        >
                          Details
                        </Button>
                      )}
                      {task.linear_url && (
                        <a
                          href={task.linear_url}
                          target="_blank"
                          rel="noreferrer"
                        >
                          {task.linear_identifier}
                          <ArrowUpRight size={14} />
                        </a>
                      )}
                    </div>
                  </CardHeader>
                  <CardContent>
                    <div className="plan-fields">
                      <label>
                        Task title
                        <Input
                          value={task.title}
                          disabled={!coordinator || draft.status !== "draft"}
                          onChange={(event) =>
                            updateTask(index, { title: event.target.value })
                          }
                        />
                      </label>
                      <label>
                        Suggested owner
                        <Select
                          value={task.suggested_owner_member_id}
                          disabled={!coordinator || draft.status !== "draft"}
                          onValueChange={(value) =>
                            updateTask(index, {
                              suggested_owner_member_id: value,
                            })
                          }
                        >
                          <SelectTrigger>
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            {members.map((member) => (
                              <SelectItem key={member.id} value={member.id}>
                                {member.name}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </label>
                      <label className="wide-field">
                        Description
                        <Textarea
                          value={task.description}
                          disabled={!coordinator || draft.status !== "draft"}
                          onChange={(event) =>
                            updateTask(index, {
                              description: event.target.value,
                            })
                          }
                        />
                      </label>
                      <label className="wide-field">
                        Acceptance criteria · one per line
                        <Textarea
                          value={task.acceptance_criteria.join("\n")}
                          disabled={!coordinator || draft.status !== "draft"}
                          onChange={(event) =>
                            updateTask(index, {
                              acceptance_criteria: lines(event.target.value),
                            })
                          }
                        />
                      </label>
                      <label className="wide-field">
                        Owner rationale
                        <Textarea
                          value={task.owner_rationale}
                          disabled={!coordinator || draft.status !== "draft"}
                          onChange={(event) =>
                            updateTask(index, {
                              owner_rationale: event.target.value,
                            })
                          }
                        />
                      </label>
                      <label className="wide-field">
                        Context
                        <Textarea
                          value={task.context}
                          disabled={!coordinator || draft.status !== "draft"}
                          onChange={(event) =>
                            updateTask(index, { context: event.target.value })
                          }
                        />
                      </label>
                      <label>
                        Contracts · one per line
                        <Textarea
                          value={task.contracts.join("\n")}
                          disabled={!coordinator || draft.status !== "draft"}
                          onChange={(event) =>
                            updateTask(index, {
                              contracts: lines(event.target.value),
                            })
                          }
                        />
                      </label>
                      <label>
                        Dependencies · task keys, one per line
                        <Textarea
                          value={task.dependencies.join("\n")}
                          disabled={!coordinator || draft.status !== "draft"}
                          onChange={(event) =>
                            updateTask(index, {
                              dependencies: lines(event.target.value),
                            })
                          }
                        />
                      </label>
                    </div>
                  </CardContent>
                </Card>
              ))}
              {draft.sync_error && (
                <p className="error" role="alert">
                  {draft.sync_error}
                </p>
              )}
              {coordinator && (
                <div className="plan-actions">
                  {draft.status === "draft" ? (
                    <>
                      {continuationLease && (
                        <Select
                          value={continuationTaskId}
                          onValueChange={setContinuationTaskId}
                        >
                          <SelectTrigger aria-label="Prompt branch continuation task">
                            <SelectValue placeholder="Choose continuation task" />
                          </SelectTrigger>
                          <SelectContent>
                            {draft.tasks
                              .filter(
                                (task) =>
                                  task.suggested_owner_member_id ===
                                  continuationLease.owner.id,
                              )
                              .map((task) => (
                                <SelectItem key={task.id} value={task.id}>
                                  Continue {continuationLease.branch} in{" "}
                                  {task.title}
                                </SelectItem>
                              ))}
                          </SelectContent>
                        </Select>
                      )}
                      <Button
                        variant="secondary"
                        disabled={busy}
                        onClick={savePlan}
                      >
                        <Save size={15} />
                        Save changes
                      </Button>
                      <Button
                        disabled={
                          busy ||
                          !connection?.connected ||
                          (Boolean(continuationLease) && !continuationTaskId)
                        }
                        onClick={() => publish("approve")}
                      >
                        Approve and publish
                      </Button>
                    </>
                  ) : draft.sync_state !== "synced" ? (
                    <Button disabled={busy} onClick={() => publish("sync")}>
                      Retry Linear sync
                    </Button>
                  ) : null}
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}
