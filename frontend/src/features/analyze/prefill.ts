/**
 * Hand-off from the feed detail page into the Analyze flows. Carried in router
 * state (never the URL: job descriptions are long and personal), so a refresh
 * on /analyze simply starts blank again.
 */
export interface AnalyzePrefill {
  jobDescriptionText: string;
  companyName?: string;
  roleTitle?: string;
  resumeId?: string;
  action: "resume" | "cover";
}

export function prefillFromState(state: unknown): AnalyzePrefill | null {
  if (!state || typeof state !== "object") return null;
  const prefill = (state as { prefill?: unknown }).prefill;
  if (!prefill || typeof prefill !== "object") return null;
  const candidate = prefill as Partial<AnalyzePrefill>;
  if (typeof candidate.jobDescriptionText !== "string" || !candidate.jobDescriptionText) return null;
  return {
    jobDescriptionText: candidate.jobDescriptionText,
    companyName: typeof candidate.companyName === "string" ? candidate.companyName : undefined,
    roleTitle: typeof candidate.roleTitle === "string" ? candidate.roleTitle : undefined,
    resumeId: typeof candidate.resumeId === "string" ? candidate.resumeId : undefined,
    action: candidate.action === "cover" ? "cover" : "resume",
  };
}
