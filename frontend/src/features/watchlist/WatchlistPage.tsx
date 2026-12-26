import { Building2, Plus, SearchCheck, Trash2 } from "lucide-react";
import { useId, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Badge, EmptyState, Skeleton, Spinner } from "@/components/ui/feedback";
import { FieldError, FieldHint, Input, Label, NativeSelect, Textarea } from "@/components/ui/form";
import { api, type MatchCriteria, type ResolvedCompany } from "@/lib/api";
import { errorMessage } from "@/lib/errors";
import { useAddCompany, useRemoveCompany, useSetCriteria, useWatchlist } from "@/lib/queries";

const PLATFORM_LABELS = { greenhouse: "Greenhouse", lever: "Lever", ashby: "Ashby" } as const;

function parseList(value: string): string[] {
  return [
    ...new Set(
      value
        .split(/[,\n]/)
        .map((item) => item.trim())
        .filter(Boolean),
    ),
  ];
}

function AddCompany() {
  const inputId = useId();
  const [input, setInput] = useState("");
  const [resolved, setResolved] = useState<ResolvedCompany | null>(null);
  const [resolving, setResolving] = useState(false);
  const [error, setError] = useState("");
  const add = useAddCompany();
  const watchlist = useWatchlist();

  async function resolve(event: FormEvent) {
    event.preventDefault();
    setResolving(true);
    setError("");
    setResolved(null);
    try {
      setResolved(await api.resolveCompany(input.trim()));
    } catch (cause) {
      setError(errorMessage(cause, "That company board could not be validated."));
    } finally {
      setResolving(false);
    }
  }

  const alreadyWatching = resolved
    ? (watchlist.data?.companies ?? []).some(
        (company) => company.platform === resolved.platform && company.token === resolved.token,
      )
    : false;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Add a company</CardTitle>
        <CardDescription>
          Paste a careers page URL from Greenhouse, Lever or Ashby (for example boards.greenhouse.io/acme or
          jobs.lever.co/acme), or just the board name. We check the board once before adding it.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <form onSubmit={(event) => void resolve(event)} className="flex flex-col gap-2 sm:flex-row sm:items-end">
          <div className="flex-1 space-y-2">
            <Label htmlFor={inputId}>Careers URL or board name</Label>
            <Input
              id={inputId}
              value={input}
              maxLength={500}
              autoComplete="off"
              placeholder="https://boards.greenhouse.io/acme"
              onChange={(event) => {
                setInput(event.target.value);
                setResolved(null);
                setError("");
              }}
            />
          </div>
          <Button type="submit" variant="secondary" disabled={resolving || !input.trim()}>
            {resolving ? <Spinner /> : <SearchCheck aria-hidden="true" />}
            {resolving ? "Checking…" : "Check board"}
          </Button>
        </form>

        {error ? <FieldError>{error}</FieldError> : null}

        {resolved ? (
          <div className="space-y-3 rounded-lg border bg-card p-4" role="status">
            <p className="text-sm">
              Found <strong>{resolved.companyName ?? resolved.token}</strong> on {PLATFORM_LABELS[resolved.platform]}
              {resolved.region === "eu" ? " (EU)" : ""} with{" "}
              <strong>
                {resolved.openRoles} open role{resolved.openRoles === 1 ? "" : "s"}
              </strong>
              .
            </p>
            {alreadyWatching ? (
              <p className="text-sm text-muted-foreground">You are already watching this company.</p>
            ) : (
              <Button
                disabled={add.isPending}
                onClick={() =>
                  add.mutate(
                    {
                      platform: resolved.platform,
                      token: resolved.token,
                      region: resolved.region,
                      companyName: resolved.companyName,
                    },
                    {
                      onSuccess: () => {
                        toast.success(`Now watching ${resolved.companyName ?? resolved.token}.`);
                        setInput("");
                        setResolved(null);
                      },
                      onError: (cause) => setError(errorMessage(cause)),
                    },
                  )
                }
              >
                {add.isPending ? <Spinner /> : <Plus aria-hidden="true" />}
                Watch {resolved.companyName ?? resolved.token}
              </Button>
            )}
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}

function CriteriaForm({ criteria }: { criteria: MatchCriteria }) {
  const includeId = useId();
  const excludeId = useId();
  const locationsId = useId();
  const remoteId = useId();
  const titleOnlyId = useId();
  const [include, setInclude] = useState(criteria.includeKeywords.join(", "));
  const [exclude, setExclude] = useState(criteria.excludeKeywords.join(", "));
  const [locations, setLocations] = useState(criteria.locations.join(", "));
  const [titleOnly, setTitleOnly] = useState(criteria.titleOnly);
  const [remote, setRemote] = useState<MatchCriteria["remote"]>(criteria.remote);
  const save = useSetCriteria();

  // Keep the form in sync when the saved criteria change elsewhere.
  const savedKey = JSON.stringify(criteria);
  const [seenKey, setSeenKey] = useState(savedKey);
  if (savedKey !== seenKey) {
    setSeenKey(savedKey);
    setInclude(criteria.includeKeywords.join(", "));
    setExclude(criteria.excludeKeywords.join(", "));
    setLocations(criteria.locations.join(", "));
    setTitleOnly(criteria.titleOnly);
    setRemote(criteria.remote);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate(
      {
        includeKeywords: parseList(include),
        excludeKeywords: parseList(exclude),
        titleOnly,
        locations: parseList(locations),
        remote,
      },
      {
        onSuccess: () => toast.success("Match criteria saved. New postings will use them."),
        onError: (cause) => toast.error(errorMessage(cause)),
      },
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Match criteria</CardTitle>
        <CardDescription>
          A posting reaches your feed when it matches these rules. Leave a field empty to accept everything for it.
          Criteria apply to postings ingested after you save; existing feed items stay.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor={includeId}>Include keywords</Label>
            <Textarea
              id={includeId}
              className="min-h-20"
              value={include}
              placeholder="backend, platform engineer, python"
              onChange={(event) => setInclude(event.target.value)}
            />
            <FieldHint>Comma-separated. At least one must appear as a whole word.</FieldHint>
          </div>
          <div className="flex items-center gap-2">
            <input
              id={titleOnlyId}
              type="checkbox"
              className="size-4 accent-primary"
              checked={titleOnly}
              onChange={(event) => setTitleOnly(event.target.checked)}
            />
            <Label htmlFor={titleOnlyId}>Match include keywords in the title only</Label>
          </div>
          <div className="space-y-2">
            <Label htmlFor={excludeId}>Exclude keywords</Label>
            <Textarea
              id={excludeId}
              className="min-h-20"
              value={exclude}
              placeholder="intern, sales, manager"
              onChange={(event) => setExclude(event.target.value)}
            />
            <FieldHint>Postings whose title contains any of these are skipped.</FieldHint>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor={locationsId}>Locations</Label>
              <Input
                id={locationsId}
                value={locations}
                placeholder="Vancouver, Remote - Canada"
                autoComplete="off"
                onChange={(event) => setLocations(event.target.value)}
              />
              <FieldHint>Comma-separated; a posting location must contain one of them.</FieldHint>
            </div>
            <div className="space-y-2">
              <Label htmlFor={remoteId}>Workplace</Label>
              <NativeSelect
                id={remoteId}
                value={remote}
                onChange={(event) => setRemote(event.target.value as MatchCriteria["remote"])}
              >
                <option value="any">Any workplace</option>
                <option value="remote">Remote only</option>
                <option value="hybrid">Hybrid only</option>
                <option value="onsite">On-site only</option>
              </NativeSelect>
            </div>
          </div>
          {save.isError ? <FieldError>{errorMessage(save.error)}</FieldError> : null}
          <Button type="submit" disabled={save.isPending}>
            {save.isPending ? <Spinner /> : null}
            Save criteria
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

export default function WatchlistPage() {
  const watchlist = useWatchlist();
  const remove = useRemoveCompany();
  const companies = watchlist.data?.companies ?? [];

  return (
    <div className="space-y-6">
      <header className="space-y-2">
        <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Watchlist</h1>
        <p className="text-pretty text-muted-foreground">
          Companies whose job boards you follow. New postings that match your criteria appear in your{" "}
          <Link className="underline underline-offset-4" to="/feed">
            feed
          </Link>
          .
        </p>
      </header>

      <AddCompany />

      {watchlist.isPending ? (
        <div className="space-y-3" role="status" aria-label="Loading watchlist">
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-20 w-full" />
        </div>
      ) : watchlist.isError ? (
        <Alert
          variant="error"
          title="Your watchlist could not be loaded"
          action={
            <Button size="sm" variant="outline" onClick={() => void watchlist.refetch()}>
              Try again
            </Button>
          }
        >
          {errorMessage(watchlist.error)}
        </Alert>
      ) : (
        <>
          {companies.length === 0 ? (
            <EmptyState icon={<Building2 aria-hidden="true" />} title="No companies yet">
              Add a company above and its new postings will start matching against your criteria below.
            </EmptyState>
          ) : (
            <section aria-labelledby="companies-heading" className="space-y-3">
              <h2 id="companies-heading" className="text-lg font-semibold">
                Companies you watch ({companies.length})
              </h2>
              <ul className="space-y-3">
                {companies.map((company) => (
                  <li
                    key={company.targetKey}
                    className="flex flex-col gap-3 rounded-xl border bg-card p-4 sm:flex-row sm:items-center sm:p-5"
                  >
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="font-semibold wrap-anywhere">{company.companyName ?? company.token}</h3>
                        <Badge variant="outline">
                          {PLATFORM_LABELS[company.platform]}
                          {company.region === "eu" ? " · EU" : ""}
                        </Badge>
                      </div>
                      <p className="text-sm text-muted-foreground">Board: {company.token}</p>
                    </div>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={remove.isPending}
                      aria-label={`Remove ${company.companyName ?? company.token} from your watchlist`}
                      onClick={() =>
                        remove.mutate(
                          { platform: company.platform, token: company.token },
                          {
                            onSuccess: () => toast.success(`Stopped watching ${company.companyName ?? company.token}.`),
                            onError: (cause) => toast.error(errorMessage(cause)),
                          },
                        )
                      }
                    >
                      <Trash2 aria-hidden="true" /> Remove
                    </Button>
                  </li>
                ))}
              </ul>
            </section>
          )}
          <CriteriaForm criteria={watchlist.data.criteria} />
        </>
      )}
    </div>
  );
}
