"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { ApiError, api, setCsrfToken, setUnauthorizedHandler } from "@/lib/api-client";
import type { ApiKeyCreated, ApiKeyRole, WorkspaceRead } from "@/types/api";

const LEGACY_LOCAL_STORAGE_KEY = "memorax.workspace.session.v1";
const SESSION_META_STORAGE_KEY = "memorax.workspace.meta.v1";

export interface WorkspaceSession {
  /** Empty string when authenticated via server-managed HttpOnly cookie. */
  apiKey: string;
  keyPrefix: string;
  keyRole: ApiKeyRole | "unknown";
  workspace: WorkspaceRead;
  csrfToken: string | null;
  expiresAt: string | null;
}

interface StoredSessionMetadata {
  keyPrefix: string;
  keyRole: ApiKeyRole | "unknown";
  workspace: WorkspaceRead;
  csrfToken: string | null;
  expiresAt: string | null;
}

interface AuthContextValue {
  session: WorkspaceSession | null;
  isHydrated: boolean;
  isConnecting: boolean;
  sessionExpired: boolean;
  justCreatedSecret: ApiKeyCreated | null;
  dismissJustCreatedSecret: () => void;
  connectWithApiKey: (apiKey: string) => Promise<WorkspaceSession>;
  bootstrapWorkspace: (params: {
    name: string;
    slug?: string;
    bootstrapToken: string;
  }) => Promise<WorkspaceSession>;
  disconnect: () => void;
  clearExpiredNotice: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function safeReadMetadata(): StoredSessionMetadata | null {
  if (typeof window === "undefined") return null;
  try {
    // Purge legacy localStorage credentials if present from older builds.
    window.localStorage.removeItem(LEGACY_LOCAL_STORAGE_KEY);
    const raw = window.sessionStorage.getItem(SESSION_META_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<StoredSessionMetadata>;
    if (!parsed.workspace?.id || !parsed.keyPrefix) return null;
    return {
      keyPrefix: parsed.keyPrefix,
      keyRole: parsed.keyRole ?? "unknown",
      workspace: parsed.workspace,
      csrfToken: parsed.csrfToken ?? null,
      expiresAt: parsed.expiresAt ?? null,
    };
  } catch {
    return null;
  }
}

function safeWriteMetadata(session: WorkspaceSession | null): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(LEGACY_LOCAL_STORAGE_KEY);
    if (session) {
      // Never write raw mx_ API keys to browser storage; only non-secret display metadata + CSRF token.
      const meta: StoredSessionMetadata = {
        keyPrefix: session.keyPrefix,
        keyRole: session.keyRole,
        workspace: session.workspace,
        csrfToken: session.csrfToken,
        expiresAt: session.expiresAt,
      };
      window.sessionStorage.setItem(SESSION_META_STORAGE_KEY, JSON.stringify(meta));
    } else {
      window.sessionStorage.removeItem(SESSION_META_STORAGE_KEY);
    }
  } catch {
    // Ignore storage quota / private-browsing failures.
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<WorkspaceSession | null>(null);
  const [isHydrated, setIsHydrated] = useState(false);
  const [isConnecting, setIsConnecting] = useState(false);
  const [sessionExpired, setSessionExpired] = useState(false);
  const [justCreatedSecret, setJustCreatedSecret] = useState<ApiKeyCreated | null>(null);

  useEffect(() => {
    const cachedMeta = safeReadMetadata();
    if (cachedMeta?.csrfToken) {
      setCsrfToken(cachedMeta.csrfToken);
    }

    let cancelled = false;
    api
      .getSession()
      .then((verified) => {
        if (cancelled) return;
        const csrfToken = verified.csrf_token ?? cachedMeta?.csrfToken ?? null;
        setCsrfToken(csrfToken);
        const restored: WorkspaceSession = {
          apiKey: "",
          keyPrefix: verified.key_prefix,
          keyRole: verified.key_role,
          workspace: verified.workspace,
          csrfToken,
          expiresAt: verified.expires_at,
        };
        setSession(restored);
        safeWriteMetadata(restored);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401 && cachedMeta) {
          setCsrfToken(null);
          safeWriteMetadata(null);
          setSession(null);
          setSessionExpired(true);
        }
      })
      .finally(() => {
        if (!cancelled) setIsHydrated(true);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setCsrfToken(null);
      safeWriteMetadata(null);
      setSession(null);
      setSessionExpired(true);
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  const connectWithApiKey = useCallback(async (rawKey: string) => {
    const trimmed = rawKey.trim();
    if (!trimmed || !trimmed.startsWith("mx_")) {
      throw new ApiError({
        status: 400,
        code: "invalid_input",
        message: "API key must start with 'mx_'.",
      });
    }
    setIsConnecting(true);
    try {
      const createdSession = await api.createSession(trimmed);
      setCsrfToken(createdSession.csrf_token ?? null);
      const next: WorkspaceSession = {
        apiKey: "",
        keyPrefix: createdSession.key_prefix,
        keyRole: createdSession.key_role,
        workspace: createdSession.workspace,
        csrfToken: createdSession.csrf_token ?? null,
        expiresAt: createdSession.expires_at,
      };
      setSession(next);
      setSessionExpired(false);
      safeWriteMetadata(next);
      return next;
    } finally {
      setIsConnecting(false);
    }
  }, []);

  const bootstrapWorkspace = useCallback(
    async ({ name, slug, bootstrapToken }: { name: string; slug?: string; bootstrapToken: string }) => {
      setIsConnecting(true);
      try {
        const created = await api.bootstrapWorkspace(
          { name: name.trim(), slug: slug?.trim() || undefined },
          bootstrapToken.trim(),
        );
        const createdSession = await api.createSession(created.api_key.secret);
        setCsrfToken(createdSession.csrf_token ?? null);
        const next: WorkspaceSession = {
          apiKey: "",
          keyPrefix: createdSession.key_prefix,
          keyRole: createdSession.key_role,
          workspace: createdSession.workspace,
          csrfToken: createdSession.csrf_token ?? null,
          expiresAt: createdSession.expires_at,
        };
        setSession(next);
        setJustCreatedSecret(created.api_key);
        setSessionExpired(false);
        safeWriteMetadata(next);
        return next;
      } finally {
        setIsConnecting(false);
      }
    },
    [],
  );

  const disconnect = useCallback(() => {
    setCsrfToken(null);
    safeWriteMetadata(null);
    setSession(null);
    setJustCreatedSecret(null);
    setSessionExpired(false);
    void api.deleteSession().catch(() => {
      // Ignore network errors during local logout cleanup.
    });
  }, []);

  const clearExpiredNotice = useCallback(() => setSessionExpired(false), []);
  const dismissJustCreatedSecret = useCallback(() => setJustCreatedSecret(null), []);

  const value = useMemo<AuthContextValue>(
    () => ({
      session,
      isHydrated,
      isConnecting,
      sessionExpired,
      justCreatedSecret,
      dismissJustCreatedSecret,
      connectWithApiKey,
      bootstrapWorkspace,
      disconnect,
      clearExpiredNotice,
    }),
    [
      session,
      isHydrated,
      isConnecting,
      sessionExpired,
      justCreatedSecret,
      dismissJustCreatedSecret,
      connectWithApiKey,
      bootstrapWorkspace,
      disconnect,
      clearExpiredNotice,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider.");
  }
  return ctx;
}
