import { Building2, Inbox, SearchX, X } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Alert, Badge, EmptyState, Skeleton, Spinner } from "@/components/ui/feedback";
import { Input, Label, NativeSelect } from "@/components/ui/form";
import { StatusMenu } from "@/features/feed/StatusMenu";
import { STATUS_LABELS } from "@/features/feed/status";
import type { FeedFilters, FeedItem, MatchStatus } from "@/lib/api";
import { errorMessage } from "@/lib/errors";
import { formatDate } from "@/lib/format";
import { useIdentityKey } from "@/features/auth/auth-context";
import { queryKeys, useDismissFeedItem, useFeed, useWatchlist } from "@/lib/queries";

function FeedCard({ item }: { item: FeedItem }) {
  const dismiss = useDismissFeedItem();
  const title = item.title ?? "Untitled posting";
  return (
    <li className="rounded-xl border bg-card p-4 sm:p-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start">
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-semibold">
              <Link className="underline-offset-4 hover:underline" to={`/feed/${encodeURIComponent(item.id)}`}>
                {title}
              </Link>
            </h2>
            {item.unread ? <Badge>Unread</Badge> : null}
            {item.postingClosed ? <Badge variant="warning">No longer listed</Badge> : null}
            {item.latestScore ? (
              <Badge variant="success">
                Score {item.latestScore.score}/100{item.latestScore.demo ? " (demo)" : ""}
              </Badge>
            ) : null}
          </div>
          <p className="text-sm text-muted-foreground">
            {[item.company, item.locations.join(" · ")].filter(Boolean).join(" — ")}
            {item.company || item.locations.length ? " · " : ""}
            matched {formatDate(item.createdAt)}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <StatusMenu item={item} />
          {item.status !== "dismissed" ? (
            <Button
              variant="ghost"
              size="sm"
              disabled={dismiss.isPending}
              aria-label={`Dismiss ${title}`}
              onClick={() =>
                dismiss.mutate(item.id, {
                  onSuccess: () => toast.success("Dismissed. Find it again with the Dismissed filter."),
                  onError: (cause) => toast.error(errorMessage(cause)),
                })
              }
            >
              <X aria-hidden="true" /> Dismiss
            </Button>
          ) : null}
        </div>
      </div>
    </li>
  );
}

