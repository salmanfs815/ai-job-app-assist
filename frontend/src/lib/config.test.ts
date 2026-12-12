import { describe, expect, it } from "vitest";

import { entraKnownAuthorities } from "@/lib/config";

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
