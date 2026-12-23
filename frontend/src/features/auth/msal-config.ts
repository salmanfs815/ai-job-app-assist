import type { Configuration } from "@azure/msal-browser";

import { config, entraAuthorityMetadata, entraKnownAuthorities } from "@/lib/config";

/** MSAL settings for the External ID tenant this build is configured for. */
export function msalConfiguration(entra: typeof config.entra = config.entra): Configuration {
  return {
    auth: {
      clientId: entra.spaClientId,
      authority: `https://${entra.tenantSubdomain}.ciamlogin.com/`,
      knownAuthorities: entraKnownAuthorities(entra.tenantSubdomain, entra.tenantId),
      // Known endpoints: loginRedirect navigates without first waiting on an OpenID
      // discovery fetch that can stall with no timeout (issue #10).
      authorityMetadata: entraAuthorityMetadata(entra.tenantSubdomain, entra.tenantId),
      redirectUri: `${window.location.origin}/redirect.html`,
      postLogoutRedirectUri: window.location.origin,
    },
    // sessionStorage, not localStorage: MSAL v5 encrypts the localStorage
    // cache with a key held in a SameSite=None session cookie
    // (msal.cache.encryption). If that cookie is not readable on a later page
    // load — observed in Firefox, issue #10: authorize + token redemption
    // succeed and encrypted entries sit in localStorage, yet the app renders
    // signed out even after hard refresh — initialize() generates a fresh
    // key and importExistingCache silently drops every cached account/token
    // encrypted under the old one. sessionStorage is unencrypted, survives
    // the redirect round trip and refresh, and needs no cookie. Tradeoff:
    // the session is tab-scoped, so a new tab starts signed out (one click
    // re-authenticates silently via the Entra session).
    cache: { cacheLocation: "sessionStorage" },
  };
}
