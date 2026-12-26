import { Lock } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import { ChartCard, ColumnChart, Stat } from "@/components/charts/ChartCard";
import { Button } from "@/components/ui/button";
import { Alert, EmptyState, Skeleton } from "@/components/ui/feedback";
import { Label, NativeSelect } from "@/components/ui/form";
import type { AdminAnalytics, AdminDay } from "@/lib/api";
import { ApiError, errorMessage } from "@/lib/errors";
import { formatCount, formatDay, formatUsd } from "@/lib/format";
import { useAdminAnalytics } from "@/lib/queries";

const RANGES = [7, 30, 90];

const refusals = (day: AdminDay) => day.userQuotaRefusals + day.guestQuotaRefusals + day.budgetRefusals;

function AnalyticsContent({ data }: { data: AdminAnalytics }) {
  const { days, budget } = data;
  const total = (pick: (day: AdminDay) => number) => days.reduce((sum, day) => sum + pick(day), 0);
  const series = (pick: (day: AdminDay) => number) =>
    days.map((day) => ({ label: formatDay(day.date), value: pick(day) }));
  const table = (...picks: ((day: AdminDay) => string | number)[]) =>
    days.map((day) => [formatDay(day.date), ...picks.map((pick) => pick(day))]);
  const range = `in the last ${formatCount(days.length, "day")}`;

  return (
    <>
      <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat
          label="Accounts"
          value={data.accounts.toLocaleString()}
          note={`${total((day) => day.signups).toLocaleString()} new ${range}`}
        />
        <Stat label="Boards watched" value={data.watchedBoards.toLocaleString()} note="Polled by the watcher" />
        <Stat
          label="Generations"
          value={total((day) => day.generations).toLocaleString()}
          note={`${total((day) => day.guestGenerations).toLocaleString()} by guests, ${range}`}
        />
        <Stat
          label="AI budget used today"
          value={formatUsd(budget.spentUsd)}
          note={`Of ${formatUsd(budget.limitUsd)} per UTC day`}
        />
      </dl>

      <div className="grid gap-4 lg:grid-cols-2">
        <ChartCard
          title="Active users"
          description="Signed-in people seen each day."
          columns={["Day", "Active users", "New accounts"]}
          rows={table(
            (day) => day.activeUsers,
            (day) => day.signups,
          )}
        >
          <ColumnChart unit="Active users" rows={series((day) => day.activeUsers)} />
        </ChartCard>
        <ChartCard
          title="Generations"
          description="Suggestions, cover letters and scores produced each day."
          columns={["Day", "Total", "Signed in", "Guests"]}
          rows={table(
            (day) => day.generations,
            (day) => day.userGenerations,
            (day) => day.guestGenerations,
          )}
        >
          <ColumnChart unit="Generations" rows={series((day) => day.generations)} />
        </ChartCard>
        <ChartCard
          title="Estimated AI cost"
          description={`${formatUsd(total((day) => day.estimatedCostUsd))} ${range}, estimated from token counts.`}
          columns={["Day", "Cost", "Input tokens", "Output tokens"]}
          rows={table(
            (day) => formatUsd(day.estimatedCostUsd),
            (day) => day.inputTokens.toLocaleString(),
            (day) => day.outputTokens.toLocaleString(),
          )}
        >
          <ColumnChart unit="Cost" format={formatUsd} rows={series((day) => day.estimatedCostUsd)} />
        </ChartCard>
        <ChartCard
          title="Generations refused"
          description="Requests turned away by a daily limit or the budget."
          columns={["Day", "User limit", "Guest limit", "Budget"]}
          rows={table(
            (day) => day.userQuotaRefusals,
            (day) => day.guestQuotaRefusals,
            (day) => day.budgetRefusals,
          )}
        >
          <ColumnChart unit="Refused" rows={series(refusals)} />
        </ChartCard>
        <ChartCard
          className="lg:col-span-2"
          title="Posting updates"
          description="Updates from the watcher that were applied. Days with none can mean the watcher did not run."
          columns={["Day", "Applied", "Rejected"]}
          rows={table(
            (day) => day.eventsApplied,
            (day) => day.eventsRejected,
          )}
        >
          <ColumnChart unit="Applied" rows={series((day) => day.eventsApplied)} />
        </ChartCard>
      </div>
    </>
  );
}

export default function AdminPage() {
  const [days, setDays] = useState(30);
  const analytics = useAdminAnalytics(days);

  if (analytics.error instanceof ApiError && analytics.error.status === 403) {
    return (
      <EmptyState
        page
        icon={<Lock aria-hidden="true" />}
        title="This page is for administrators"
        action={
          <Button asChild variant="outline">
            <Link to="/feed">Go to your feed</Link>
          </Button>
        }
      >
        Your account does not have the Admin role. If it was just added, sign out and in again.
      </EmptyState>
    );
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-2">
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Admin</h1>
          <p className="text-pretty text-muted-foreground">
            How the service is used. Daily totals in UTC, nothing about individual people.
          </p>
        </div>
        <div className="space-y-2">
          <Label htmlFor="admin-range">Period</Label>
          <NativeSelect id="admin-range" value={days} onChange={(event) => setDays(Number(event.target.value))}>
            {RANGES.map((range) => (
              <option key={range} value={range}>
                Last {range} days
              </option>
            ))}
          </NativeSelect>
        </div>
      </header>

      {analytics.isPending ? (
        <div className="space-y-4" role="status" aria-label="Loading analytics">
          <Skeleton className="h-28 w-full" />
          <Skeleton className="h-72 w-full" />
        </div>
      ) : analytics.isError ? (
        <Alert
          variant="error"
          title="Analytics could not be loaded"
          action={
            <Button size="sm" variant="outline" onClick={() => void analytics.refetch()}>
              Try again
            </Button>
          }
        >
          {errorMessage(analytics.error)}
        </Alert>
      ) : (
        <AnalyticsContent data={analytics.data} />
      )}
    </div>
  );
}
