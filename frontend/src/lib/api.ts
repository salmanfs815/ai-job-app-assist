/**
 * Typed client for the backend API.
 *
 * Authentication is pluggable: the active auth provider registers a function that
 * returns the headers to attach (a bearer token, a dev header, or nothing for guests)
 * and a callback for when the API says the session is no longer valid.
 */
import { config } from "@/lib/config";
import { type ApiError, errorFromResponse, isAbortError, NetworkError } from "@/lib/errors";

export type OcrStatus = "used" | "failed" | "not_used";

export interface Quota {
  scope: "user" | "guest";
  limit: number;
  used: number;
  remaining: number;
  resetsAt: string;
  llmAvailable: boolean;
  demo: boolean;
}

export interface Me {
  id: string;
  email: string | null;
  displayName: string | null;
  roles: string[];
  createdAt: string;
  quota: Quota;
}

export interface ResumeSummary {
  id: string;
  name: string;
  isDefault: boolean;
  charCount: number;
  sourceFilename: string | null;
  ocrStatus: OcrStatus;
  version: number;
  createdAt: string;
  updatedAt: string;
}

export interface ResumeDetail extends ResumeSummary {
  text: string;
}

export interface ResumeList {
  items: ResumeSummary[];
  nextCursor: string | null;
}

export interface CreateResumeInput {
  name: string;
  text: string;
  sourceFilename?: string | null;
  ocrStatus?: OcrStatus;
  makeDefault?: boolean;
}

export interface ExtractedDocument {
  text: string;
  ocrStatus: OcrStatus;
}

export interface GenerationInput {
  resume_text: string;
  job_description_text: string;
  tone: string;
  company_name?: string;
  role_title?: string;
}

export type MatchStatus = "new" | "saved" | "applied" | "interviewing" | "offer" | "rejected" | "dismissed";

export interface ScoreSummary {
  resumeId: string;
  score: number;
  scoredAt: string;
  demo: boolean;
}

export interface FeedItem {
  id: string;
  title: string | null;
  company: string | null;
  locations: string[];
  url: string | null;
  status: MatchStatus;
  /**
   * Statuses the API accepts next; the transition rules live there. Missing while a new
   * frontend talks to an API that has not rolled out yet.
   */
  allowedStatuses?: MatchStatus[];
  postingClosed: boolean;
  unread: boolean;
  createdAt: string;
  updatedAt: string;
  latestScore: ScoreSummary | null;
}

export interface FeedPage {
  items: FeedItem[];
  nextCursor: string | null;
  unreadCount: number;
  lastVisitAt: string | null;
}

export interface StageCount {
  status: MatchStatus;
  count: number;
}

export interface SkillDemand {
  skill: string;
  postings: number;
}

export interface Insights {
  totalMatches: number;
  /** Weeks start on a Monday (UTC), oldest first. */
  weekly: { weekStart: string; matches: number }[];
  companies: { company: string; matches: number; applied: number }[];
  /** Postings that reached each stage or went further. */
  funnel: StageCount[];
  /** Postings in each status right now. */
  statuses: StageCount[];
  medianDaysToApplied: number | null;
  applications: number;
  skills: {
    /** Null without a saved resume to compare with. */
    resumeName: string | null;
    postingsAnalyzed: number;
    missing: SkillDemand[];
    covered: SkillDemand[];
  };
}

/** One UTC day of service-wide counts. */
export interface AdminDay {
  date: string;
  signups: number;
  activeUsers: number;
  generations: number;
  userGenerations: number;
  guestGenerations: number;
  inputTokens: number;
  outputTokens: number;
  estimatedCostUsd: number;
  userQuotaRefusals: number;
  guestQuotaRefusals: number;
  budgetRefusals: number;
  eventsApplied: number;
  eventsRejected: number;
}

export interface AdminAnalytics {
  accounts: number;
  watchedBoards: number;
  budget: { limitUsd: number; spentUsd: number; resetsAt: string };
  /** Oldest first, today last. */
  days: AdminDay[];
}

export interface FeedFilters {
  status?: MatchStatus | "";
  company?: string;
  q?: string;
  from?: string;
  to?: string;
}

export interface CachedScore extends ScoreSummary {
  rationale: string;
  strengths: string[];
  gaps: string[];
}

export interface FeedDetail extends FeedItem {
  descriptionText: string | null;
  applyUrl: string | null;
  department: string | null;
  employmentType: string | null;
  remote: string | null;
  compensation: { min: number | null; max: number | null; currency: string | null; interval: string | null } | null;
  publishedAt: string | null;
  history: { status: MatchStatus; at: string }[];
  scores: CachedScore[];
}

export interface ScoreResult {
  matchId: string;
  resumeId: string;
  resumeName: string;
  score: number;
  rationale: string;
  strengths: string[];
  gaps: string[];
  scoredAt: string;
  cached: boolean;
  demo: boolean;
}

