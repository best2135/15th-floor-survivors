import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { ArrowRight, Layers2, Loader2 } from "lucide-react";

import { LoginForm } from "@/components/login-form";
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api } from "@/lib/api";

type AccessMode =
  "loading" | "welcome" | "setup" | "login" | "invite" | "join" | "error";

export function WorkspaceAccess({
  onAuthenticated,
  themeButton,
}: {
  onAuthenticated: () => Promise<void>;
  themeButton: ReactNode;
}) {
  const [mode, setMode] = useState<AccessMode>("loading");
  const [setupRequired, setSetupRequired] = useState(false);
  const [joinToken, setJoinToken] = useState(() =>
    location.pathname === "/join" ? location.hash.slice(1) : "",
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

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
        await onAuthenticated();
      } catch (reason) {
        if (active) {
          setError((reason as Error).message);
          setMode("error");
        }
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [joinToken, onAuthenticated]);

  function show(next: AccessMode, path: string) {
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
      await onAuthenticated();
    } catch (reason) {
      if (authenticated) setMode("error");
      setError((reason as Error).message);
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

  const errorNotice = error && (
    <p className="error" role="alert">
      {error}
    </p>
  );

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
                ? show("login", "/login")
                : show("welcome", "/signup")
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
                        onClick={() => show("setup", "/create-workspace")}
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
                        onClick={() => show("invite", "/join")}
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
                      onClick={() => show("welcome", "/signup")}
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
                    <FieldLabel htmlFor="account-password">Password</FieldLabel>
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
                        show("welcome", "/signup");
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
}
