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
  Copy,
  Loader2,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  X,
} from "lucide-react";

import AgentConnections, { ConnectCodex } from "@/components/AgentConnections";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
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
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api } from "@/lib/api";
import type {
  ClaimSummary,
  Invitation,
  ReviewHandoffSummary,
  Workspace,
} from "@/lib/contracts";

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

export function TeamOverview({
  workspace,
  claims,
  handoffs,
  refreshVersion,
  onRefresh,
  onTaskSelect,
}: {
  workspace: Workspace;
  claims: ClaimSummary[];
  handoffs: ReviewHandoffSummary[];
  refreshVersion: number;
  onRefresh: () => Promise<void>;
  onTaskSelect: (taskId: string) => void;
}) {
  const coordinator = workspace.current_member.role === "coordinator";
  const [activeView, setActiveView] = useState<"members" | "activity">(
    "members",
  );
  const [memberQuery, setMemberQuery] = useState("");
  const [roleFilter, setRoleFilter] = useState<
    "all" | "coordinator" | "member"
  >("all");
  const [invitations, setInvitations] = useState<Invitation[]>([]);
  const [inviting, setInviting] = useState(false);
  const [inviteLink, setInviteLink] = useState("");
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const tabListRef = useRef<HTMLDivElement>(null);
  const tabsReady = useRef(false);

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
    if (!coordinator) {
      setInvitations([]);
      return;
    }
    api<Invitation[]>("/invitations")
      .then(setInvitations)
      .catch((reason: Error) => setError(reason.message));
  }, [coordinator, refreshVersion]);

  async function refresh() {
    setBusy(true);
    setError("");
    try {
      await onRefresh();
    } catch (reason) {
      setError((reason as Error).message);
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
      setInvitations(await api<Invitation[]>("/invitations"));
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function revoke(id: string) {
    setBusy(true);
    setError("");
    try {
      await api(`/invitations/${id}`, "DELETE");
      setInvitations(await api<Invitation[]>("/invitations"));
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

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
  const errorNotice = error && (
    <p className="error" role="alert">
      {error}
    </p>
  );

  return (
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
            onClick={refresh}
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
          <section aria-labelledby="members-heading" className="team-section">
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
                  onChange={(event) => setMemberQuery(event.target.value)}
                  placeholder="Search members"
                />
              </label>
              <Select
                value={roleFilter}
                onValueChange={(value) =>
                  setRoleFilter(value as "all" | "coordinator" | "member")
                }
              >
                <SelectTrigger aria-label="Filter members by role">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All roles</SelectItem>
                  <SelectItem value="coordinator">Coordinator</SelectItem>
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
                                {member.id === workspace.current_member.id && (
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
                              onClick={() => onTaskSelect(claim.task.id)}
                            >
                              <span>{claim.task.linear_identifier}</span>
                              {claim.task.title}
                            </Button>
                          ) : handoff ? (
                            <Button
                              variant="ghost"
                              className="task-link"
                              onClick={() => onTaskSelect(handoff.task.id)}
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
                      <TableCell colSpan={4} className="empty-table-cell">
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
            members={workspace.members}
            claims={claims}
            refreshVersion={refreshVersion}
            onTaskSelect={onTaskSelect}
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
                  onFocus={(event) => event.currentTarget.select()}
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
    </>
  );
}