export type BoardPlatform = "greenhouse" | "lever" | "ashby";

export interface CompanyBoard {
  platform: BoardPlatform;
  token: string;
  region: "global" | "eu";
  companyName: string | null;
  targetKey: string;
}

export interface MatchCriteria {
  includeKeywords: string[];
  excludeKeywords: string[];
  titleOnly: boolean;
  locations: string[];
  remote: "any" | "remote" | "hybrid" | "onsite";
}

export interface Watchlist {
  companies: CompanyBoard[];
  criteria: MatchCriteria;
  updatedAt: string | null;
}

export interface ResolvedCompany {
  platform: BoardPlatform;
  token: string;
  region: "global" | "eu";
  companyName: string | null;
  openRoles: number;
}

/**
 * Returns the headers to attach. `forceRefresh` asks for a newly issued token instead of a
 * cached one; it is used once, to retry a request whose token the API rejected.
 */
type AuthHeadersProvider = (options?: { forceRefresh?: boolean }) => Promise<Record<string, string>>;
type UnauthorizedHandler = (error: ApiError) => void;

let authHeadersProvider: AuthHeadersProvider = () => Promise.resolve({});
let unauthorizedHandler: UnauthorizedHandler = () => undefined;

/** Called by the auth provider. Returns a function that restores the previous hooks. */
export function configureApiAuth(hooks: {
  getAuthHeaders: AuthHeadersProvider;
  onUnauthorized: UnauthorizedHandler;
}): () => void {
  const previous = { authHeadersProvider, unauthorizedHandler };
  authHeadersProvider = hooks.getAuthHeaders;
  unauthorizedHandler = hooks.onUnauthorized;
  return () => {
    authHeadersProvider = previous.authHeadersProvider;
    unauthorizedHandler = previous.unauthorizedHandler;
  };
}

interface RequestOptions {
  method?: string;
  json?: unknown;
  body?: BodyInit;
  signal?: AbortSignal;
  fallbackError?: string;
}

/** Performs a request and returns the raw response, throwing `ApiError` for non-2xx statuses. */
export async function apiRequest(path: string, options: RequestOptions = {}): Promise<Response> {
  let body = options.body;
  const contentHeaders: Record<string, string> = {};
  if (options.json !== undefined) {
    contentHeaders["Content-Type"] = "application/json";
    body = JSON.stringify(options.json);
  }

  const send = async (authHeaders: Record<string, string>): Promise<Response> => {
    try {
      return await fetch(`${config.apiBaseUrl}${path}`, {
        method: options.method ?? "GET",
        headers: { Accept: "application/json", ...contentHeaders, ...authHeaders },
        body,
        signal: options.signal,
      });
    } catch (error) {
      if (isAbortError(error)) throw error;
      throw new NetworkError();
    }
  };

  let authHeaders = await authHeadersProvider();
  let response = await send(authHeaders);

  // A rejected token is retried once with a newly issued one before the session is
  // treated as expired. Issue #10: right after the sign-in redirect, the first requests'
  // token was rejected while a later one worked, so the user was asked to sign in twice.
  if (response.status === 401 && "Authorization" in authHeaders) {
    const rejected = await errorFromResponse(response, options.fallbackError ?? "The request failed.");
    // The API's reason (code + message) names which token check failed. No token or user data.
    const reason = typeof rejected.problem?.detail === "string" ? rejected.problem.detail : rejected.message;
    console.warn(`API rejected the token for ${path}: ${rejected.code}: ${reason}`);
    const refreshed = await authHeadersProvider({ forceRefresh: true });
    if (!("Authorization" in refreshed)) {
      unauthorizedHandler(rejected);
      throw rejected;
    }
    authHeaders = refreshed;
    response = await send(authHeaders);
    if (response.ok) console.info(`Retry with a new token for ${path} succeeded`);
  }

  if (!response.ok) {
    const error = await errorFromResponse(response, options.fallbackError ?? "The request failed.");
    if (error.isUnauthorized && "Authorization" in authHeaders) unauthorizedHandler(error);
    throw error;
  }
  return response;
}

async function apiJson<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const response = await apiRequest(path, options);
  return (await response.json()) as T;
}

