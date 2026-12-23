import { AuthError, type AccountInfo, type IPublicClientApplication } from "@azure/msal-browser";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { describe, expect, it, vi } from "vitest";

import { useAuth } from "@/features/auth/auth-context";
import EntraAuthProvider, { REDIRECT_WATCHDOG_MS } from "@/features/auth/EntraAuthProvider";
import { api } from "@/lib/api";
import { mockApi, userQuota } from "@/test/utils";

vi.mock("sonner", () => ({
  toast: { error: vi.fn(), warning: vi.fn() },
}));

const account = {
  homeAccountId: "home-1",
  localAccountId: "local-1",
  environment: "jobappassist.ciamlogin.com",
  tenantId: "tenant-1",
  username: "user@example.com",
  name: "Test User",
} as AccountInfo;

function fakeClient(overrides: Partial<IPublicClientApplication> = {}): IPublicClientApplication {
  const logger = { verbose: vi.fn(), info: vi.fn(), warning: vi.fn(), error: vi.fn() };
  return {
    initializeWrapperLibrary: vi.fn(),
    getLogger: () => ({ clone: () => logger }),
    addEventCallback: vi.fn(() => "callback-1"),
    removeEventCallback: vi.fn(),
    initialize: vi.fn(() => Promise.resolve()),
    handleRedirectPromise: vi.fn(() => Promise.resolve(null)),
    getActiveAccount: vi.fn(() => null),
    getAllAccounts: vi.fn(() => []),
    setActiveAccount: vi.fn(),
    loginRedirect: vi.fn(() => Promise.resolve()),
    logoutRedirect: vi.fn(() => Promise.resolve()),
    acquireTokenSilent: vi.fn(() => Promise.resolve({ accessToken: "token-1" })),
    ...overrides,
  } as unknown as IPublicClientApplication;
}

function SignInButton() {
  const { signIn, status, sessionExpired } = useAuth();
  return (
    <>
      <div>
        status:{status} expired:{String(sessionExpired)}
      </div>
      <button type="button" onClick={() => void signIn()}>
        Sign in
      </button>
    </>
  );
}

function renderProvider(client: IPublicClientApplication) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <EntraAuthProvider client={client}>
        <SignInButton />
      </EntraAuthProvider>
    </QueryClientProvider>,
  );
}

describe("EntraAuthProvider", () => {
  it("surfaces a loginRedirect rejection instead of silently doing nothing", async () => {
    const client = fakeClient({
      loginRedirect: vi.fn(() => Promise.reject(new AuthError("interaction_in_progress", "corr-1"))),
    });
    renderProvider(client);

    await userEvent.click(await screen.findByRole("button", { name: "Sign in" }));

    expect(toast.error).toHaveBeenCalledWith(
      "Sign-in could not start",
      expect.objectContaining({ description: expect.stringContaining("still marked as in progress") }),
    );
  });

  it("surfaces a stalled loginRedirect instead of silently doing nothing", async () => {
    const client = fakeClient({
      // MSAL's pre-navigation discovery fetch has no timeout, so this promise
      // can stay pending forever with no toast and no console output.
      loginRedirect: vi.fn(() => new Promise<void>(() => undefined)),
    });
    renderProvider(client);
    const button = await screen.findByRole("button", { name: "Sign in" });

    vi.useFakeTimers();
    try {
      fireEvent.click(button);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(REDIRECT_WATCHDOG_MS);
      });
    } finally {
      vi.useRealTimers();
    }

    expect(toast.error).toHaveBeenCalledWith(
      "Sign-in is taking longer than expected",
      expect.objectContaining({ description: expect.stringContaining("did not open") }),
    );
  });

  it("attaches a token for a cached account even when none is marked active", async () => {
    const mock = mockApi({ "GET /quota": userQuota });
    const setActiveAccount = vi.fn();
    const client = fakeClient({
      getAllAccounts: vi.fn(() => [account]),
      setActiveAccount,
    });
    renderProvider(client);

    await screen.findByRole("button", { name: "Sign in" });
    await api.getQuota();

    expect(mock.headersFor("GET /quota")?.get("Authorization")).toBe("Bearer token-1");
    expect(setActiveAccount).toHaveBeenCalledWith(account);
  });

  it("degrades to guest mode instead of crashing when MSAL initialization fails", async () => {
    const client = fakeClient({
      initialize: vi.fn(() => Promise.reject(new Error("storage blocked"))),
      getActiveAccount: vi.fn(() => {
        throw new Error("storage blocked");
      }),
      getAllAccounts: vi.fn(() => {
        throw new Error("storage blocked");
      }),
    });
    renderProvider(client);

    expect(await screen.findByText(/status:signedOut/)).toBeTruthy();
  });

  it("expires the session instead of throwing when silent token acquisition fails", async () => {
    const mock = mockApi({ "GET /quota": userQuota });
    const client = fakeClient({
      getAllAccounts: vi.fn(() => [account]),
      acquireTokenSilent: vi.fn(() => Promise.reject(new AuthError("network_error", "corr-2", "discovery failed"))),
    });
    renderProvider(client);

    await screen.findByRole("button", { name: "Sign in" });
    await api.getQuota();

    expect(mock.headersFor("GET /quota")?.get("Authorization")).toBeNull();
    await waitFor(() => expect(screen.getByText(/expired:true/)).toBeTruthy());
  });

  it("uses the React-state account when cache reads return none at request time", async () => {
    const mock = mockApi({ "GET /quota": userQuota });
    let cacheReads = 0;
    const client = fakeClient({
      // Account present while msal-react populates its state, then cache reads
      // come back empty (unhydrated/blocked storage) at request time.
      getAllAccounts: vi.fn(() => (++cacheReads <= 2 ? [account] : [])),
    });
    renderProvider(client);

    await screen.findByText(/status:signedIn/);
    await api.getQuota();

    expect(mock.headersFor("GET /quota")?.get("Authorization")).toBe("Bearer token-1");
  });
});
