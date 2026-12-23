import { describe, expect, it } from "vitest";

import { entraAuthorityMetadata, entraKnownAuthorities } from "@/lib/config";

describe("entraKnownAuthorities", () => {
  it("trusts both the tenant-subdomain host and the tenant-ID issuer host", () => {
    expect(entraKnownAuthorities("jobassist", "00000000-1111-2222-3333-444444444444")).toEqual([
      "jobassist.ciamlogin.com",
      "00000000-1111-2222-3333-444444444444.ciamlogin.com",
    ]);
  });

  it("omits unset values so guest and dev modes never build a bogus host", () => {
    expect(entraKnownAuthorities("", "")).toEqual([]);
    expect(entraKnownAuthorities("jobassist", "")).toEqual(["jobassist.ciamlogin.com"]);
  });

  it("deduplicates when subdomain and tenant ID coincide", () => {
    expect(entraKnownAuthorities("jobassist", "jobassist")).toEqual(["jobassist.ciamlogin.com"]);
  });
});

describe("entraAuthorityMetadata", () => {
  const tenantId = "00000000-1111-2222-3333-444444444444";

  it("matches the External ID discovery document, so MSAL can skip fetching it", () => {
    expect(JSON.parse(entraAuthorityMetadata("jobassist", tenantId))).toEqual({
      authorization_endpoint: `https://jobassist.ciamlogin.com/${tenantId}/oauth2/v2.0/authorize`,
      token_endpoint: `https://jobassist.ciamlogin.com/${tenantId}/oauth2/v2.0/token`,
      end_session_endpoint: `https://jobassist.ciamlogin.com/${tenantId}/oauth2/v2.0/logout`,
      jwks_uri: `https://jobassist.ciamlogin.com/${tenantId}/discovery/v2.0/keys`,
      issuer: `https://${tenantId}.ciamlogin.com/${tenantId}/v2.0`,
    });
  });
});
