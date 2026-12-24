import { PublicClientApplication, type INavigationClient } from "@azure/msal-browser";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useAuth } from "@/features/auth/auth-context";
import EntraAuthProvider from "@/features/auth/EntraAuthProvider";
import { msalConfiguration } from "@/features/auth/msal-config";
import { api } from "@/lib/api";
import type * as ConfigModule from "@/lib/config";

const { TENANT_ID, entra } = vi.hoisted(() => {
  const tenantId = "00000000-1111-2222-3333-444444444444";
  return {
    TENANT_ID: tenantId,
    entra: {
      tenantSubdomain: "jobassist",
      tenantId,
      spaClientId: "spa-client-id",
      apiScope: "api://api-client-id/access_as_user",
    },
  };
});

vi.mock("sonner", () => ({ toast: { error: vi.fn(), warning: vi.fn() } }));
vi.mock("@/lib/config", async (importOriginal) => {
  const actual = await importOriginal<typeof ConfigModule>();
  return { ...actual, config: { ...actual.config, entra } };
});

const base64url = (value: unknown) => Buffer.from(JSON.stringify(value)).toString("base64url");
const fakeJwt = (claims: object) => `${base64url({ alg: "RS256", kid: "k1", typ: "JWT" })}.${base64url(claims)}.sig`;
const clientInfo = base64url({ uid: "oid-1", utid: TENANT_ID });

function Probe() {
  const { status, sessionExpired } = useAuth();
  const me = useQuery({
    queryKey: ["me", status],
    queryFn: ({ signal }) => api.getMe(signal),
    enabled: status === "signedIn",
    retry: false,
  });
  return (
    <div>
      status:{status} expired:{String(sessionExpired)} me:{me.status}
    </div>
  );
}

/**
 * Drives the real MSAL client through a sign-in redirect: loginRedirect on one page load,
 * then the return page load handling the authorization response, with Entra's token
 * endpoint and the API faked. `acceptToken` decides which access tokens the API takes.
 */
async function signInRoundTrip(acceptToken: (claims: Record<string, unknown>) => boolean) {
  const navigate = vi.fn<INavigationClient["navigateExternal"]>(() => Promise.resolve(true));
  const navigationClient: INavigationClient = { navigateExternal: navigate, navigateInternal: navigate };

  const startPage = new PublicClientApplication(msalConfiguration(entra));
  await startPage.initialize();
  startPage.setNavigationClient(navigationClient);
  await startPage.loginRedirect({ scopes: [entra.apiScope] });
  const authorize = new URL(navigate.mock.calls[0]?.[0] ?? "");
  const nonce = authorize.searchParams.get("nonce");

  const tokenGrants: string[] = [];
  const apiCalls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, init?: RequestInit) => {
      const url = input;
      if (new URL(url).pathname.endsWith("/oauth2/v2.0/token")) {
        const grant = new URLSearchParams(init?.body as string).get("grant_type") ?? "";
        tokenGrants.push(grant);
        const now = Math.floor(Date.now() / 1000);
        return new Response(
          JSON.stringify({
            token_type: "Bearer",
            scope: `${entra.apiScope} openid profile offline_access`,
            expires_in: 3600,
            ext_expires_in: 3600,
            access_token: fakeJwt({ aud: "api-client-id", scp: "access_as_user", grant, iat: now, exp: now + 3600 }),
            refresh_token: `refresh-${tokenGrants.length}`,
            id_token: fakeJwt({
              aud: entra.spaClientId,
              iss: `https://${TENANT_ID}.ciamlogin.com/${TENANT_ID}/v2.0`,
              oid: "oid-1",
              sub: "sub-1",
              tid: TENANT_ID,
              nonce,
              iat: now,
              exp: now + 3600,
              preferred_username: "user@example.com",
            }),
            client_info: clientInfo,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      const authorization = new Headers(init?.headers).get("Authorization");
      const claims = authorization
        ? (JSON.parse(Buffer.from(authorization.split(".")[1] ?? "", "base64url").toString()) as Record<
            string,
            unknown
          >)
        : null;
      apiCalls.push(claims ? `token from ${String(claims.grant)}` : "no token");
      return claims && acceptToken(claims)
        ? new Response(JSON.stringify({ id: "oid-1" }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        : new Response(JSON.stringify({ code: "invalid_token", status: 401, detail: "The token is not valid." }), {
            status: 401,
            headers: { "Content-Type": "application/problem+json" },
          });
    }),
  );

  // The return trip: the authorization response, as the redirect bridge hands it back.
  window.location.hash = `#code=auth-code&state=${encodeURIComponent(authorize.searchParams.get("state") ?? "")}&client_info=${clientInfo}`;
  const returnPage = new PublicClientApplication(msalConfiguration(entra));
  returnPage.setNavigationClient(navigationClient);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <EntraAuthProvider client={returnPage}>
        <Probe />
      </EntraAuthProvider>
    </QueryClientProvider>,
  );
  return { tokenGrants, apiCalls };
}

describe("EntraAuthProvider after the sign-in redirect", () => {
  beforeEach(() => {
    sessionStorage.clear();
    vi.spyOn(console, "info").mockImplementation(() => undefined);
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
  });

  it("attaches the token from the redirect to the first API request", async () => {
    const { apiCalls } = await signInRoundTrip(() => true);

    expect(await screen.findByText(/me:success/)).toHaveTextContent("status:signedIn expired:false");
    expect(apiCalls).toEqual(["token from authorization_code"]);
  });

  // Issue #10: the first requests after sign-in were rejected and the user had to sign in
  // a second time. A newly issued token is tried once before the session is expired.
  it("stays signed in when the API rejects the first token but accepts a new one", async () => {
    const { tokenGrants, apiCalls } = await signInRoundTrip((claims) => claims.grant === "refresh_token");

    expect(await screen.findByText(/me:success/)).toHaveTextContent("status:signedIn expired:false");
    expect(tokenGrants).toEqual(["authorization_code", "refresh_token"]);
    expect(apiCalls).toEqual(["token from authorization_code", "token from refresh_token"]);
  });

  it("expires the session when the new token is rejected too", async () => {
    const { apiCalls } = await signInRoundTrip(() => false);

    expect(await screen.findByText(/expired:true/)).toHaveTextContent("status:signedOut");
    expect(apiCalls).toEqual(["token from authorization_code", "token from refresh_token"]);
  });
});
