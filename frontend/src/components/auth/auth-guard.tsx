"use client";

import { AlertTriangle, Check, Copy, KeyRound, Plus, ShieldCheck } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";

import { useAuth, type WorkspaceSession } from "@/components/auth/auth-provider";
import { LoadingState } from "@/components/feedback/loading-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api-client";

export function AuthGuard({
  children,
}: {
  children: (session: WorkspaceSession) => ReactNode;
}) {
  const {
    session,
    isHydrated,
    isConnecting,
    sessionExpired,
    justCreatedSecret,
    dismissJustCreatedSecret,
    connectWithApiKey,
    bootstrapWorkspace,
    clearExpiredNotice,
  } = useAuth();
  const { notify } = useToast();

  const [mode, setMode] = useState<"connect" | "bootstrap">("connect");
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [workspaceName, setWorkspaceName] = useState("");
  const [workspaceSlug, setWorkspaceSlug] = useState("");
  const [bootstrapToken, setBootstrapToken] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  if (!isHydrated) {
    return <LoadingState label="Restoring workspace session..." />;
  }

  async function handleConnect(event: FormEvent) {
    event.preventDefault();
    setFormError(null);
    if (!apiKeyInput.trim().startsWith("mx_")) {
      setFormError("API key must start with 'mx_'.");
      return;
    }
    try {
      const ws = await connectWithApiKey(apiKeyInput);
      notify({
        kind: "success",
        title: `Connected to ${ws.workspace.name}`,
        description: `Authenticated with ${ws.keyRole} key (${ws.keyPrefix}...)`,
      });
      setApiKeyInput("");
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Failed to verify API key.";
      setFormError(msg);
    }
  }

  async function handleBootstrap(event: FormEvent) {
    event.preventDefault();
    setFormError(null);
    if (workspaceName.trim().length < 2) {
      setFormError("Workspace name must be at least 2 characters.");
      return;
    }
    if (!bootstrapToken.trim()) {
      setFormError("Enter the server ADMIN_BOOTSTRAP_TOKEN from the root .env file.");
      return;
    }
    try {
      const ws = await bootstrapWorkspace({
        name: workspaceName,
        slug: workspaceSlug,
        bootstrapToken,
      });
      notify({
        kind: "success",
        title: `Workspace '${ws.workspace.name}' created`,
        description: "Save your admin API key secret shown at the top of the workspace.",
      });
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Failed to create workspace.";
      setFormError(msg);
    }
  }

  async function handleCopySecret(secret: string) {
    try {
      await navigator.clipboard.writeText(secret);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      notify({ kind: "warning", title: "Clipboard blocked", description: "Copy the secret manually." });
    }
  }

  if (!session) {
    return (
      <div className="mx-auto max-w-xl py-8">
        {sessionExpired ? (
          <div
            role="alert"
            className="mb-5 flex items-start gap-3 rounded-lg border border-warning/40 bg-warning/10 p-4 text-sm"
          >
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden="true" />
            <div className="flex-1">
              <p className="font-medium text-foreground">Workspace session expired or revoked</p>
              <p className="mt-0.5 text-xs text-muted-foreground">
                The backend returned HTTP 401 for the stored API key. Reconnect with a valid key or
                bootstrap a fresh workspace.
              </p>
            </div>
            <Button size="sm" variant="ghost" onClick={clearExpiredNotice}>
              Dismiss
            </Button>
          </div>
        ) : null}

        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-5 w-5 text-primary" aria-hidden="true" />
                <CardTitle>Connect to MemoraX Workspace</CardTitle>
              </div>
              <Badge variant="outline">Tenant-isolated auth</Badge>
            </div>
            <CardDescription>
              Authenticated console routes require a workspace Bearer API key. All memories, graphs,
              conflicts, and telemetry remain strictly isolated to your workspace.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-5">
            <div className="flex gap-2 border-b pb-3" role="tablist" aria-label="Authentication mode">
              <Button
                type="button"
                size="sm"
                variant={mode === "connect" ? "default" : "outline"}
                onClick={() => {
                  setMode("connect");
                  setFormError(null);
                }}
              >
                <KeyRound className="h-3.5 w-3.5" aria-hidden="true" />
                Use Existing API Key
              </Button>
              <Button
                type="button"
                size="sm"
                variant={mode === "bootstrap" ? "default" : "outline"}
                onClick={() => {
                  setMode("bootstrap");
                  setFormError(null);
                }}
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                Create New Workspace
              </Button>
            </div>

            {formError ? (
              <div
                role="alert"
                className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive"
              >
                {formError}
              </div>
            ) : null}

            {mode === "connect" ? (
              <form onSubmit={handleConnect} className="space-y-4">
                <div className="space-y-1.5">
                  <label htmlFor="workspace-api-key" className="text-xs font-medium text-foreground">
                    Workspace API Key
                  </label>
                  <Input
                    id="workspace-api-key"
                    type="password"
                    autoComplete="off"
                    placeholder="mx_..."
                    value={apiKeyInput}
                    onChange={(e) => setApiKeyInput(e.target.value)}
                    required
                  />
                  <p className="text-xs text-muted-foreground">
                    Exchanged via <code className="font-mono">POST /api/v1/auth/session</code> into
                    a server-signed <code className="font-mono">HttpOnly</code> cookie with CSRF
                    protection. Raw API keys are never persisted in browser storage.
                  </p>
                </div>
                <Button type="submit" disabled={isConnecting} className="w-full">
                  {isConnecting ? "Verifying API Key..." : "Connect Workspace"}
                </Button>
              </form>
            ) : (
              <form onSubmit={handleBootstrap} className="space-y-4">
                <div className="space-y-1.5">
                  <label htmlFor="ws-name" className="text-xs font-medium text-foreground">
                    Workspace Name
                  </label>
                  <Input
                    id="ws-name"
                    placeholder="Acme Engineering"
                    value={workspaceName}
                    onChange={(e) => setWorkspaceName(e.target.value)}
                    required
                  />
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="ws-slug" className="text-xs font-medium text-foreground">
                    Slug (optional)
                  </label>
                  <Input
                    id="ws-slug"
                    placeholder="acme-engineering"
                    value={workspaceSlug}
                    onChange={(e) => setWorkspaceSlug(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="ws-bootstrap-token" className="text-xs font-medium text-foreground">
                    Admin Bootstrap Token
                  </label>
                  <Input
                    id="ws-bootstrap-token"
                    type="password"
                    autoComplete="off"
                    placeholder="ADMIN_BOOTSTRAP_TOKEN from backend/.env"
                    value={bootstrapToken}
                    onChange={(e) => setBootstrapToken(e.target.value)}
                    required
                  />
                </div>
                <Button type="submit" disabled={isConnecting} className="w-full">
                  {isConnecting ? "Creating Workspace..." : "Create & Connect Workspace"}
                </Button>
              </form>
            )}
          </CardContent>
        </Card>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {justCreatedSecret ? (
        <div className="flex flex-col gap-2 rounded-lg border border-success/40 bg-success/10 p-4 text-sm sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-1">
            <p className="font-medium text-foreground">
              Save your admin API key secret (shown once)
            </p>
            <p className="font-mono text-xs text-muted-foreground">{justCreatedSecret.secret}</p>
          </div>
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="outline"
              onClick={() => handleCopySecret(justCreatedSecret.secret)}
            >
              {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
              {copied ? "Copied" : "Copy Key"}
            </Button>
            <Button size="sm" variant="ghost" onClick={dismissJustCreatedSecret}>
              Done
            </Button>
          </div>
        </div>
      ) : null}
      {children(session)}
    </div>
  );
}
