/** TanStack Query hooks. Every key includes the caller identity so caches never leak between accounts. */
import { keepPreviousData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useAuth, useIdentityKey } from "@/features/auth/auth-context";
import {
  api,
  type CompanyBoard,
  type CreateResumeInput,
  type FeedFilters,
  type MatchCriteria,
  type MatchStatus,
} from "@/lib/api";

export const queryKeys = {
  quota: (identity: string) => ["quota", identity] as const,
  me: (identity: string) => ["me", identity] as const,
  resumes: (identity: string) => ["resumes", identity] as const,
  resume: (identity: string, id: string) => ["resumes", identity, id] as const,
  feed: (identity: string, filters: FeedFilters) => ["feed", identity, filters] as const,
  feedItem: (identity: string, id: string) => ["feed", identity, "item", id] as const,
  unread: (identity: string) => ["feed", identity, "unread"] as const,
  insights: (identity: string) => ["insights", identity] as const,
  admin: (identity: string, days: number) => ["admin", identity, days] as const,
  watchlist: (identity: string) => ["watchlist", identity] as const,
};

export function useQuota() {
  const identity = useIdentityKey();
  const { status } = useAuth();
  return useQuery({
    queryKey: queryKeys.quota(identity),
    queryFn: ({ signal }) => api.getQuota(signal),
    enabled: status !== "loading",
    staleTime: 30_000,
  });
}

export function useMe() {
  const identity = useIdentityKey();
  const { status } = useAuth();
  return useQuery({
    queryKey: queryKeys.me(identity),
    queryFn: ({ signal }) => api.getMe(signal),
    enabled: status === "signedIn",
    staleTime: 60_000,
  });
}

export function useResumes() {
  const identity = useIdentityKey();
  const { status } = useAuth();
  return useQuery({
    queryKey: queryKeys.resumes(identity),
    queryFn: ({ signal }) => api.listResumes(signal),
    enabled: status === "signedIn",
  });
}

export function useCreateResume() {
  const identity = useIdentityKey();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: CreateResumeInput) => api.createResume(input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.resumes(identity) }),
  });
}

export function useUpdateResume() {
  const identity = useIdentityKey();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...changes }: { id: string; name?: string; isDefault?: boolean }) =>
      api.updateResume(id, changes),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.resumes(identity) }),
  });
}

export function useDeleteResume() {
  const identity = useIdentityKey();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.deleteResume(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.resumes(identity) }),
  });
}

export function useFeed(filters: FeedFilters) {
  const identity = useIdentityKey();
  const { status } = useAuth();
  return useInfiniteQuery({
    queryKey: queryKeys.feed(identity, filters),
    queryFn: ({ pageParam, signal }) => api.getFeed(filters, { cursor: pageParam, signal }),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) => lastPage.nextCursor,
    enabled: status === "signedIn",
    // A refetch would stamp a new visit and clear the unread flags being read.
    staleTime: 60_000,
    refetchOnWindowFocus: false,
  });
}

export function useFeedItem(id: string) {
  const identity = useIdentityKey();
  const { status } = useAuth();
  return useQuery({
    queryKey: queryKeys.feedItem(identity, id),
    queryFn: ({ signal }) => api.getFeedItem(id, signal),
    enabled: status === "signedIn" && Boolean(id),
  });
}

/** Unread count for the nav badge; peeks without stamping a feed visit. */
export function useUnreadCount() {
  const identity = useIdentityKey();
  const { status } = useAuth();
  return useQuery({
    queryKey: queryKeys.unread(identity),
    queryFn: async ({ signal }) => (await api.getFeed({}, { limit: 1, markVisited: false, signal })).unreadCount,
    enabled: status === "signedIn",
    staleTime: 60_000,
  });
}

export function useDismissFeedItem() {
  const identity = useIdentityKey();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.dismissFeedItem(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["feed", identity] });
    },
  });
}

export function useSetFeedItemStatus() {
  const identity = useIdentityKey();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, status }: { id: string; status: MatchStatus }) => api.setFeedItemStatus(id, status),
    // Also after a failure: a refused change usually means another tab moved it first.
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ["feed", identity] });
    },
  });
}

export function useScoreFeedItem() {
  const identity = useIdentityKey();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, resumeId }: { id: string; resumeId?: string }) => api.scoreFeedItem(id, resumeId),
    onSuccess: (_result, { id }) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.feedItem(identity, id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.quota(identity) });
    },
  });
}

export function useInsights() {
  const identity = useIdentityKey();
  const { status } = useAuth();
  return useQuery({
    queryKey: queryKeys.insights(identity),
    queryFn: ({ signal }) => api.getInsights(signal),
    enabled: status === "signedIn",
  });
}

/** Refused by the API unless the caller has the Admin role. */
export function useAdminAnalytics(days: number) {
  const identity = useIdentityKey();
  const { status } = useAuth();
  return useQuery({
    queryKey: queryKeys.admin(identity, days),
    queryFn: ({ signal }) => api.getAdminAnalytics(days, signal),
    enabled: status === "signedIn",
    placeholderData: keepPreviousData,
  });
}

export function useWatchlist() {
  const identity = useIdentityKey();
  const { status } = useAuth();
  return useQuery({
    queryKey: queryKeys.watchlist(identity),
    queryFn: ({ signal }) => api.getWatchlist(signal),
    enabled: status === "signedIn",
  });
}

export function useAddCompany() {
  const identity = useIdentityKey();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (company: Omit<CompanyBoard, "targetKey">) => api.addCompany(company),
    onSuccess: (watchlist) => queryClient.setQueryData(queryKeys.watchlist(identity), watchlist),
  });
}

export function useRemoveCompany() {
  const identity = useIdentityKey();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ platform, token }: Pick<CompanyBoard, "platform" | "token">) => api.removeCompany(platform, token),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.watchlist(identity) }),
  });
}

export function useSetCriteria() {
  const identity = useIdentityKey();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (criteria: MatchCriteria) => api.setCriteria(criteria),
    onSuccess: (watchlist) => queryClient.setQueryData(queryKeys.watchlist(identity), watchlist),
  });
}