export const api = {
  getQuota: (signal?: AbortSignal) => apiJson<Quota>("/quota", { signal }),

  getMe: (signal?: AbortSignal) => apiJson<Me>("/me", { signal }),

  deleteAccount: () =>
    apiJson<{ deleted: true; resumes: number; results: number; usageRecords: number }>("/me", {
      method: "DELETE",
      fallbackError: "Your account could not be deleted.",
    }),

  listResumes: (signal?: AbortSignal) => apiJson<ResumeList>("/resumes", { signal }),

  getResume: (id: string, signal?: AbortSignal) =>
    apiJson<ResumeDetail>(`/resumes/${encodeURIComponent(id)}`, { signal }),

  createResume: (input: CreateResumeInput) =>
    apiJson<ResumeDetail>("/resumes", { method: "POST", json: input, fallbackError: "The resume could not be saved." }),

  updateResume: (id: string, changes: { name?: string; isDefault?: boolean }) =>
    apiJson<ResumeSummary>(`/resumes/${encodeURIComponent(id)}`, {
      method: "PATCH",
      json: changes,
      fallbackError: "The resume could not be updated.",
    }),

  deleteResume: async (id: string): Promise<void> => {
    await apiRequest(`/resumes/${encodeURIComponent(id)}`, {
      method: "DELETE",
      fallbackError: "The resume could not be deleted.",
    });
  },

  async extractDocument(
    kind: "resume" | "job-description",
    file: File,
    signal?: AbortSignal,
  ): Promise<ExtractedDocument> {
    const isResume = kind === "resume";
    const form = new FormData();
    form.append(isResume ? "resume_file" : "job_description_file", file);
    const data = await apiJson<{ resume_text?: string; job_description_text?: string; ocr_status: OcrStatus }>(
      isResume ? "/resume/extract" : "/job-description/extract",
      {
        method: "POST",
        body: form,
        signal,
        fallbackError: `${isResume ? "Resume" : "Job description"} extraction failed.`,
      },
    );
    return { text: (isResume ? data.resume_text : data.job_description_text) ?? "", ocrStatus: data.ocr_status };
  },

  getFeed: (
    filters: FeedFilters = {},
    options: { cursor?: string | null; limit?: number; markVisited?: boolean; signal?: AbortSignal } = {},
  ) => {
    const params = new URLSearchParams();
    if (filters.status) params.set("status", filters.status);
    if (filters.company) params.set("company", filters.company);
    if (filters.q) params.set("q", filters.q);
    if (filters.from) params.set("from", filters.from);
    if (filters.to) params.set("to", filters.to);
    if (options.cursor) params.set("cursor", options.cursor);
    if (options.limit) params.set("limit", String(options.limit));
    if (options.markVisited === false) params.set("markVisited", "false");
    const query = params.toString();
    return apiJson<FeedPage>(`/feed${query ? `?${query}` : ""}`, { signal: options.signal });
  },

  getFeedItem: (id: string, signal?: AbortSignal) => apiJson<FeedDetail>(`/feed/${encodeURIComponent(id)}`, { signal }),

  scoreFeedItem: (id: string, resumeId?: string) =>
    apiJson<ScoreResult>(`/feed/${encodeURIComponent(id)}/score`, {
      method: "POST",
      json: resumeId ? { resumeId } : {},
      fallbackError: "The posting could not be scored.",
    }),

  setFeedItemStatus: (id: string, status: MatchStatus) =>
    apiJson<FeedItem>(`/feed/${encodeURIComponent(id)}`, {
      method: "PATCH",
      json: { status },
      fallbackError: "The status could not be changed.",
    }),

  dismissFeedItem: (id: string) =>
    apiJson<FeedItem>(`/feed/${encodeURIComponent(id)}/dismiss`, {
      method: "POST",
      json: {},
      fallbackError: "The posting could not be dismissed.",
    }),

  getInsights: (signal?: AbortSignal) => apiJson<Insights>("/insights", { signal }),

  getAdminAnalytics: (days: number, signal?: AbortSignal) =>
    apiJson<AdminAnalytics>(`/admin/analytics?days=${days}`, { signal }),

  getWatchlist: (signal?: AbortSignal) => apiJson<Watchlist>("/watchlist", { signal }),

  resolveCompany: (input: string) =>
    apiJson<ResolvedCompany>("/watchlist/companies:resolve", {
      method: "POST",
      json: { input },
      fallbackError: "That company board could not be validated.",
    }),

  addCompany: (company: Omit<CompanyBoard, "targetKey">) =>
    apiJson<Watchlist>("/watchlist/companies", {
      method: "POST",
      json: company,
      fallbackError: "The company could not be added.",
    }),

  removeCompany: async (platform: BoardPlatform, token: string): Promise<void> => {
    await apiRequest(`/watchlist/companies/${platform}/${encodeURIComponent(token)}`, {
      method: "DELETE",
      fallbackError: "The company could not be removed.",
    });
  },

  setCriteria: (criteria: MatchCriteria) =>
    apiJson<Watchlist>("/watchlist/criteria", {
      method: "PUT",
      json: criteria,
      fallbackError: "Your criteria could not be saved.",
    }),

  /** Starts a streamed generation. The caller consumes the SSE body with `consumeEventStream`. */
  startGeneration: (kind: "resume-suggestions" | "cover-letter", input: GenerationInput, signal?: AbortSignal) =>
    apiRequest(`/generate/${kind}`, { method: "POST", json: input, signal, fallbackError: "Generation failed." }),
};
