import { AuthError, type AccountInfo, type IPublicClientApplication } from "@azure/msal-browser";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { describe, expect, it, vi } from "vitest";

import { useAuth } from "@/features/auth/auth-context";
import EntraAuthProvider from "@/features/auth/EntraAuthProvider";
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
  const { signIn } = useAuth();
  return (
    <button type="button" onClick={() => void signIn()}>
      Sign in
    </button>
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

    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(toast.error).toHaveBeenCalledWith(
      "Sign-in could not start",
      expect.objectContaining({ description: expect.stringContaining("still marked as in progress") }),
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

    await api.getQuota();

    expect(mock.headersFor("GET /quota")?.get("Authorization")).toBe("Bearer token-1");
    expect(setActiveAccount).toHaveBeenCalledWith(account);
  });
});
