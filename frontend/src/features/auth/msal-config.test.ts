import { PublicClientApplication, type INavigationClient } from "@azure/msal-browser";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { msalConfiguration } from "@/features/auth/msal-config";

const TENANT_ID = "00000000-1111-2222-3333-444444444444";
const entra = {
  tenantSubdomain: "jobassist",
  tenantId: TENANT_ID,
  spaClientId: "spa-client-id",
  apiScope: "api://api-client-id/access_as_user",
};

/** Records where MSAL would send the browser instead of leaving the test page. */
function recordingNavigation() {
  const navigateExternal = vi.fn<INavigationClient["navigateExternal"]>(() => Promise.resolve(true));
  const navigationClient: INavigationClient = {
    navigateExternal,
    navigateInternal: vi.fn(() => Promise.resolve(true)),
  };
  return { navigationClient, navigateExternal };
}

describe("msalConfiguration", () => {
  // A redirect that "navigated" leaves MSAL's interaction marker behind in sessionStorage.
  beforeEach(() => sessionStorage.clear());

  // Issue #10: when the OpenID discovery fetch stalls, loginRedirect never navigates and never
  // rejects. With the endpoints configured, sign-in must not depend on that fetch at all.
  it("starts the sign-in redirect without any network request", async () => {
    const fetchSpy = vi.fn(() => new Promise<Response>(() => undefined)); // a fetch that never settles
    vi.stubGlobal("fetch", fetchSpy);
    const { navigationClient, navigateExternal } = recordingNavigation();
    const client = new PublicClientApplication(msalConfiguration(entra));
    await client.initialize();
    client.setNavigationClient(navigationClient);

    await client.loginRedirect({ scopes: [entra.apiScope] });

    expect(fetchSpy).not.toHaveBeenCalled();
    expect(navigateExternal).toHaveBeenCalledTimes(1);
    const url = new URL(navigateExternal.mock.calls[0]?.[0] ?? "");
    expect(url.origin).toBe("https://jobassist.ciamlogin.com");
    expect(url.pathname).toMatch(/\/oauth2\/v2\.0\/authorize$/);
    expect(url.searchParams.get("client_id")).toBe(entra.spaClientId);
    expect(url.searchParams.get("redirect_uri")).toBe(`${window.location.origin}/redirect.html`);
    expect(url.searchParams.get("code_challenge_method")).toBe("S256");
  });

  it("starts the sign-out redirect without any network request", async () => {
    const fetchSpy = vi.fn(() => new Promise<Response>(() => undefined));
    vi.stubGlobal("fetch", fetchSpy);
    const { navigationClient, navigateExternal } = recordingNavigation();
    const client = new PublicClientApplication(msalConfiguration(entra));
    await client.initialize();
    client.setNavigationClient(navigationClient);

    await client.logoutRedirect();

    expect(fetchSpy).not.toHaveBeenCalled();
    expect(navigateExternal).toHaveBeenCalledTimes(1);
    const url = new URL(navigateExternal.mock.calls[0]?.[0] ?? "");
    expect(url.origin).toBe("https://jobassist.ciamlogin.com");
    expect(url.pathname).toMatch(/\/oauth2\/v2\.0\/logout$/);
  });
});

describe("msalConfiguration cache", () => {
  it("uses sessionStorage so the cache needs no encryption cookie (issue #10)", () => {
    expect(msalConfiguration(entra).cache?.cacheLocation).toBe("sessionStorage");
  });
});
