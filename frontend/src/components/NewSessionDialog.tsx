import { ClipboardCheck, Loader2, MessageSquareText } from "lucide-react";
import { useEffect, useState } from "react";

import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { api } from "@/lib/api";
import type {
  CollaborationSession,
  Member,
  SessionIdea,
  Workspace,
} from "@/lib/contracts";

function initials(name: string) {
  return name
    .split(" ")
    .map((part) => part[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();
}

export function NewSessionDialog({
  open,
  workspace,
  sourceIdea,
  onOpenChange,
  onCreated,
}: {
  open: boolean;
  workspace: Workspace;
  sourceIdea?: SessionIdea | null;
  onOpenChange: (open: boolean) => void;
  onCreated: (session: CollaborationSession) => void;
}) {
  const [title, setTitle] = useState("");
  const [workflow, setWorkflow] = useState<"prompt" | "structured">("prompt");
  const [permissionMode, setPermissionMode] = useState<
    "read_only" | "workspace_write"
  >("workspace_write");
  const [participants, setParticipants] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    setTitle(sourceIdea?.title || "");
    setWorkflow("prompt");
    setPermissionMode("workspace_write");
    setParticipants(workspace.members.map((member) => member.id));
    setError("");
  }, [open, sourceIdea, workspace.members]);

  function toggleParticipant(member: Member) {
    if (member.id === workspace.current_member.id) return;
    setParticipants((current) =>
      current.includes(member.id)
        ? current.filter((id) => id !== member.id)
        : [...current, member.id],
    );
  }

  async function createSession() {
    if (!title.trim()) return;
    setBusy(true);
    setError("");
    try {
      const session = await api<CollaborationSession>(
        "/collaboration-sessions",
        "POST",
        {
          session_key: `session-${crypto.randomUUID().slice(0, 12)}`,
          title,
          workflow,
          permission_mode: permissionMode,
          participant_ids: participants,
          source_idea_id: sourceIdea?.id || null,
        },
      );
      onCreated(session);
      onOpenChange(false);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="new-session-dialog">
        <DialogHeader>
          <DialogTitle>Start a session</DialogTitle>
          <DialogDescription>
            {sourceIdea
              ? "Choose how the team will develop this accepted idea."
              : "Choose how the team will think and deliver together."}
          </DialogDescription>
        </DialogHeader>
        {sourceIdea && (
          <div className="source-idea-preview">
            <span>Accepted idea · revision {sourceIdea.revision}</span>
            <strong>{sourceIdea.title}</strong>
            <p>{sourceIdea.body}</p>
          </div>
        )}
        <label>
          Session title
          <Input
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            placeholder="Improve onboarding"
            maxLength={80}
            autoFocus
          />
        </label>
        <div className="workflow-picker" role="group" aria-label="Workflow">
          <Button
            type="button"
            variant="outline"
            className={workflow === "prompt" ? "selected" : ""}
            aria-pressed={workflow === "prompt"}
            onClick={() => setWorkflow("prompt")}
          >
            <MessageSquareText />
            <span>
              <strong>Prompt session</strong>
              <small>Discuss, ask agents, and ship focused changes.</small>
            </span>
          </Button>
          <Button
            type="button"
            variant="outline"
            className={workflow === "structured" ? "selected" : ""}
            aria-pressed={workflow === "structured"}
            onClick={() => setWorkflow("structured")}
          >
            <ClipboardCheck />
            <span>
              <strong>Structured delivery</strong>
              <small>Plan dependencies, approvals, and evidence.</small>
            </span>
          </Button>
        </div>
        <label>
          Default execution intent
          <Select
            value={permissionMode}
            onValueChange={(value) =>
              setPermissionMode(value as "read_only" | "workspace_write")
            }
          >
            <SelectTrigger aria-label="Default execution intent">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="workspace_write">Workspace write</SelectItem>
              <SelectItem value="read_only">Read only</SelectItem>
            </SelectContent>
          </Select>
        </label>
        <fieldset className="participant-picker">
          <legend>Participants</legend>
          {workspace.members.map((member) => {
            const selected = participants.includes(member.id);
            return (
              <Button
                key={member.id}
                type="button"
                variant="outline"
                className={selected ? "selected" : ""}
                aria-pressed={selected}
                disabled={member.id === workspace.current_member.id}
                onClick={() => toggleParticipant(member)}
              >
                <Avatar aria-hidden="true">
                  <AvatarFallback>{initials(member.name)}</AvatarFallback>
                </Avatar>
                <span>{member.name}</span>
              </Button>
            );
          })}
        </fieldset>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="dialog-actions">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button disabled={busy || !title.trim()} onClick={createSession}>
            {busy && <Loader2 className="spin" />}
            Start session
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
