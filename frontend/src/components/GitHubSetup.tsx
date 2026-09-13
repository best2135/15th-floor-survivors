import { useEffect, useState, type FormEvent } from "react";
import { Check, Loader2 } from "lucide-react";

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
import { api } from "@/lib/api";
import type { Member } from "@/lib/contracts";

type Collaborator = { id: string; login: string };
type Repository = {
  id: string;
  name: string;
  url: string;
  default_branch: string;
  required_checks: string[];
  required_checks_known: boolean;
};
type Connection = {
  connected: boolean;
  repository: Repository | null;
  mappings: {
    member_id: string;
    github_user_id: string;
    github_login: string;
  }[];
};

export function GitHubSetup({
  members,
  coordinator,
}: {
  members: Member[];
  coordinator: boolean;
}) {
  const [connection, setConnection] = useState<Connection | null>(null);
  const [repository, setRepository] = useState("");
  const [token, setToken] = useState("");
  const [inspection, setInspection] = useState<{
    repository: Repository;
    collaborators: Collaborator[];
  } | null>(null);
  const [mappings, setMappings] = useState<Record<string, string>>({});
  const [reconnecting, setReconnecting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api<Connection>("/github/connection")
      .then(setConnection)
      .catch((reason: Error) => setError(reason.message));
  }, []);

  async function inspect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const result = await api<{
        repository: Repository;
        collaborators: Collaborator[];
      }>("/github/inspect", "POST", { token, repository });
      setInspection(result);
      setMappings(
        Object.fromEntries(
          members.map((member) => {
            const names = [
              member.email.split("@")[0],
              member.name.replaceAll(" ", ""),
            ].map((value) => value.toLowerCase());
            const collaborator = result.collaborators.find((candidate) =>
              names.includes(candidate.login.toLowerCase()),
            );
            return [member.id, collaborator?.id || ""];
          }),
        ),
      );
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function connect() {
    setBusy(true);
    setError("");
    try {
      const result = await api<Connection>("/github/connection", "POST", {
        token,
        repository,
        mappings: members.map((member) => ({
          member_id: member.id,
          github_user_id: mappings[member.id],
        })),
      });
      setConnection(result);
      setToken("");
      setInspection(null);
      setReconnecting(false);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (connection?.connected && !reconnecting) {
    return (
      <div className="linear-connected github-connected">
        <Badge variant="outline" className="status-pill status-joined">
          GitHub connected
        </Badge>
        <a href={connection.repository?.url} target="_blank" rel="noreferrer">
          {connection.repository?.name}
        </a>
        <span className="connection-count">
          {connection.mappings.length}{" "}
          {connection.mappings.length === 1 ? "member" : "members"} mapped
        </span>
        {coordinator && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setReconnecting(true)}
          >
            Reconnect
          </Button>
        )}
      </div>
    );
  }

  return (
    <Card className="linear-setup-card github-setup-card">
      <CardHeader>
        <CardTitle>Connect GitHub</CardTitle>
        <CardDescription>
          Use a fine-grained token restricted to the project repository. It is
          encrypted and stays on the server.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {coordinator ? (
          <form className="linear-setup" onSubmit={inspect}>
            <label>
              Repository
              <Input
                aria-label="Repository"
                value={repository}
                onChange={(event) => setRepository(event.target.value)}
                placeholder="owner/repository"
                pattern="[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"
                required
              />
            </label>
            <label>
              Fine-grained token
              <Input
                aria-label="Fine-grained token"
                type="password"
                value={token}
                onChange={(event) => setToken(event.target.value)}
                minLength={20}
                maxLength={256}
                autoComplete="off"
                required
              />
              <span className="field-help">
                Read-only repository permissions: Actions, Administration,
                Commit statuses, and Pull requests. Metadata is automatic.
              </span>
            </label>
            <Button type="submit" variant="secondary" disabled={busy}>
              {busy && <Loader2 className="spin" />}Load repository
            </Button>
            {inspection && (
              <div className="linear-mapping">
                <p className="field-help">
                  {inspection.repository.name} ·{" "}
                  {!inspection.repository.required_checks_known
                    ? "Required-check policy unavailable"
                    : inspection.repository.required_checks.length
                      ? `${inspection.repository.required_checks.length} required checks`
                      : "No required checks"}
                </p>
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
                        <SelectValue placeholder="Map a GitHub collaborator" />
                      </SelectTrigger>
                      <SelectContent>
                        {inspection.collaborators.map((collaborator) => (
                          <SelectItem
                            key={collaborator.id}
                            value={collaborator.id}
                          >
                            @{collaborator.login}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </label>
                ))}
                <Button
                  type="button"
                  disabled={
                    busy || members.some((member) => !mappings[member.id])
                  }
                  onClick={connect}
                >
                  <Check size={15} /> Connect repository
                </Button>
              </div>
            )}
          </form>
        ) : (
          <p className="field-help">
            Your coordinator needs to connect the project repository.
          </p>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </CardContent>
    </Card>
  );
}
