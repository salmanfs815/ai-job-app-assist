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
    cache: { cacheLocation: "localStorage" },
  };
}
