import { useEffect, useState, type FormEvent } from "react";
import {
  ArrowRight,
  Check,
  ChevronDown,
  Copy,
  Layers2,
  Loader2,
  LogOut,
  Moon,
  Plus,
  RefreshCw,
  ShieldCheck,
  Sun,
  Users,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

type Member = {
  id: string;
  name: string;
  email: string;
  role: "coordinator" | "member";
};
type Workspace = { name: string; current_member: Member; members: Member[] };
type Invitation = { id: string; email: string; expires_at: string };

async function api<T>(path: string, method = "GET", body?: object): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        "X-Requested-With": "workspace",
      },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error(
      "Cannot reach your workspace. Check your connection and try again.",
    );
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(
      typeof data?.detail === "string"
        ? data.detail
        : "Check the information entered and try again.",
    );
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

function Avatar({ name, index = 0 }: { name: string; index?: number }) {
  return (
    <span className={`avatar avatar-${index % 3}`} aria-hidden="true">
      {name
        .split(" ")
        .map((n) => n[0])
        .slice(0, 2)
        .join("")
        .toUpperCase()}
    </span>
  );
}

export default function App() {
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [mode, setMode] = useState<
    "loading" | "setup" | "login" | "join" | "error"
  >("loading");
  const [joinToken] = useState(() =>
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
  const coordinator = workspace?.current_member.role === "coordinator";

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    localStorage.setItem("theme", theme);
  }, [theme]);

  async function refresh() {
    const current = await api<Workspace>("/workspace");
    setWorkspace(current);
    setInvitations(
      current.current_member.role === "coordinator"
        ? await api<Invitation[]>("/invitations")
        : [],
    );
  }

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const status = await api<{ required: boolean }>("/setup");
        if (!active) return;
        if (joinToken) {
          setMode("join");
          return;
        }
        if (status.required) {
          setMode("setup");
          return;
        }
        const response = await fetch("/api/workspace", {
          credentials: "include",
        });
        if (!active) return;
        if (response.status === 401) {
          setMode("login");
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
        ) : (
          <div className="auth-form">
            <div className="auth-symbol">
              <Layers2 size={26} strokeWidth={1.5} />
            </div>
            <h1>
              {mode === "setup"
                ? "A place for your team."
                : mode === "join"
                  ? "Your seat is waiting."
                  : "Welcome back."}
            </h1>
            <p className="auth-description">
              {mode === "setup"
                ? "Create your private workspace. Invite your people."
                : mode === "join"
                  ? "Set up your account to join the workspace."
                  : "Sign in to your private team workspace."}
            </p>
            <form onSubmit={authenticate} className="form-stack">
              {mode === "setup" && (
                <label>
                  Workspace name
                  <Input
                    name="workspace_name"
                    required
                    maxLength={80}
                    placeholder="e.g. 15th Floor"
                    autoFocus
                  />
                </label>
              )}
              {mode !== "login" && (
                <label>
                  Your name
                  <Input
                    name="name"
                    required
                    maxLength={80}
                    autoComplete="name"
                  />
                </label>
              )}
              {mode !== "join" && (
                <label>
                  Email
                  <Input
                    type="email"
                    name="email"
                    required
                    autoComplete="email"
                  />
                </label>
              )}
              <label>
                Password
                <Input
                  type="password"
                  name="password"
                  required
                  minLength={12}
                  maxLength={128}
                  autoComplete={
                    mode === "login" ? "current-password" : "new-password"
                  }
                />
              </label>
              {mode !== "login" && (
                <p className="field-help">
                  Use at least 12 characters. A passphrase works well.
                </p>
              )}
              {mode === "setup" && (
                <label>
                  Setup key
                  <Input
                    type="password"
                    name="setup_key"
                    required
                    minLength={32}
                    autoComplete="off"
                  />
                  <span className="field-help">
                    Use the one-time key configured by your workspace operator.
                  </span>
                </label>
              )}
              {errorNotice}
              <Button type="submit" disabled={busy} className="auth-submit">
                {busy ? <Loader2 className="spin" /> : null}
                {mode === "setup"
                  ? "Create workspace"
                  : mode === "join"
                    ? "Join workspace"
                    : "Sign in"}
                {!busy && <ArrowRight size={16} />}
              </Button>
            </form>
            {mode === "login" && (
              <p className="auth-note">
                New to the team? Ask your coordinator for an invitation.
              </p>
            )}
            {mode === "join" && (
              <a className="auth-note" href="/">
                Already a member? Sign in
              </a>
            )}
            <div className="private-note">
              <ShieldCheck size={14} /> Private by invitation
            </div>
          </div>
        )}
        <footer className="auth-footer">
          Good work starts with a connected team.
        </footer>
      </div>
    );

  const seats = 3 - workspace.members.length - invitations.length;
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="workspace-brand">
          <span className="workspace-icon">
            <Layers2 size={16} />
          </span>
          <strong>{workspace.name}</strong>
          <ChevronDown size={13} className="muted" />
        </div>
        <div className="sidebar-section">Workspace</div>
        <a className="nav-item active" href="/" aria-current="page">
          <Users size={16} /> Team overview
          <span className="nav-count">{workspace.members.length}</span>
        </a>
        <div className="sidebar-bottom">
          <span className="private-label">
            <ShieldCheck size={14} /> Private workspace
          </span>
          <div className="profile">
            <Avatar name={workspace.current_member.name} />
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
            <Users size={15} />
            <span>Workspace</span>
            <span className="slash">/</span>
            <strong>Team overview</strong>
          </div>
          <Button
            variant="ghost"
            size="sm"
            onClick={async () => {
              setError("");
              try {
                await api("/logout", "POST");
                setWorkspace(null);
                setMode("login");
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
          <div className="page-heading">
            <div>
              <div className="section-caption">Your workspace</div>
              <h1>Team overview</h1>
              <p>The people building what comes next.</p>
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
              {coordinator && (
                <Button
                  size="sm"
                  disabled={workspace.members.length + invitations.length >= 3}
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
          <section className="welcome-panel">
            <div className="welcome-icon">
              <Users size={23} strokeWidth={1.3} />
            </div>
            <div>
              <h2>
                {workspace.members.length === 3
                  ? "Everyone is here."
                  : "Great work starts with your people."}
              </h2>
              <p>
                {workspace.members.length === 3
                  ? "Your three-person workspace is ready."
                  : "Your workspace is ready. Bring your teammates together in one place."}
              </p>
            </div>
            <span className="seat-badge">
              {workspace.members.length} of 3 joined
            </span>
          </section>
          <section aria-labelledby="members-heading" className="team-section">
            <div className="section-header">
              <h2 id="members-heading">
                Team members <span>{workspace.members.length}</span>
              </h2>
              <span>One team. A shared direction.</span>
            </div>
            <div className="table-heading">
              <span>Member</span>
              <span>Role</span>
              <span>Status</span>
            </div>
            {workspace.members.map((member, index) => (
              <div className="member-row" key={member.id}>
                <div className="member-person">
                  <Avatar name={member.name} index={index} />
                  <div>
                    <strong>
                      {member.name}
                      {member.id === workspace.current_member.id && (
                        <span className="you">You</span>
                      )}
                    </strong>
                    <span>{member.email}</span>
                  </div>
                </div>
                <span className="role">
                  {member.role === "coordinator" ? (
                    <>
                      <ShieldCheck size={13} />
                      Coordinator
                    </>
                  ) : (
                    "Member"
                  )}
                </span>
                <span className="member-status">
                  <span />
                  Joined
                </span>
              </div>
            ))}
            {invitations.map((invitation) => (
              <div className="member-row pending-row" key={invitation.id}>
                <div className="member-person">
                  <span className="avatar vacant">
                    <Users size={17} />
                  </span>
                  <div>
                    <strong>{invitation.email}</strong>
                    <span>
                      Invitation expires{" "}
                      {new Date(invitation.expires_at).toLocaleDateString()}
                    </span>
                  </div>
                </div>
                <span className="role">Member</span>
                <div className="pending-actions">
                  <span>Invited</span>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Revoke invitation for ${invitation.email}`}
                    disabled={busy}
                    onClick={() => revoke(invitation.id)}
                  >
                    <X size={14} />
                  </Button>
                </div>
              </div>
            ))}
            {Array.from({ length: Math.max(0, seats) }, (_, index) => (
              <div className="member-row empty-row" key={index}>
                <div className="member-person">
                  <span className="avatar vacant">
                    <Plus size={16} />
                  </span>
                  <div>
                    <strong>Open seat</strong>
                    <span>A place for your next teammate</span>
                  </div>
                </div>
                <span className="role">—</span>
                {coordinator ? (
                  <button
                    className="text-button"
                    onClick={() => {
                      setInviteLink("");
                      setCopied(false);
                      setError("");
                      setInviting(true);
                    }}
                  >
                    Invite member <ArrowRight size={13} />
                  </button>
                ) : (
                  <span className="muted">Available</span>
                )}
              </div>
            ))}
          </section>
          <div className="workspace-footer">
            <span>
              <ShieldCheck size={14} />
              Only invited people can join this workspace.
            </span>
            <span>3 seats · Private workspace</span>
          </div>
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
              {inviteLink
                ? "An invitation, ready to share."
                : "Bring a teammate in."}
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
                <Button type="submit" disabled={busy}>
                  {busy && <Loader2 className="spin" />}Create invitation
                  <ArrowRight size={15} />
                </Button>
              </div>
            </form>
          )}
          {errorNotice}
        </DialogContent>
      </Dialog>
    </div>
  );
}
