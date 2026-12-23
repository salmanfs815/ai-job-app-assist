import {
  AuthError,
  EventType,
  InteractionStatus,
  PublicClientApplication,
  type AccountInfo,
  type IPublicClientApplication,
} from "@azure/msal-browser";
import { MsalProvider, useMsal } from "@azure/msal-react";
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useLayoutEffect, useMemo, useState, type ReactNode } from "react";
import { toast } from "sonner";

import { Spinner } from "@/components/ui/feedback";
import { AuthContext, guestOnlyAuth, type AuthContextValue, type AuthUser } from "@/features/auth/auth-context";
import { configureApiAuth } from "@/lib/api";
import { config, entraKnownAuthorities } from "@/lib/config";

/**
 * Microsoft Entra External ID sign-in (authorization code flow with PKCE).
 *
 * This module is loaded lazily so guests and dev-mode sessions never download MSAL.
 * The redirect URI is the MSAL v5 redirect bridge page (`/redirect.html`).
 */
function createClient(): PublicClientApplication {
  const authorityHost = `${config.entra.tenantSubdomain}.ciamlogin.com`;
  return new PublicClientApplication({
    auth: {
      clientId: config.entra.spaClientId,
      authority: `https://${authorityHost}/`,
      knownAuthorities: entraKnownAuthorities(config.entra.tenantSubdomain, config.entra.tenantId),
      redirectUri: `${window.location.origin}/redirect.html`,
      postLogoutRedirectUri: window.location.origin,
    },
    cache: { cacheLocation: "localStorage" },
  });
}

let sharedClient: PublicClientApplication | null = null;

function toUser(account: AccountInfo): AuthUser {
  const claims = account.idTokenClaims as { email?: string; oid?: string } | undefined;
  return {
    id: claims?.oid ?? account.localAccountId,
    name: account.name ?? null,
    email: claims?.email ?? account.username ?? null,
  };
}

/**
 * Account reads touch browser storage, which can throw when storage is blocked
 * or partitioned (observed 2026-12-22: fresh profiles crashed to a blank page /
 * error card on load). Never let a storage read take the whole app down.
 */
function safeActiveAccount(instance: IPublicClientApplication): AccountInfo | null {
  try {
    return instance.getActiveAccount();
  } catch {
    return null;
  }
}

function safeAllAccounts(instance: IPublicClientApplication): AccountInfo[] {
  try {
    return instance.getAllAccounts();
  } catch {
    return [];
  }
}