export default function FeedPage() {
  const searchId = useId();
  const companyId = useId();
  const statusId = useId();
  const fromId = useId();
  const toId = useId();

  const [draft, setDraft] = useState({ q: "", company: "", status: "" as MatchStatus | "", from: "", to: "" });
  const [filters, setFilters] = useState<FeedFilters>({});
  const feed = useFeed(filters);
  const watchlist = useWatchlist();
  const identity = useIdentityKey();
  const queryClient = useQueryClient();

  // Opening the feed stamps the visit server-side; refresh the nav badge to match.
  const firstPageLoaded = Boolean(feed.data?.pages[0]);
  useEffect(() => {
    if (firstPageLoaded) void queryClient.invalidateQueries({ queryKey: queryKeys.unread(identity) });
  }, [firstPageLoaded, identity, queryClient]);

  const items = feed.data?.pages.flatMap((page) => page.items) ?? [];
  const unreadCount = feed.data?.pages[0]?.unreadCount ?? 0;
  const hasFilters = Object.values(filters).some(Boolean);
  const watchingCount = watchlist.data?.companies.length;

  function apply(event: FormEvent) {
    event.preventDefault();
    setFilters({
      q: draft.q.trim() || undefined,
      company: draft.company.trim() || undefined,
      status: draft.status || undefined,
      // Date inputs are days; the API filters on instants (UTC).
      from: draft.from ? `${draft.from}T00:00:00.000Z` : undefined,
      to: draft.to ? `${draft.to}T23:59:59.999Z` : undefined,
    });
  }

  function clear() {
    setDraft({ q: "", company: "", status: "", from: "", to: "" });
    setFilters({});
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-2">
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Your feed</h1>
          <p className="text-pretty text-muted-foreground">
            New postings from the companies you watch, matched against your criteria.
          </p>
        </div>
        <Button asChild variant="outline">
          <Link to="/watchlist">
            <Building2 aria-hidden="true" /> Manage watchlist
          </Link>
        </Button>
      </header>

      {unreadCount > 0 ? (
        <Alert variant="info" title={`${unreadCount} new since your last visit`}>
          Unread postings are marked below. They will count as read on your next visit.
        </Alert>
      ) : null}

      <form
        onSubmit={apply}
        aria-label="Filter feed"
        className="grid gap-3 rounded-xl border bg-card p-4 sm:grid-cols-2 lg:grid-cols-6"
      >
        <div className="space-y-2 lg:col-span-3">
          <Label htmlFor={searchId}>Search title, company or location</Label>
          <Input
            id={searchId}
            value={draft.q}
            autoComplete="off"
            placeholder="backend"
            onChange={(event) => setDraft({ ...draft, q: event.target.value })}
          />
        </div>
        <div className="space-y-2 lg:col-span-3">
          <Label htmlFor={companyId}>Company</Label>
          <Input
            id={companyId}
            value={draft.company}
            autoComplete="off"
            placeholder="Acme"
            onChange={(event) => setDraft({ ...draft, company: event.target.value })}
          />
        </div>
        <div className="space-y-2 lg:col-span-2">
          <Label htmlFor={statusId}>Status</Label>
          <NativeSelect
            id={statusId}
            value={draft.status}
            onChange={(event) => setDraft({ ...draft, status: event.target.value as MatchStatus | "" })}
          >
            <option value="">Active (not dismissed)</option>
            {(Object.keys(STATUS_LABELS) as MatchStatus[]).map((status) => (
              <option key={status} value={status}>
                {STATUS_LABELS[status]}
              </option>
            ))}
          </NativeSelect>
        </div>
        <div className="space-y-2">
          <Label htmlFor={fromId}>Matched from</Label>
          <Input
            id={fromId}
            type="date"
            value={draft.from}
            onChange={(event) => setDraft({ ...draft, from: event.target.value })}
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor={toId}>Matched to</Label>
          <Input
            id={toId}
            type="date"
            value={draft.to}
            onChange={(event) => setDraft({ ...draft, to: event.target.value })}
          />
        </div>
        <div className="flex items-end gap-2">
          <Button type="submit">Apply filters</Button>
          {hasFilters ? (
            <Button type="button" variant="ghost" onClick={clear}>
              Clear
            </Button>
          ) : null}
        </div>
      </form>

      {feed.isPending ? (
        <div className="space-y-3" role="status" aria-label="Loading feed">
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-24 w-full" />
        </div>
      ) : feed.isError ? (
        <Alert
          variant="error"
          title="Your feed could not be loaded"
          action={
            <Button size="sm" variant="outline" onClick={() => void feed.refetch()}>
              Try again
            </Button>
          }
        >
          {errorMessage(feed.error)}
        </Alert>
      ) : items.length === 0 ? (
        hasFilters ? (
          <EmptyState
            icon={<SearchX aria-hidden="true" />}
            title="Nothing matches those filters"
            action={
              <Button variant="outline" onClick={clear}>
                Clear filters
              </Button>
            }
          >
            Try a broader search, or check the Dismissed status if you dismissed the posting earlier.
          </EmptyState>
        ) : watchingCount === 0 ? (
          <EmptyState
            icon={<Building2 aria-hidden="true" />}
            title="Add companies to start your feed"
            action={
              <Button asChild>
                <Link to="/watchlist">Add a company</Link>
              </Button>
            }
          >
            Your feed fills with new postings from companies on your watchlist that match your criteria. Add your first
            company to get started.
          </EmptyState>
        ) : (
          <EmptyState
            icon={<Inbox aria-hidden="true" />}
            title="No matching postings yet"
            action={
              <Button asChild variant="outline">
                <Link to="/watchlist">Review watchlist and criteria</Link>
              </Button>
            }
          >
            When a watched company posts a role that matches your criteria, it will appear here.
          </EmptyState>
        )
      ) : (
        <>
          <ul className="space-y-3" aria-label="Matched postings">
            {items.map((item) => (
              <FeedCard key={item.id} item={item} />
            ))}
          </ul>
          {feed.hasNextPage ? (
            <div className="flex justify-center">
              <Button variant="outline" disabled={feed.isFetchingNextPage} onClick={() => void feed.fetchNextPage()}>
                {feed.isFetchingNextPage ? <Spinner /> : null}
                {feed.isFetchingNextPage ? "Loading…" : "Load more postings"}
              </Button>
            </div>
          ) : null}
        </>
      )}
    </div>
  );
}
