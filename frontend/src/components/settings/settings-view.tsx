"use client";

import { KeyRound, Monitor, Moon, Plus, Sun, Trash2, type LucideIcon } from "lucide-react";
import { useTheme } from "next-themes";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { AuthGuard } from "@/components/auth/auth-guard";
import type { WorkspaceSession } from "@/components/auth/auth-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { ApiError, api } from "@/lib/api-client";
import { API_BASE_URL, API_PREFIX } from "@/lib/env";
import type { ApiKeyRead, ApiKeyRole, WorkspaceAnalyticsResponse } from "@/types/api";

const THEMES: { value: string; label: string; icon: LucideIcon }[] = [
  { value: "dark", label: "Dark", icon: Moon },
  { value: "light", label: "Light", icon: Sun },
  { value: "system", label: "System", icon: Monitor },
];

function WorkspaceSettingsContent({ session }: { session: WorkspaceSession }) {
  const { theme, setTheme } = useTheme();
  const { notify } = useToast();

  const [keys, setKeys] = useState<ApiKeyRead[]>([]);
  const [runtimeConfig, setRuntimeConfig] = useState<
    WorkspaceAnalyticsResponse["runtime_config"] | null
  >(null);
  const [newKeyName, setNewKeyName] = useState("");
  const [newKeyRole, setNewKeyRole] = useState<ApiKeyRole>("agent");
  const [createdSecret, setCreatedSecret] = useState<string | null>(null);
  const isAdmin = session.keyRole === "admin";

  const loadConfig = useCallback(async () => {
    try {
      const ana = await api.getAnalytics(session.apiKey);
      setRuntimeConfig(ana.runtime_config);
    } catch {
      // Ignore secondary runtime config load failure
    }
    if (isAdmin) {
      try {
        const list = await api.listApiKeys(session.apiKey);
        setKeys(list);
      } catch {
        // Non-admin key
      }
    }
  }, [session.apiKey, isAdmin]);

  useEffect(() => {
    void loadConfig();
  }, [loadConfig]);

  async function handleCreateKey(e: FormEvent) {
    e.preventDefault();
    if (!newKeyName.trim()) return;
    try {
      const created = await api.createApiKey(session.apiKey, {
        name: newKeyName.trim(),
        role: newKeyRole,
      });
      setCreatedSecret(created.secret);
      setNewKeyName("");
      notify({ kind: "success", title: `Created ${created.role} key '${created.name}'` });
      await loadConfig();
    } catch (err) {
      notify({
        kind: "error",
        title: "Failed to create API key",
        description: err instanceof ApiError ? err.message : "Unknown error",
      });
    }
  }

  async function handleRevoke(keyId: string) {
    try {
      await api.revokeApiKey(session.apiKey, keyId);
      notify({ kind: "success", title: "API key revoked" });
      await loadConfig();
    } catch (err) {
      notify({
        kind: "error",
        title: "Revocation failed",
        description: err instanceof ApiError ? err.message : "Unknown error",
      });
    }
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Workspace Details</CardTitle>
          <CardDescription>
            Active tenant metadata and non-secret backend configuration.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-3 text-sm sm:grid-cols-[12rem_1fr]">
            <dt className="text-muted-foreground">Workspace Name</dt>
            <dd className="font-medium">{session.workspace.name}</dd>
            <dt className="text-muted-foreground">Slug</dt>
            <dd className="font-mono text-xs">{session.workspace.slug}</dd>
            <dt className="text-muted-foreground">Workspace ID</dt>
            <dd className="font-mono text-xs">{session.workspace.id}</dd>
            <dt className="text-muted-foreground">Authenticated Role</dt>
            <dd>
              <Badge variant="outline">{session.keyRole}</Badge>
            </dd>
            {runtimeConfig ? (
              <>
                <dt className="text-muted-foreground">LLM Provider</dt>
                <dd className="flex items-center gap-2 font-mono text-xs">
                  <span>
                    {runtimeConfig.llm_provider}/{runtimeConfig.llm_model}
                  </span>
                  <Badge variant={runtimeConfig.llm_configured ? "success" : "warning"}>
                    {runtimeConfig.llm_configured ? "Configured" : "Not configured"}
                  </Badge>
                </dd>
                <dt className="text-muted-foreground">Embedding Model</dt>
                <dd className="font-mono text-xs">
                  {runtimeConfig.embedding_model} ({runtimeConfig.embedding_dimension}-dim)
                </dd>
              </>
            ) : null}
          </dl>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-primary" aria-hidden="true" />
            <CardTitle>Workspace API Keys</CardTitle>
          </div>
          <CardDescription>
            Secrets are hashed on the server and never exposed after initial creation.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 text-xs">
          {createdSecret ? (
            <div className="rounded-md border border-success/40 bg-success/10 p-3">
              <p className="font-medium text-foreground">New API Key Secret (shown once):</p>
              <p className="mt-1 break-all font-mono">{createdSecret}</p>
            </div>
          ) : null}

          {isAdmin ? (
            <>
              <form onSubmit={handleCreateKey} className="flex flex-wrap gap-2">
                <Input
                  placeholder="Key label (e.g. prod-deploy-agent)"
                  value={newKeyName}
                  onChange={(e) => setNewKeyName(e.target.value)}
                  className="min-w-[200px] flex-1"
                  required
                />
                <Select
                  aria-label="New key role"
                  value={newKeyRole}
                  onChange={(e) => setNewKeyRole(e.target.value as ApiKeyRole)}
                >
                  <option value="agent">agent</option>
                  <option value="readonly">readonly</option>
                  <option value="admin">admin</option>
                </Select>
                <Button type="submit" size="sm">
                  <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                  Create Key
                </Button>
              </form>

              <div className="overflow-x-auto">
                <table className="w-full text-left">
                  <thead>
                    <tr className="border-b text-muted-foreground">
                      <th className="py-2 pr-3 font-medium">Name</th>
                      <th className="py-2 pr-3 font-medium">Prefix</th>
                      <th className="py-2 pr-3 font-medium">Role</th>
                      <th className="py-2 pr-3 font-medium">Status</th>
                      <th className="py-2 text-right font-medium">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {keys.map((k) => (
                      <tr key={k.id} className="border-b last:border-0">
                        <td className="py-2 pr-3 font-medium">{k.name}</td>
                        <td className="py-2 pr-3 font-mono">{k.key_prefix}...</td>
                        <td className="py-2 pr-3">
                          <Badge variant="outline">{k.role}</Badge>
                        </td>
                        <td className="py-2 pr-3">
                          <Badge variant={k.revoked_at ? "destructive" : "success"}>
                            {k.revoked_at ? "Revoked" : "Active"}
                          </Badge>
                        </td>
                        <td className="py-2 text-right">
                          {!k.revoked_at ? (
                            <Button
                              size="sm"
                              variant="ghost"
                              aria-label={`Revoke ${k.name}`}
                              onClick={() => void handleRevoke(k.id)}
                            >
                              <Trash2 className="h-3.5 w-3.5 text-destructive" aria-hidden="true" />
                            </Button>
                          ) : null}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            <p className="text-muted-foreground">
              Key management requires an <strong>admin</strong> API key.
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Appearance & Connection</CardTitle>
          <CardDescription>
            Choose dark or light mode and inspect frontend API endpoint configuration.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div role="group" aria-label="Theme" className="flex flex-wrap gap-2">
            {THEMES.map(({ value, label, icon: Icon }) => (
              <Button
                key={value}
                variant={theme === value ? "default" : "outline"}
                aria-pressed={theme === value}
                onClick={() => setTheme(value)}
              >
                <Icon aria-hidden="true" />
                {label}
              </Button>
            ))}
          </div>
          <dl className="grid gap-3 border-t pt-4 text-sm sm:grid-cols-[10rem_1fr]">
            <dt className="text-muted-foreground">Base URL</dt>
            <dd className="break-all font-mono text-xs">{API_BASE_URL}</dd>
            <dt className="text-muted-foreground">API path</dt>
            <dd className="font-mono text-xs">{API_PREFIX}</dd>
          </dl>
        </CardContent>
      </Card>
    </div>
  );
}

export function SettingsView() {
  return <AuthGuard>{(session) => <WorkspaceSettingsContent session={session} />}</AuthGuard>;
}