function EntraSession({ children }: { children: ReactNode }) {
  const { instance, accounts, inProgress } = useMsal();
  const queryClient = useQueryClient();
  const [sessionExpired, setSessionExpired] = useState(false);
  const account = safeActiveAccount(instance) ?? accounts[0] ?? null;
  const scopes = useMemo(() => [config.entra.apiScope], []);

  // A layout effect for the same reason as configureApiAuth below: child queries
  // (the nav unread count fires on every page) must not run before an account is
  // active, or their requests go out with no Authorization header and 401 even
  // though the UI shows the user as signed in (observed 2026-12-22).
  useLayoutEffect(() => {
    if (!safeActiveAccount(instance) && accounts[0]) {
      try {
        instance.setActiveAccount(accounts[0]);
      } catch {
        // Storage unavailable; token fetch falls back to the React account below.
      }
    }
  }, [instance, accounts]);

  // Surface sign-in failures instead of landing back signed out with no explanation
  // (observed 2026-12-18: sign-up aborted after email verification, silently).
  useEffect(() => {
    const callbackId = instance.addEventCallback((event) => {
      if (!event.error) return;
      if (event.eventType !== EventType.HANDLE_REDIRECT_END && event.eventType !== EventType.ACQUIRE_TOKEN_FAILURE) {
        return;
      }
      const code = event.error instanceof AuthError ? event.error.errorCode : null;
      toast.error("Sign-in did not complete", {
        id: "sign-in-failed",
        description: code
          ? `Microsoft reported: ${code}. Try again, or share this code if it keeps happening.`
          : "Try again, and let us know if it keeps happening.",
        duration: 20_000,
      });
    });
    return () => {
      if (callbackId) instance.removeEventCallback(callbackId);
    };
  }, [instance]);

  // loginRedirect/logoutRedirect can reject before any navigation happens — most
  // notably `interaction_in_progress` when an earlier sign-in or sign-out was
  // interrupted and MSAL still considers it active. Callers fire these with
  // `void`, so an unhandled rejection looks like the button did nothing except
  // re-render (observed 2026-12-22). Surface the code instead, like the
  // redirect-failure toast above.
  const signIn = useCallback(async () => {
    const wasExpired = sessionExpired;
    setSessionExpired(false);
    try {
      await instance.loginRedirect({ scopes });
    } catch (error) {
      setSessionExpired(wasExpired);
      const code = error instanceof AuthError ? error.errorCode : null;
      toast.error("Sign-in could not start", {
        id: "sign-in-failed",
        description:
          code === "interaction_in_progress"
            ? "An earlier sign-in or sign-out is still marked as in progress. Reload the page and try again; if it persists, clear this site's data in your browser."
            : code
              ? `Microsoft reported: ${code}. Try again, or share this code if it keeps happening.`
              : "Try again, and let us know if it keeps happening.",
        duration: 20_000,
      });
    }
  }, [instance, scopes, sessionExpired]);

  const signOut = useCallback(async () => {
    queryClient.clear();
    try {
      await instance.logoutRedirect({ account: safeActiveAccount(instance) ?? safeAllAccounts(instance)[0] ?? null });
    } catch (error) {
      const code = error instanceof AuthError ? error.errorCode : null;
      toast.error("Sign-out could not start", {
        id: "sign-out-failed",
        description:
          code === "interaction_in_progress"
            ? "An earlier sign-in or sign-out is still marked as in progress. Reload the page and try again; if it persists, clear this site's data in your browser."
            : code
              ? `Microsoft reported: ${code}. Try again, or share this code if it keeps happening.`
              : "Try again, and let us know if it keeps happening.",
        duration: 20_000,
      });
    }
  }, [instance, queryClient]);

  const expireSession = useCallback(() => {
    setSessionExpired((alreadyExpired) => {
      if (!alreadyExpired) {
        toast.warning("Your session has expired", {
          id: "session-expired",
          description: "Sign in again to keep using your saved resumes.",
          action: { label: "Sign in", onClick: () => void signIn() },
          duration: 15_000,
        });
      }
      return true;
    });
  }, [signIn]);

  // A layout effect, not a plain effect: React runs child effects before parent effects, so
  // with useEffect the pages' first queries would go out before the headers are registered.
  useLayoutEffect(
    () =>
      configureApiAuth({
        getAuthHeaders: async (): Promise<Record<string, string>> => {
          if (sessionExpired) return {};
          // MSAL's cache is hydrated asynchronously by initialize(); reading
          // accounts before it settles can return none even though the UI
          // already shows the user as signed in, sending tokenless requests
          // that 401 (observed 2026-12-22). Wait for it, then fall back
          // through active -> any cached -> the account React state holds.
          await instance.initialize().catch(() => undefined);
          const active = safeActiveAccount(instance) ?? safeAllAccounts(instance)[0] ?? account;
          if (!active) return {};
          if (!safeActiveAccount(instance)) {
            try {
              instance.setActiveAccount(active);
            } catch {
              // Storage unavailable; acquireTokenSilent takes the account directly.
            }
          }
          try {
            const result = await instance.acquireTokenSilent({ scopes, account: active });
            return { Authorization: `Bearer ${result.accessToken}` };
          } catch (error) {
            // Any silent-token failure (interaction required, discovery/network
            // failure, blocked storage) means we cannot authenticate this
            // request. Expire the session and continue as a guest instead of
            // throwing, which broke queries with no path back to sign-in.
            const code = error instanceof AuthError ? error.errorCode : null;
            console.error("Silent token acquisition failed:", code ?? error);
            expireSession();
            return {};
          }
        },
        onUnauthorized: expireSession,
      }),
    [instance, scopes, sessionExpired, expireSession, account],
  );

  const restoring = inProgress === InteractionStatus.Startup || inProgress === InteractionStatus.HandleRedirect;
  const value = useMemo<AuthContextValue>(() => {
    const signedIn = Boolean(account) && !sessionExpired;
    return {
      mode: "entra",
      status: restoring ? "loading" : signedIn ? "signedIn" : "signedOut",
      user: signedIn && account ? toUser(account) : null,
      canSignIn: true,
      sessionExpired,
      signIn,
      signOut,
    };
  }, [account, restoring, sessionExpired, signIn, signOut]);

  return <AuthContext value={value}>{children}</AuthContext>;
}

export default function EntraAuthProvider({
  children,
  client,
}: {
  children: ReactNode;
  /** Injected in tests; the real client is created once per page load. */
  client?: IPublicClientApplication;
}) {
  const instance = client ?? (sharedClient ??= createClient());
  // Initialize before mounting MsalProvider: initialize() hydrates the token
  // cache from browser storage, and msal-react reads accounts from that cache
  // in its event reducer. When storage is blocked/partitioned, initialize()
  // rejects and those reads throw during render, crashing the whole app to a
  // blank page (fresh profiles, 2026-12-22). Degrade to guest mode instead:
  // the demo still works, only sign-in is unavailable.
  const [initState, setInitState] = useState<"pending" | "ready" | "failed">("pending");
  useEffect(() => {
    let cancelled = false;
    instance
      .initialize()
      .then(() => {
        if (!cancelled) setInitState("ready");
      })
      .catch((error: unknown) => {
        console.error("MSAL initialization failed; continuing as guest:", error);
        if (!cancelled) setInitState("failed");
      });
    return () => {
      cancelled = true;
    };
  }, [instance]);

  if (initState === "pending") {
    return (
      <div className="flex min-h-dvh items-center justify-center gap-2 text-muted-foreground" role="status">
        <Spinner />
        <span>Loading…</span>
      </div>
    );
  }
  if (initState === "failed") {
    return <AuthContext value={guestOnlyAuth}>{children}</AuthContext>;
  }
  return (
    <MsalProvider instance={instance}>
      <EntraSession>{children}</EntraSession>
    </MsalProvider>
  );
}
