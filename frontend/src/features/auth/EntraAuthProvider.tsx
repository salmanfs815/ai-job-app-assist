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
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { toast } from "sonner";

import { Spinner } from "@/components/ui/feedback";
import { AuthContext, guestOnlyAuth, type AuthContextValue, type AuthUser } from "@/features/auth/auth-context";
import { msalConfiguration } from "@/features/auth/msal-config";
import { configureApiAuth } from "@/lib/api";
import { config } from "@/lib/config";

/**
 * Microsoft Entra External ID sign-in (authorization code flow with PKCE).
 *
 * This module is loaded lazily so guests and dev-mode sessions never download MSAL.
 * The redirect URI is the MSAL v5 redirect bridge page (`/redirect.html`).
 */
function createClient(): PublicClientApplication {
  return new PublicClientApplication(msalConfiguration());
}

let sharedClient: PublicClientApplication | null = null;

/** How long a redirect may stay pending before we tell the user it stalled. */
export const REDIRECT_WATCHDOG_MS = 8_000;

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
  //
  // They can also hang without rejecting: MSAL builds the authorize URL with a
  // discovery fetch that has no timeout, and only rejects 30s after navigation
  // is assigned if the browser never leaves. Observed 2026-12-23 in Firefox:
  // Sign in silently re-rendered, no redirect, no toast, no console output —
  // then worked later with no change. A watchdog turns that silent hang into
  // a visible, reportable failure instead of a dead button. The discovery
  // fetch itself is now skipped (msalConfiguration passes the tenant's
  // endpoints as authorityMetadata, issue #10); the watchdog stays as a
  // backstop for any other hang before navigation.
  const runRedirect = useCallback(
    async (kind: "sign-in" | "sign-out", start: () => Promise<void>) => {
      const label = kind === "sign-in" ? "Sign-in" : "Sign-out";
      console.info(`${label} redirect started`);
      const watchdog = window.setTimeout(() => {
        console.error(
          `${label} redirect still pending after ${REDIRECT_WATCHDOG_MS}ms; ` +
            `inProgress=${inProgress}, visibility=${document.visibilityState}`,
        );
        toast.error(`${label} is taking longer than expected`, {
          id: `${kind}-stalled`,
          description:
            "Microsoft sign-in did not open. Reload the page and try again; if it keeps happening, share this message.",
          action: { label: "Reload", onClick: () => window.location.reload() },
          duration: 20_000,
        });
      }, REDIRECT_WATCHDOG_MS);
      try {
        await start();
        // Resolving without navigating is also a failure mode worth naming:
        // on success the browser leaves and this line never runs.
        console.error(`${label} redirect resolved without navigating`);
      } catch (error) {
        const code = error instanceof AuthError ? error.errorCode : null;
        console.error(`${label} redirect failed:`, code ?? error);
        toast.error(`${label} could not start`, {
          id: `${kind}-failed`,
          description:
            code === "interaction_in_progress"
              ? "An earlier sign-in or sign-out is still marked as in progress. Reload the page and try again; if it persists, clear this site's data in your browser."
              : code
                ? `Microsoft reported: ${code}. Try again, or share this code if it keeps happening.`
                : "Try again, and let us know if it keeps happening.",
          duration: 20_000,
        });
      } finally {
        window.clearTimeout(watchdog);
      }
    },
    [inProgress],
  );

  const signIn = useCallback(async () => {
    // Do not clear sessionExpired here: on success the browser navigates away
    // and the return load starts fresh, while clearing it first flips the UI
    // to signed-in and fires tokenless queries if navigation then hangs.
    await runRedirect("sign-in", () => instance.loginRedirect({ scopes }));
  }, [instance, scopes, runRedirect]);

  const signOut = useCallback(async () => {
    queryClient.clear();
    await runRedirect("sign-out", () =>
      instance.logoutRedirect({ account: safeActiveAccount(instance) ?? safeAllAccounts(instance)[0] ?? null }),
    );
  }, [instance, queryClient, runRedirect]);

  // sessionExpired must not latch forever: a silent-token failure or 401
  // during the redirect-return race (queries firing before redemption
  // settles) flips it, and without a reset the UI stays signed out even
  // though a valid account is cached (issue #10). But the reset must be
  // tied to the expiry itself, not to whenever inProgress happens to
  // settle afterwards: an earlier version cleared the flag on the first
  // settled render with an account, which raced a genuine silent-token
  // failure and un-expired the same account (flaky CI, PR #13). So record
  // the context at expiry time and only clear when that context changes:
  // expiry happened while restoring (startup / handling the redirect) and
  // has now settled with an account, or a different account than the one
  // that expired has appeared. A genuinely dead refresh token expiring
  // after settle, with the same account still present, stays expired
  // instead of looping clear -> query -> expire.
  const accountId = account?.homeAccountId ?? null;
  const restoring = inProgress === InteractionStatus.Startup || inProgress === InteractionStatus.HandleRedirect;
  const accountIdRef = useRef(accountId);
  const restoringRef = useRef(restoring);
  useLayoutEffect(() => {
    accountIdRef.current = accountId;
    restoringRef.current = restoring;
  }, [accountId, restoring]);
  const expiredForAccountId = useRef<string | null>(null);
  const expiredWhileRestoring = useRef(false);
  useEffect(() => {
    if (!sessionExpired || inProgress !== InteractionStatus.None || !accountId) return;
    if (expiredWhileRestoring.current || accountId !== expiredForAccountId.current) {
      expiredWhileRestoring.current = false;
      setSessionExpired(false);
    }
  }, [sessionExpired, accountId, inProgress]);

  // State snapshot for issue #10: counts/booleans only, no account details.
  useEffect(() => {
    console.info(
      `auth state: accounts=${accounts.length} active=${Boolean(safeActiveAccount(instance))} ` +
        `inProgress=${inProgress} sessionExpired=${sessionExpired}`,
    );
  }, [instance, accounts, inProgress, sessionExpired]);

  const expireSession = useCallback(() => {
    // Snapshot the expiry context for the un-latch effect above.
    expiredForAccountId.current = accountIdRef.current;
    expiredWhileRestoring.current = restoringRef.current;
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
        getAuthHeaders: async ({ forceRefresh = false } = {}): Promise<Record<string, string>> => {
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
            // forceRefresh: the API rejected the cached token, so redeem the refresh
            // token for a newly issued one instead of returning the same token again.
            const result = await instance.acquireTokenSilent({ scopes, account: active, forceRefresh });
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
