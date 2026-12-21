import type { MatchStatus } from "@/lib/api";

export const STATUS_LABELS: Record<MatchStatus, string> = {
  new: "New",
  saved: "Saved",
  applied: "Applied",
  interviewing: "Interviewing",
  offer: "Offer",
  rejected: "Rejected",
  dismissed: "Dismissed",
};
