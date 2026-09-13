import { ExternalLink, RefreshCw, TerminalSquare } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

const STORAGE_KEY = "team-workspace:t3-environment-url";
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

export function AgentWorkspace() {
  const initial = environmentUrl(
    localStorage.getItem(STORAGE_KEY) || DEFAULT_URL,
  );
  const [draftUrl, setDraftUrl] = useState(initial);
  const [url, setUrl] = useState(initial);
  const [reload, setReload] = useState(0);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState("");

  function connect() {
    try {
      const next = environmentUrl(draftUrl);
      localStorage.setItem(STORAGE_KEY, next);
      setUrl(next);
      setLoaded(false);
      setReload((value) => value + 1);
      setError("");
    } catch (reason) {
      setError((reason as Error).message);
    }
  }

  return (
    <div className="agent-workspace-page">
      <header className="agent-workspace-header">
        <div>
          <div className="agent-workspace-title">
            <TerminalSquare size={18} />
            <h1>Agent workspace</h1>
            <Badge variant="outline">T3 Code</Badge>
          </div>
          <p>
            Your private Codex threads, terminals, worktrees, diffs, and
            checkpoints stay on this computer.
          </p>
        </div>
        <Button
          variant="secondary"
          size="sm"
          onClick={() => window.open(url, "_blank", "noopener,noreferrer")}
        >
          Open separately <ExternalLink size={14} />
        </Button>
      </header>
      <div className="agent-workspace-connection">
        <Input
          aria-label="T3 Code environment URL"
          value={draftUrl}
          onChange={(event) => setDraftUrl(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") connect();
          }}
        />
        <Button variant="secondary" onClick={connect}>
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
      {error && (
        <p className="agent-workspace-error error" role="alert">
          {error}
        </p>
      )}
      <div className="agent-workspace-frame">
        <iframe
          key={`${url}-${reload}`}
          src={url}
          title="Local T3 Code agent workspace"
          sandbox="allow-scripts allow-same-origin allow-forms allow-downloads allow-popups allow-popups-to-escape-sandbox"
          allow="clipboard-read; clipboard-write; fullscreen"
          onLoad={() => setLoaded(true)}
        />
      </div>
      <p className="agent-workspace-note">
        The environment address is saved only in this browser. Start T3 Code
        locally with <code>npx t3@0.0.40 --port 41235</code> or enter an
        authenticated HTTPS environment.
      </p>
    </div>
  );
}
