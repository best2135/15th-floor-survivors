import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import {
  ArrowRight,
  Check,
  CircleHelp,
  ClipboardCheck,
  Copy,
  Layers2,
  Loader2,
  LogOut,
  Moon,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Sun,
  Users,
  X,
} from "lucide-react";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Field,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

import { api } from "@/lib/api";
import { LoginForm } from "@/components/login-form";
import AgentConnections, { ConnectCodex } from "@/components/AgentConnections";
import { DecisionQueue } from "@/components/DecisionQueue";
import { PlanReview } from "@/components/PlanReview";
import {
  TaskDetails,
  type ClaimSummary,
  type ReviewHandoffSummary,
} from "@/components/TaskDetails";

type Member = {
  id: string;
  name: string;
  email: string;
  role: "coordinator" | "member";
};
type Workspace = { name: string; current_member: Member; members: Member[] };
type Invitation = { id: string; email: string; expires_at: string };

function MemberAvatar({ name }: { name: string }) {
  return (
    <Avatar aria-hidden="true">
      <AvatarFallback>
        {name
          .split(" ")
          .map((part) => part[0])
          .slice(0, 2)
          .join("")
          .toUpperCase()}
      </AvatarFallback>
    </Avatar>
  );
}

function moveTabPill(list: HTMLDivElement, animate: boolean) {
  const pill = list.querySelector<HTMLElement>(".t-tabs-pill");
  const active = list.querySelector<HTMLElement>(
    '[role="tab"][aria-selected="true"]',
  );
  if (!pill || !active) return;
  if (!animate) pill.style.transition = "none";
  pill.style.transform = `translateX(${active.offsetLeft}px)`;
  pill.style.width = `${active.offsetWidth}px`;
  if (!animate) {
    void pill.offsetWidth;
    pill.style.removeProperty("transition");
  }
}

