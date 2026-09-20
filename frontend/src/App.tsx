import { useCallback, useEffect, useState } from "react";
import {
  CircleHelp,
  ClipboardCheck,
  Layers2,
  LogOut,
  MessageSquareText,
  Moon,
  Plus,
  Sun,
  TerminalSquare,
  Users,
} from "lucide-react";

import { AgentWorkspace } from "@/components/AgentWorkspace";
import { DecisionQueue } from "@/components/DecisionQueue";
import { NewSessionDialog } from "@/components/NewSessionDialog";
import { PlanReview } from "@/components/PlanReview";
import { SessionRoom } from "@/components/SessionRoom";
import { TaskDetails } from "@/components/TaskDetails";
import { TeamOverview } from "@/components/TeamOverview";
import { WorkspaceAccess } from "@/components/WorkspaceAccess";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type {
  ClaimSummary,
  CollaborationSession,
  CollaborationSessionSummary,
  ReviewHandoffSummary,
  SessionIdea,
  Workspace,
} from "@/lib/contracts";

type Page = "team" | "plans" | "decisions" | "session" | "agent";

function initials(name: string) {
  return name
    .split(" ")
    .map((part) => part[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();
}

export default function App() {
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [theme, setTheme] = useState(
    () => localStorage.getItem("theme") || "dark",
  );
  const [claims, setClaims] = useState<ClaimSummary[]>([]);
  const [handoffs, setHandoffs] = useState<ReviewHandoffSummary[]>([]);
  const [sessions, setSessions] = useState<CollaborationSessionSummary[]>([]);
  const [refreshVersion, setRefreshVersion] = useState(0);
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [page, setPage] = useState<Page>("team");
  const [selectedSessionId, setSelectedSessionId] = useState<string | null>(
    null,
  );
  const [newSessionOpen, setNewSessionOpen] = useState(false);
  const [sourceIdea, setSourceIdea] = useState<SessionIdea | null>(null);
  const [agentSessionId, setAgentSessionId] = useState<string | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    localStorage.setItem("theme", theme);
  }, [theme]);

  const refresh = useCallback(async () => {
    const current = await api<Workspace>("/workspace");
    const [nextClaims, nextHandoffs, nextSessions] = await Promise.all([
      api<ClaimSummary[]>("/claims"),
      api<ReviewHandoffSummary[]>("/review-handoffs"),
      api<CollaborationSessionSummary[]>("/collaboration-sessions"),
    ]);
    setWorkspace(current);
    setClaims(nextClaims);
    setHandoffs(nextHandoffs);
    setSessions(nextSessions);
    setRefreshVersion((version) => version + 1);
  }, []);

  const themeButton = (
    <Button
      variant="ghost"
      size="icon"
      aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
      onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
    >
      {theme === "dark" ? <Sun /> : <Moon />}
    </Button>
  );

  if (!workspace) {
    return (
      <WorkspaceAccess onAuthenticated={refresh} themeButton={themeButton} />
    );
  }

  const coordinator = workspace.current_member.role === "coordinator";
  const selectedSession = sessions.find(
    (session) => session.id === selectedSessionId,
  );
  const agentSession = sessions.find(
    (session) => session.id === agentSessionId,
  );
  const pageName =
    page === "session"
      ? selectedSession?.title || "Session"
      : page === "agent"
        ? "Agent workspace"
        : page === "team"
          ? "Team overview"
          : page === "plans"
            ? "Plan review"
            : "Decision queue";
  const PageIcon =
    page === "session"
      ? MessageSquareText
      : page === "agent"
        ? TerminalSquare
        : page === "team"
          ? Users
          : page === "plans"
            ? ClipboardCheck
            : CircleHelp;

  async function signOut() {
    setError("");
    try {
      await api("/logout", "POST");
      history.replaceState(null, "", "/login");
      setWorkspace(null);
    } catch (reason) {
      setError((reason as Error).message);
    }
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="workspace-brand">
          <span className="workspace-icon">
            <Layers2 size={16} />
          </span>
          <strong>{workspace.name}</strong>
        </div>
        <Button
          className="new-session-button"
          size="sm"
          onClick={() => setNewSessionOpen(true)}
        >
          <Plus size={14} /> New session
        </Button>
        <div className="sidebar-section">Sessions</div>
        <div className="session-nav-list">
          {sessions.map((session) => (
            <Button
              key={session.id}
              variant="ghost"
              className={`nav-item session-nav-item ${
                page === "session" && selectedSessionId === session.id
                  ? "active"
                  : ""
              }`}
              onClick={() => {
                setSelectedSessionId(session.id);
                setPage("session");
              }}
            >
              {session.workflow === "prompt" ? (
                <MessageSquareText size={15} />
              ) : (
                <ClipboardCheck size={15} />
              )}
              <span>{session.title}</span>
            </Button>
          ))}
          {sessions.length === 0 && (
            <span className="empty-session-nav">No sessions yet</span>
          )}
        </div>
        <Button
          variant="ghost"
          className={`nav-item ${page === "agent" ? "active" : ""}`}
          aria-current={page === "agent" ? "page" : undefined}
          onClick={() => {
            setAgentSessionId(null);
            setPage("agent");
          }}
        >
          <TerminalSquare size={16} /> Agent workspace
        </Button>
        <div className="sidebar-section">Project</div>
        <Button
          variant="ghost"
          className={`nav-item nav-team ${page === "team" ? "active" : ""}`}
          aria-current={page === "team" ? "page" : undefined}
          onClick={() => setPage("team")}
        >
          <Users size={16} /> Team overview
          <span className="nav-count">{workspace.members.length}</span>
        </Button>
        <Button
          variant="ghost"
          className={`nav-item nav-plans ${page === "plans" ? "active" : ""}`}
          aria-current={page === "plans" ? "page" : undefined}
          onClick={() => setPage("plans")}
        >
          <ClipboardCheck size={16} /> Plan review
        </Button>
        <Button
          variant="ghost"
          className={`nav-item nav-decisions ${
            page === "decisions" ? "active" : ""
          }`}
          aria-current={page === "decisions" ? "page" : undefined}
          onClick={() => setPage("decisions")}
        >
          <CircleHelp size={16} /> Decisions
        </Button>
        <div className="sidebar-bottom">
          <div className="profile">
            <Avatar aria-hidden="true">
              <AvatarFallback>
                {initials(workspace.current_member.name)}
              </AvatarFallback>
            </Avatar>
            <div>
              <strong>{workspace.current_member.name}</strong>
              <span>{coordinator ? "Coordinator" : "Team member"}</span>
            </div>
            {themeButton}
          </div>
        </div>
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <div className="breadcrumb">
            <PageIcon size={15} />
            <span>Workspace</span>
            <span className="slash">/</span>
            <strong>{pageName}</strong>
          </div>
          <Button variant="ghost" size="sm" onClick={signOut}>
            <LogOut size={14} />
            <span>Sign out</span>
          </Button>
        </header>
        <main
          className={`content ${
            page === "session"
              ? "session-page"
              : page === "agent"
                ? "agent-page"
                : ""
          }`}
          id="main-content"
        >
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          {page === "agent" ? (
            <AgentWorkspace
              session={agentSession}
              currentMemberId={workspace.current_member.id}
            />
          ) : page === "session" && selectedSessionId ? (
            <SessionRoom
              sessionId={selectedSessionId}
              workspace={workspace}
              coordinator={coordinator}
              onOpenDelivery={() => setPage("plans")}
              onOpenAgent={() => {
                setAgentSessionId(selectedSessionId);
                setPage("agent");
              }}
              onStartFromIdea={(idea) => {
                setSourceIdea(idea);
                setNewSessionOpen(true);
              }}
            />
          ) : page === "team" ? (
            <TeamOverview
              workspace={workspace}
              claims={claims}
              handoffs={handoffs}
              refreshVersion={refreshVersion}
              onRefresh={refresh}
              onTaskSelect={setSelectedTaskId}
            />
          ) : page === "plans" ? (
            <PlanReview
              members={workspace.members}
              coordinator={coordinator}
              refreshVersion={refreshVersion}
              onTaskSelect={setSelectedTaskId}
            />
          ) : (
            <DecisionQueue
              coordinator={coordinator}
              onTaskSelect={setSelectedTaskId}
            />
          )}
        </main>
      </div>
      <TaskDetails
        taskId={selectedTaskId}
        members={workspace.members}
        coordinator={coordinator}
        currentMemberId={workspace.current_member.id}
        onChanged={refresh}
        onClose={() => setSelectedTaskId(null)}
      />
      <NewSessionDialog
        open={newSessionOpen}
        workspace={workspace}
        sourceIdea={sourceIdea}
        onOpenChange={(open) => {
          setNewSessionOpen(open);
          if (!open) setSourceIdea(null);
        }}
        onCreated={(created: CollaborationSession) => {
          setSessions((current) => [
            created.session,
            ...current.filter((item) => item.id !== created.session.id),
          ]);
          setSelectedSessionId(created.session.id);
          setPage("session");
        }}
      />
    </div>
  );
}
