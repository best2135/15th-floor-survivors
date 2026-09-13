import { ExternalLink, Link2, RefreshCw, TerminalSquare } from "lucide-react";
import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { CollaborationSessionSummary } from "@/lib/contracts";
import {
  connectT3,
  t3ThreadUrl,
  type T3Connection,
  type T3ThreadLink,
} from "@/lib/t3";

const URL_KEY = "team-workspace:t3-environment-url";
const LINK_KEY = "team-workspace:t3-thread-links";
const DEFAULT_URL = "http://localhost:41235";
const LOOPBACK_HOSTS = new Set(["127.0.0.1", "localhost", "[::1]"]);

function environmentUrl(value: string) {
  const url = new URL(value.trim());
  const loopback = LOOPBACK_HOSTS.has(url.hostname);
  if (url.protocol !== "https:" && !(url.protocol === "http:" && loopback)) {
    throw new Error("Use HTTPS, or an HTTP loopback address on this computer.");
  }
  if (loopback && LOOPBACK_HOSTS.has(window.location.hostname)) {
    url.hostname = window.location.hostname;
  }
  return url.origin;
}

function storedLink(sessionId: string | undefined): T3ThreadLink | null {
  if (!sessionId) return null;
  try {
    const value = JSON.parse(localStorage.getItem(LINK_KEY) || "{}")[sessionId];
    if (
      typeof value?.environmentUrl !== "string" ||
      typeof value?.environmentId !== "string" ||
      typeof value?.threadId !== "string" ||
      typeof value?.threadTitle !== "string"
    ) {
      return null;
    }
    return value;
  } catch {
    return null;
  }
}

function saveLink(sessionId: string, link: T3ThreadLink) {
  let links: Record<string, T3ThreadLink> = {};
  try {
    links = JSON.parse(localStorage.getItem(LINK_KEY) || "{}");
  } catch {
    // Replace invalid local data with this verified link.
  }
  localStorage.setItem(
    LINK_KEY,
    JSON.stringify({ ...links, [sessionId]: link }),
  );
}