export default function App() {
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [mode, setMode] = useState<
    "loading" | "welcome" | "setup" | "login" | "invite" | "join" | "error"
  >("loading");
  const [setupRequired, setSetupRequired] = useState(false);
  const [joinToken, setJoinToken] = useState(() =>
    location.pathname === "/join" ? location.hash.slice(1) : "",
  );
  const [theme, setTheme] = useState(
    () => localStorage.getItem("theme") || "dark",
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [inviting, setInviting] = useState(false);
  const [invitations, setInvitations] = useState<Invitation[]>([]);
  const [inviteLink, setInviteLink] = useState("");
  const [copied, setCopied] = useState(false);
  const [claims, setClaims] = useState<ClaimSummary[]>([]);
  const [activityVersion, setActivityVersion] = useState(0);
  const [handoffs, setHandoffs] = useState<ReviewHandoffSummary[]>([]);
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [page, setPage] = useState<"team" | "plans" | "decisions">("team");
  const [activeView, setActiveView] = useState<"members" | "activity">(
    "members",
  );
  const [memberQuery, setMemberQuery] = useState("");
  const [roleFilter, setRoleFilter] = useState<
    "all" | "coordinator" | "member"
  >("all");
  const tabListRef = useRef<HTMLDivElement>(null);
  const tabsReady = useRef(false);
  const coordinator = workspace?.current_member.role === "coordinator";

  useLayoutEffect(() => {
    if (!tabListRef.current) return;
    const frame = requestAnimationFrame(() => {
      if (!tabListRef.current) return;
      moveTabPill(tabListRef.current, tabsReady.current);
      tabsReady.current = true;
    });
    return () => cancelAnimationFrame(frame);
  }, [activeView, workspace]);

  useEffect(() => {
    function updateTabPill() {
      if (tabListRef.current) moveTabPill(tabListRef.current, false);
    }
    window.addEventListener("resize", updateTabPill);
    return () => window.removeEventListener("resize", updateTabPill);
  }, []);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    localStorage.setItem("theme", theme);
  }, [theme]);

  async function refresh() {
    const current = await api<Workspace>("/workspace");
    const [nextInvitations, nextClaims, nextHandoffs] = await Promise.all([
      current.current_member.role === "coordinator"
        ? api<Invitation[]>("/invitations")
        : Promise.resolve([]),
      api<ClaimSummary[]>("/claims"),
      api<ReviewHandoffSummary[]>("/review-handoffs"),
    ]);
    setWorkspace(current);
    setInvitations(nextInvitations);
    setClaims(nextClaims);
    setActivityVersion((current) => current + 1);
    setHandoffs(nextHandoffs);
  }

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const status = await api<{ required: boolean }>("/setup");
        if (!active) return;
        setSetupRequired(status.required);
        if (joinToken) {
          setMode("join");
          return;
        }
        const response = await fetch("/api/workspace", {
          credentials: "include",
        });
        if (!active) return;
        if (response.status === 401) {
          if (location.pathname === "/login") setMode("login");
          else if (location.pathname === "/join") setMode("invite");
          else if (location.pathname === "/signup") setMode("welcome");
          else if (location.pathname === "/create-workspace" && status.required)
            setMode("setup");
          else {
            if (location.pathname === "/create-workspace") {
              setError("This server already has a workspace.");
            }
            setMode(status.required ? "welcome" : "login");
          }
          return;
        }
        if (!response.ok)
          throw new Error("Could not load your workspace. Please retry.");
        await refresh();
      } catch (e) {
        if (active) {
          setError((e as Error).message);
          setMode("error");
        }
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [joinToken]);

  function showAuth(
    next: "welcome" | "setup" | "login" | "invite",
    path: string,
  ) {
    setError("");
    history.replaceState(null, "", path);
    setMode(next);
  }

  async function authenticate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    const values = Object.fromEntries(new FormData(event.currentTarget));
    let authenticated = false;
    try {
      await api(
        mode === "setup" ? "/setup" : mode === "join" ? "/join" : "/login",
        "POST",
        mode === "join" ? { ...values, token: joinToken } : values,
      );
      authenticated = true;
      history.replaceState(null, "", "/");
      await refresh();
    } catch (e) {
      if (authenticated) setMode("error");
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function useInvitation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = String(
      new FormData(event.currentTarget).get("invitation") || "",
    ).trim();
    let token = value;
    try {
      const url = new URL(value);
      if (url.origin !== location.origin || url.pathname !== "/join") {
        throw new Error();
      }
      token = url.hash.slice(1);
    } catch {
      if (value.includes("://")) token = "";
    }
    if (!/^[A-Za-z0-9_-]{32,128}$/.test(token)) {
      setError("Paste the invitation link sent by your coordinator.");
      return;
    }
    setJoinToken(token);
    setError("");
    history.replaceState(null, "", `/join#${token}`);
    setMode("join");
  }

  async function createInvitation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const result = await api<{ token: string }>(
        "/invitations",
        "POST",
        Object.fromEntries(new FormData(event.currentTarget)),
      );
      setInviteLink(`${location.origin}/join#${result.token}`);
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function revoke(id: string) {
    setBusy(true);
    setError("");
    try {
      await api(`/invitations/${id}`, "DELETE");
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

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
  const errorNotice = error && (
    <p className="error" role="alert">
      {error}
    </p>
  );

  if (!workspace)
    return (
      <div className="auth-page">
        <div className="auth-top">
          <span className="brand">
            <Layers2 size={20} /> Team workspace
          </span>
          {themeButton}
        </div>
        {mode === "loading" ? (
          <div className="status" role="status">
            <Loader2 className="spin" /> Loading your workspace…
          </div>
        ) : mode === "error" ? (
          <div className="auth-form">
            {errorNotice}
            <Button onClick={() => location.reload()}>Retry connection</Button>
          </div>
        ) : mode === "welcome" || mode === "login" ? (
          <div className="login-shell auth-access-shell">
            <Tabs
              value={mode === "login" ? "signin" : "signup"}
              onValueChange={(value) =>
                value === "signin"
                  ? showAuth("login", "/login")
                  : showAuth("welcome", "/signup")
              }
            >
              <TabsList className="auth-mode-tabs">
                <TabsTrigger value="signin">Sign in</TabsTrigger>
                <TabsTrigger value="signup">Sign up</TabsTrigger>
              </TabsList>
              <TabsContent value="signin">
                <LoginForm onSubmit={authenticate} busy={busy} error={error} />
              </TabsContent>
              <TabsContent value="signup">
                <Card>
                  <CardHeader>
                    <CardTitle>
                      <h1>Sign up</h1>
                    </CardTitle>
                    <CardDescription>
                      Create the first workspace or join one with an invitation.
                    </CardDescription>
                  </CardHeader>
                  <CardContent>
                    <FieldGroup>
                      <Field>
                        <Button
                          onClick={() => showAuth("setup", "/create-workspace")}
                          disabled={!setupRequired}
                        >
                          Create workspace
                        </Button>
                        <FieldDescription>
                          {setupRequired
                            ? "Become the coordinator of this new workspace."
                            : "Workspace creation is complete. Sign in or join with an invitation."}
                        </FieldDescription>
                      </Field>
                      <Field>
                        <Button
                          variant="secondary"
                          onClick={() => showAuth("invite", "/join")}
                        >
                          Join workspace
                        </Button>
                        <FieldDescription>
                          Use the invitation sent by your coordinator.
                        </FieldDescription>
                      </Field>
                      {errorNotice}
                    </FieldGroup>
                  </CardContent>
                </Card>
              </TabsContent>
            </Tabs>
          </div>
        ) : mode === "invite" ? (
          <div className="login-shell">
            <Card>
              <CardHeader>
                <CardTitle>
                  <h1>Join a workspace</h1>
                </CardTitle>
                <CardDescription>
                  Paste the private invitation link your coordinator sent you.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={useInvitation}>
                  <FieldGroup>
                    <Field>
                      <FieldLabel htmlFor="invitation-link">
                        Invitation link
                      </FieldLabel>
                      <Input
                        id="invitation-link"
                        name="invitation"
                        placeholder={`${location.origin}/join#…`}
                        autoFocus
                        required
                      />
                    </Field>
                    {errorNotice}
                    <Field>
                      <Button type="submit">
                        Continue <ArrowRight size={16} />
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        onClick={() => showAuth("welcome", "/signup")}
                      >
                        Back to access options
                      </Button>
                    </Field>
                  </FieldGroup>
                </form>
              </CardContent>
            </Card>
          </div>
        ) : (
          <div className="login-shell">
            <Card>
              <CardHeader>
                <CardTitle>
                  <h1>
                    {mode === "setup"
                      ? "Create a workspace"
                      : "Create your member account"}
                  </h1>
                </CardTitle>
                <CardDescription>
                  {mode === "setup"
                    ? "First-time setup creates the coordinator account."
                    : "Your invitation already identifies the workspace and email."}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={authenticate}>
                  <FieldGroup>
                    {mode === "setup" && (
                      <Field>
                        <FieldLabel htmlFor="workspace-name">
                          Workspace name
                        </FieldLabel>
                        <Input
                          id="workspace-name"
                          name="workspace_name"
                          required
                          maxLength={80}
                          placeholder="e.g. 15th Floor"
                          autoFocus
                        />
                      </Field>
                    )}
                    <Field>
                      <FieldLabel htmlFor="account-name">Your name</FieldLabel>
                      <Input
                        id="account-name"
                        name="name"
                        required
                        maxLength={80}
                        autoComplete="name"
                      />
                    </Field>
                    {mode === "setup" && (
                      <Field>
                        <FieldLabel htmlFor="account-email">Email</FieldLabel>
                        <Input
                          id="account-email"
                          type="email"
                          name="email"
                          required
                          autoComplete="email"
                        />
                      </Field>
                    )}
                    <Field>
                      <FieldLabel htmlFor="account-password">
                        Password
                      </FieldLabel>
                      <Input
                        id="account-password"
                        type="password"
                        name="password"
                        required
                        minLength={12}
                        maxLength={128}
                        autoComplete="new-password"
                      />
                      <FieldDescription>
                        Use at least 12 characters. A passphrase works well.
                      </FieldDescription>
                    </Field>
                    {mode === "setup" && (
                      <Field>
                        <FieldLabel htmlFor="setup-key">Setup key</FieldLabel>
                        <Input
                          id="setup-key"
                          type="password"
                          name="setup_key"
                          required
                          minLength={32}
                          autoComplete="off"
                        />
                        <FieldDescription>
                          Use the key configured by this workspace operator.
                        </FieldDescription>
                      </Field>
                    )}
                    {errorNotice}
                    <Field>
                      <Button type="submit" disabled={busy}>
                        {busy && <Loader2 className="spin" />}
                        {mode === "setup"
                          ? "Create workspace"
                          : "Create member account"}
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        onClick={() => {
                          setJoinToken("");
                          showAuth("welcome", "/signup");
                        }}
                      >
                        Back to access options
                      </Button>
                    </Field>
                  </FieldGroup>
                </form>
              </CardContent>
            </Card>
          </div>
        )}
      </div>
    );

  const seats = 3 - workspace.members.length - invitations.length;
  const normalizedMemberQuery = memberQuery.trim().toLowerCase();
  const filteredMembers = workspace.members.filter(
    (member) =>
      (roleFilter === "all" || member.role === roleFilter) &&
      (!normalizedMemberQuery ||
        member.name.toLowerCase().includes(normalizedMemberQuery) ||
        member.email.toLowerCase().includes(normalizedMemberQuery)),
  );
  const activeClaimByMember = new Map(
    claims.map((claim) => [claim.member_id, claim]),
  );
  const reviewByMember = new Map(
    [...handoffs].reverse().map((handoff) => [handoff.member_id, handoff]),
  );
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="workspace-brand">
          <span className="workspace-icon">
            <Layers2 size={16} />
          </span>
          <strong>{workspace.name}</strong>
        </div>
        <div className="sidebar-section">Workspace</div>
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
            <MemberAvatar name={workspace.current_member.name} />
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
            {page === "team" ? (
              <Users size={15} />
            ) : page === "plans" ? (
              <ClipboardCheck size={15} />
            ) : (
              <CircleHelp size={15} />
            )}
            <span>Workspace</span>
            <span className="slash">/</span>
            <strong>
              {page === "team"
                ? "Team overview"
                : page === "plans"
                  ? "Plan review"
                  : "Decision queue"}
            </strong>
          </div>
          <Button
            variant="ghost"
            size="sm"
            onClick={async () => {
              setError("");
              try {
                await api("/logout", "POST");
                setWorkspace(null);
                showAuth("login", "/login");
              } catch (e) {
                setError((e as Error).message);
              }
            }}
          >
            <LogOut size={14} />
            <span>Sign out</span>
          </Button>
        </header>
        <main className="content" id="main-content">
          {page === "team" ? (
            <>
              <div className="page-heading">
                <div>
                  <h1>Team overview</h1>
                </div>
                <div className="heading-actions">
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label="Refresh team"
                    disabled={busy}
                    onClick={async () => {
                      setBusy(true);
                      setError("");
                      try {
                        await refresh();
                      } catch (e) {
                        setError((e as Error).message);
                      } finally {
                        setBusy(false);
                      }
                    }}
                  >
                    <RefreshCw size={15} className={busy ? "spin" : ""} />
                  </Button>
                  <ConnectCodex />
                  {coordinator && (
                    <Button
                      size="sm"
                      disabled={workspace.members.length >= 3}
                      onClick={() => {
                        setInviteLink("");
                        setCopied(false);
                        setError("");
                        setInviting(true);
                      }}
                    >
                      <Plus size={15} />
                      Invite member
                    </Button>
                  )}
                </div>
              </div>
              {!inviting && errorNotice}
              <Tabs
                value={activeView}
                onValueChange={(value) =>
                  setActiveView(value as "members" | "activity")
                }
                className="overview-tabs"
              >
                <TabsList ref={tabListRef} className="t-tabs">
                  <span className="t-tabs-pill" aria-hidden="true" />
                  <TabsTrigger value="members" className="t-tab">
                    Members
                  </TabsTrigger>
                  <TabsTrigger value="activity" className="t-tab">
                    Activity
                  </TabsTrigger>
                </TabsList>
                <TabsContent value="members">
                  <section
                    aria-labelledby="members-heading"
                    className="team-section"
                  >
                    <div className="section-header">
                      <h2 id="members-heading">
                        Team members <span>{workspace.members.length}</span>
                      </h2>
                      <span>{workspace.members.length} of 3 seats filled</span>
                    </div>
                    <div className="table-toolbar">
                      <label className="table-search">
                        <Search size={15} aria-hidden="true" />
                        <span className="sr-only">Search members</span>
                        <Input
                          type="search"
                          value={memberQuery}
                          onChange={(event) =>
                            setMemberQuery(event.target.value)
                          }
                          placeholder="Search members"
                        />
                      </label>
                      <Select
                        value={roleFilter}
                        onValueChange={(value) =>
                          setRoleFilter(
                            value as "all" | "coordinator" | "member",
                          )
                        }
                      >
                        <SelectTrigger aria-label="Filter members by role">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="all">All roles</SelectItem>
                          <SelectItem value="coordinator">
                            Coordinator
                          </SelectItem>
                          <SelectItem value="member">Member</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                    <div className="data-table">
                      <Table aria-label="Team members">
                        <TableHeader>
                          <TableRow>
                            <TableHead>Member</TableHead>
                            <TableHead>Role</TableHead>
                            <TableHead>Current work</TableHead>
                            <TableHead>Status</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {filteredMembers.map((member) => {
                            const claim = activeClaimByMember.get(member.id);
                            const handoff = reviewByMember.get(member.id);
                            return (
                              <TableRow key={member.id}>
                                <TableCell>
                                  <div className="member-person">
                                    <MemberAvatar name={member.name} />
                                    <div>
                                      <strong>
                                        {member.name}
                                        {member.id ===
                                          workspace.current_member.id && (
                                          <span className="you">You</span>
                                        )}
                                      </strong>
                                      <span>{member.email}</span>
                                    </div>
                                  </div>
                                </TableCell>
                                <TableCell>
                                  <Badge
                                    variant="outline"
                                    className={`role-pill role-${member.role}`}
                                  >
                                    {member.role === "coordinator" && (
                                      <ShieldCheck size={11} />
                                    )}
                                    {member.role === "coordinator"
                                      ? "Coordinator"
                                      : "Member"}
                                  </Badge>
                                </TableCell>
                                <TableCell>
                                  {claim ? (
                                    <Button
                                      variant="ghost"
                                      className="task-link"
                                      onClick={() =>
                                        setSelectedTaskId(claim.task.id)
                                      }
                                    >
                                      <span>
                                        {claim.task.linear_identifier}
                                      </span>
                                      {claim.task.title}
                                    </Button>
                                  ) : handoff ? (
                                    <Button
                                      variant="ghost"
                                      className="task-link"
                                      onClick={() =>
                                        setSelectedTaskId(handoff.task.id)
                                      }
                                    >
                                      <span>PR #{handoff.pull_number}</span>
                                      {handoff.task.title}
                                    </Button>
                                  ) : (
                                    <span className="muted">Unclaimed</span>
                                  )}
                                </TableCell>
                                <TableCell>
                                  <Badge
                                    variant="outline"
                                    className="status-pill status-joined"
                                  >
                                    Joined
                                  </Badge>
                                </TableCell>
                              </TableRow>
                            );
                          })}
                          {filteredMembers.length === 0 && (
                            <TableRow>
                              <TableCell
                                colSpan={4}
                                className="empty-table-cell"
                              >
                                No members match your search and filter.
                              </TableCell>
                            </TableRow>
                          )}
                        </TableBody>
                      </Table>
                      <p className="table-scroll-hint">
                        Scroll horizontally for role and status
                      </p>
                    </div>
                  </section>
                </TabsContent>
                <TabsContent value="activity">
                  <AgentConnections
                    key={activityVersion}
                    members={workspace.members}
                    claims={claims}
                    onTaskSelect={setSelectedTaskId}
                  />
                </TabsContent>
              </Tabs>
              <div className="workspace-footer">
                <span>
                  <ShieldCheck size={14} />
                  Only invited people can join this workspace.
                </span>
                <span>3 seats · Private workspace</span>
              </div>
            </>
          ) : page === "plans" ? (
            <PlanReview
              key={activityVersion}
              members={workspace.members}
              coordinator={Boolean(coordinator)}
              onTaskSelect={setSelectedTaskId}
            />
          ) : (
            <DecisionQueue
              coordinator={Boolean(coordinator)}
              onTaskSelect={setSelectedTaskId}
            />
          )}
        </main>
      </div>
      <Dialog
        open={inviting}
        onOpenChange={(open) => {
          setInviting(open);
          setError("");
        }}
      >
        <DialogContent className="invite-dialog">
          <DialogHeader>
            <DialogTitle>
              {inviteLink ? "Share invitation" : "Invite a teammate"}
            </DialogTitle>
            <DialogDescription>
              {inviteLink
                ? "Send this private link to your teammate. It can be used once and expires in 48 hours."
                : "Reserve a seat for someone on your team. You’ll get a private link to share with them."}
            </DialogDescription>
          </DialogHeader>
          {inviteLink ? (
            <div className="form-stack">
              <label>
                Invitation link
                <Input
                  value={inviteLink}
                  readOnly
                  onFocus={(e) => e.currentTarget.select()}
                />
              </label>
              <Button
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(inviteLink);
                    setCopied(true);
                  } catch {
                    setError("Select and copy the link above to share it.");
                  }
                }}
              >
                {copied ? <Check /> : <Copy />}
                {copied ? "Copied" : "Copy invitation link"}
              </Button>
              <p className="field-help">
                Save this link before closing. To replace it, revoke the
                invitation and create another.
              </p>
            </div>
          ) : (
            <div className="invite-content">
              <form className="form-stack" onSubmit={createInvitation}>
                <label>
                  Email address
                  <Input
                    name="email"
                    type="email"
                    placeholder="teammate@company.com"
                    required
                    autoFocus
                  />
                </label>
                <div className="invite-foot">
                  <span>{Math.max(0, seats)} seats available</span>
                  <Button type="submit" disabled={busy || seats <= 0}>
                    {busy && <Loader2 className="spin" />}Create invitation
                    <ArrowRight size={15} />
                  </Button>
                </div>
              </form>
              {invitations.length > 0 && (
                <div className="pending-invitations">
                  <h3>Pending invitations</h3>
                  <Table aria-label="Pending invitations">
                    <TableBody>
                      {invitations.map((invitation) => (
                        <TableRow key={invitation.id}>
                          <TableCell>
                            <strong>{invitation.email}</strong>
                            <span>
                              Expires{" "}
                              {new Date(
                                invitation.expires_at,
                              ).toLocaleDateString()}
                            </span>
                          </TableCell>
                          <TableCell>
                            <Badge
                              variant="outline"
                              className="status-pill status-unknown"
                            >
                              Pending
                            </Badge>
                          </TableCell>
                          <TableCell>
                            <Button
                              variant="ghost"
                              size="icon-sm"
                              aria-label={`Revoke invitation for ${invitation.email}`}
                              disabled={busy}
                              onClick={() => revoke(invitation.id)}
                            >
                              <X size={14} />
                            </Button>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
            </div>
          )}
          {errorNotice}
        </DialogContent>
      </Dialog>
      <TaskDetails
        taskId={selectedTaskId}
        members={workspace.members}
        coordinator={Boolean(coordinator)}
        onChanged={refresh}
        onClose={() => setSelectedTaskId(null)}
      />
    </div>
  );
}
