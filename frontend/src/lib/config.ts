/** Build-time configuration (Vite `VITE_*` variables). See `.env.example`. */

export type AuthMode = "entra" | "dev" | "none";

const env = import.meta.env;

function parseAuthMode(value: string | undefined): AuthMode {
  return value === "entra" || value === "dev" ? value : "none";
}

const requestedAuthMode = parseAuthMode(env.VITE_AUTH_MODE);
const entra = {
  tenantSubdomain: env.VITE_ENTRA_TENANT_SUBDOMAIN ?? "",
  tenantId: env.VITE_ENTRA_TENANT_ID ?? "",
  spaClientId: env.VITE_ENTRA_SPA_CLIENT_ID ?? "",
  apiScope: env.VITE_ENTRA_API_SCOPE ?? "",
};
const entraConfigured = Boolean(entra.tenantSubdomain && entra.tenantId && entra.spaClientId && entra.apiScope);

/**
 * Hosts MSAL may trust for an External ID tenant. Sign-in starts on the tenant-subdomain
 * host, but the issuer in discovery/tokens uses the tenant-ID host
 * (`https://{tenant-id}.ciamlogin.com/{tenant-id}/v2.0`); MSAL rejects that issuer
 * unless both hosts are listed in `knownAuthorities`.
 */
export function entraKnownAuthorities(tenantSubdomain: string, tenantId: string): string[] {
  return [...new Set([tenantSubdomain, tenantId].filter(Boolean).map((host) => `${host}.ciamlogin.com`))];
}

/**
 * The tenant's OpenID endpoints, handed to MSAL as `authorityMetadata` so it never has to
 * fetch `.well-known/openid-configuration` before redirecting to sign-in.
 *
 * Without this, every page load's first `loginRedirect`/`logoutRedirect` waits on that
 * discovery fetch (MSAL keeps the result in memory only), and the fetch has no timeout. When
 * it stalls, the redirect never starts and never rejects: Sign in just re-renders, with no
 * toast and no console output (issue #10). With the endpoints known up front, the redirect
 * starts right after PKCE generation, with no network round trip.
 *
 * The values mirror what `https://{subdomain}.ciamlogin.com/{tenant-id}/v2.0/.well-known/openid-configuration`
 * returns for an External ID tenant (see docs/setup/entra-external-id.md, step 4).
 */
export function entraAuthorityMetadata(tenantSubdomain: string, tenantId: string): string {
  const base = `https://${tenantSubdomain}.ciamlogin.com/${tenantId}`;
  return JSON.stringify({
    authorization_endpoint: `${base}/oauth2/v2.0/authorize`,
    token_endpoint: `${base}/oauth2/v2.0/token`,
    end_session_endpoint: `${base}/oauth2/v2.0/logout`,
    jwks_uri: `${base}/discovery/v2.0/keys`,
    issuer: `https://${tenantId}.ciamlogin.com/${tenantId}/v2.0`,
  });
}

export const config = {
  apiBaseUrl: (env.VITE_API_BASE_URL ?? "http://localhost:8000").replace(/\/+$/, ""),
  maxUploadBytes: Number(env.VITE_MAX_UPLOAD_BYTES ?? "5242880"),
  /**
   * `none` hides sign-in entirely: the app runs as the original guest-only tool. That is
   * also what happens when `entra` is requested but not fully configured, so a deployment
   * missing its variables degrades to the working demo instead of a broken sign-in button.
   */
  authMode: requestedAuthMode === "entra" && !entraConfigured ? "none" : requestedAuthMode,
  entra,
  repositoryUrl: "https://github.com/salmanfs815/ai-job-app-assist",
} as const;