export function AgentWorkspace({
  session,
}: {
  session?: CollaborationSessionSummary | null;
}) {
  const initial = environmentUrl(localStorage.getItem(URL_KEY) || DEFAULT_URL);
  const initialLink = storedLink(session?.id);
  const [draftUrl, setDraftUrl] = useState(initial);
  const [url, setUrl] = useState(initial);
  const [frameUrl, setFrameUrl] = useState(
    initialLink ? t3ThreadUrl(initialLink) : initial,
  );
  const [link, setLink] = useState(initialLink);
  const [connection, setConnection] = useState<T3Connection | null>(null);
  const [token, setToken] = useState("");
  const [selectedThreadId, setSelectedThreadId] = useState(
    initialLink?.threadId || "",
  );
  const [reload, setReload] = useState(0);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const next = storedLink(session?.id);
    setLink(next);
    setSelectedThreadId(next?.threadId || "");
    setFrameUrl(next ? t3ThreadUrl(next) : url);
  }, [session?.id, url]);

  useEffect(() => {
    const savedToken = sessionStorage.getItem(`${URL_KEY}:${url}`);
    if (!savedToken) {
      setConnection(null);
      return;
    }
    connectT3(url, savedToken)
      .then(setConnection)
      .catch(() => {
        sessionStorage.removeItem(`${URL_KEY}:${url}`);
        setConnection(null);
      });
  }, [url]);

  function connectEnvironment() {
    try {
      const next = environmentUrl(draftUrl);
      localStorage.setItem(URL_KEY, next);
      setDraftUrl(next);
      setUrl(next);
      setFrameUrl(next);
      setLoaded(false);
      setReload((value) => value + 1);
      setError("");
    } catch (reason) {
      setError((reason as Error).message);
    }
  }

  async function connectApi() {
    if (!token.trim()) return;
    setBusy(true);
    setError("");
    try {
      const next = await connectT3(url, token.trim());
      sessionStorage.setItem(`${URL_KEY}:${url}`, token.trim());
      setConnection(next);
      setToken("");
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function refreshApi() {
    const savedToken = sessionStorage.getItem(`${URL_KEY}:${url}`);
    if (!savedToken) return;
    setBusy(true);
    setError("");
    try {
      setConnection(await connectT3(url, savedToken));
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function linkSession() {
    if (!session || !connection || !selectedThreadId) return;
    const thread = connection.threads.find(
      (item) => item.id === selectedThreadId,
    );
    if (!thread) return;
    const next = {
      environmentUrl: url,
      environmentId: connection.environmentId,
      threadId: thread.id,
      threadTitle: thread.title,
    };
    saveLink(session.id, next);
    setLink(next);
    setFrameUrl(t3ThreadUrl(next));
    setLoaded(false);
    setReload((value) => value + 1);
  }

  const projectById = new Map(
    connection?.projects.map((project) => [project.id, project.title]) || [],
  );

  return (
    <div className="agent-workspace-page">
      <header className="agent-workspace-header">
        <div>
          <div className="agent-workspace-title">
            <TerminalSquare size={18} />
            <h1>Agent workspace</h1>
            <Badge variant="outline">T3 Code</Badge>
            {link && <Badge className="status-joined">Session linked</Badge>}
          </div>
          <p>
            {session
              ? `Connect “${session.title}” to a private T3 thread on this computer.`
              : "Your private Codex threads, terminals, worktrees, diffs, and checkpoints stay on this computer."}
          </p>
        </div>
        <Button
          variant="secondary"
          size="sm"
          onClick={() => window.open(frameUrl, "_blank", "noopener,noreferrer")}
        >
          Open separately <ExternalLink size={14} />
        </Button>
      </header>
      <div className="agent-workspace-controls">
        <div className="agent-workspace-connection">
          <Input
            aria-label="T3 Code environment URL"
            value={draftUrl}
            onChange={(event) => setDraftUrl(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") connectEnvironment();
            }}
          />
          <Button variant="secondary" onClick={connectEnvironment}>
            Connect
          </Button>
          <Button
            variant="ghost"
            size="icon"
            aria-label="Reload Agent workspace"
            onClick={() => {
              setLoaded(false);
              setReload((value) => value + 1);
            }}
          >
            <RefreshCw size={15} />
          </Button>
          <Badge variant="outline" className={loaded ? "status-joined" : ""}>
            {loaded ? "Opened" : "Loading"}
          </Badge>
        </div>
        {session && !connection && (
          <div className="t3-api-connect">
            <Input
              type="password"
              aria-label="T3 bridge token"
              placeholder="Paste a local T3 bridge token"
              value={token}
              onChange={(event) => setToken(event.target.value)}
            />
            <Button disabled={busy || !token.trim()} onClick={connectApi}>
              Link T3 API
            </Button>
          </div>
        )}
        {session && connection && (
          <div className="t3-session-link">
            <Select
              value={selectedThreadId}
              onValueChange={setSelectedThreadId}
            >
              <SelectTrigger aria-label="T3 thread">
                <SelectValue placeholder="Choose a T3 thread" />
              </SelectTrigger>
              <SelectContent>
                {connection.threads.map((thread) => (
                  <SelectItem key={thread.id} value={thread.id}>
                    {thread.title} ·{" "}
                    {projectById.get(thread.projectId) || "Project"}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button
              disabled={!selectedThreadId}
              onClick={linkSession}
              variant="secondary"
            >
              <Link2 size={14} /> Link session
            </Button>
            <Button
              variant="ghost"
              size="icon"
              aria-label="Refresh T3 threads"
              disabled={busy}
              onClick={refreshApi}
            >
              <RefreshCw size={15} />
            </Button>
            {connection.threads.length === 0 && (
              <span>Create a thread in T3, then refresh.</span>
            )}
          </div>
        )}
        {error && (
          <p className="agent-workspace-error error" role="alert">
            {error}
          </p>
        )}
      </div>
      <div className="agent-workspace-frame">
        <iframe
          key={`${frameUrl}-${reload}`}
          src={frameUrl}
          title="Local T3 Code agent workspace"
          sandbox="allow-scripts allow-same-origin allow-forms allow-downloads allow-popups allow-popups-to-escape-sandbox"
          allow="clipboard-read; clipboard-write; fullscreen"
          onLoad={() => setLoaded(true)}
        />
      </div>
      <p className="agent-workspace-note">
        {connection
          ? "The Session link and T3 token stay on this device."
          : "For Session linking, run "}
        {!connection && (
          <code>
            npx t3@0.0.40 auth session issue --ttl 8h --label &quot;15th
            Floor&quot; --token-only
          </code>
        )}
      </p>
    </div>
  );
}
