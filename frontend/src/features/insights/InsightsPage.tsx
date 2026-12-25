import { ChartNoAxesColumn } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, EmptyState, Skeleton } from "@/components/ui/feedback";
import { STATUS_LABELS } from "@/features/feed/status";
import { ChartCard, ColumnChart, RankedBars } from "@/features/insights/ChartCard";
import type { Insights, MatchStatus } from "@/lib/api";
import { errorMessage } from "@/lib/errors";
import { formatCount } from "@/lib/format";
import { useInsights } from "@/lib/queries";

function weekLabel(weekStart: string): string {
  // A calendar date, not an instant: format it in UTC or it slips a day west of Greenwich.
  return new Date(`${weekStart}T00:00:00Z`).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}

function stageLabel(status: MatchStatus): string {
  return status === "new" ? "Matched" : STATUS_LABELS[status];
}

function Stat({ label, value, note }: { label: string; value: string; note: string }) {
  return (
    // One plain element: a <dl> allows only a single wrapper around each term and its value.
    <div className="rounded-xl border bg-card p-5 text-card-foreground shadow-xs sm:p-6">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="mt-1">
        <span className="block text-3xl font-semibold">{value}</span>
        <span className="mt-1 block text-sm text-muted-foreground">{note}</span>
      </dd>
    </div>
  );
}

function MessageCard({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardDescription>{children}</CardDescription>
      </CardHeader>
    </Card>
  );
}

function SkillGaps({ skills }: { skills: Insights["skills"] }) {
  if (skills.resumeName === null) {
    return (
      <MessageCard title="Skill gaps">
        <Link className="underline underline-offset-4" to="/resumes">
          Save a resume
        </Link>{" "}
        to see which skills your matched postings ask for that it does not mention.
      </MessageCard>
    );
  }
  const rows = [
    ...skills.missing.map((entry) => ({ ...entry, onResume: "No" })),
    ...skills.covered.map((entry) => ({ ...entry, onResume: "Yes" })),
  ];
  if (rows.length === 0) {
    return (
      <MessageCard title="Skill gaps">
        None of the skills we look for are named in your matched postings yet.
      </MessageCard>
    );
  }
  return (
    <ChartCard
      title="Skill gaps"
      description={`Skills your matched postings name that “${skills.resumeName}” does not. Based on ${formatCount(skills.postingsAnalyzed, "recent posting")}, matched by keyword.`}
      columns={["Skill", "Postings", "On your resume"]}
      rows={rows.map((entry) => [entry.skill, entry.postings, entry.onResume])}
    >
      {skills.missing.length > 0 ? (
        <RankedBars
          unit="Postings"
          rows={skills.missing.map((entry) => ({ label: entry.skill, value: entry.postings }))}
        />
      ) : (
        <p className="text-sm">Your resume mentions every skill we found.</p>
      )}
    </ChartCard>
  );
}

function InsightsContent({ data }: { data: Insights }) {
  const countOf = (status: MatchStatus) => data.statuses.find((entry) => entry.status === status)?.count ?? 0;
  return (
    <>
      <dl className="grid gap-4 sm:grid-cols-3">
        <Stat label="Postings matched" value={data.totalMatches.toLocaleString()} note="Since you started watching" />
        <Stat
          label="Applications"
          value={data.applications.toLocaleString()}
          note={`${countOf("interviewing")} interviewing now`}
        />
        <Stat
          label="Median days to applied"
          value={data.medianDaysToApplied === null ? "–" : data.medianDaysToApplied.toLocaleString()}
          note={data.medianDaysToApplied === null ? "Mark a posting as applied to see this" : "From match to applied"}
        />
      </dl>

      <div className="grid gap-4 lg:grid-cols-2">
        <ChartCard
          title="Matches per week"
          description="New matches in the last 12 weeks, by the Monday each week starts (UTC)."
          columns={["Week of", "Matches"]}
          rows={data.weekly.map((week) => [weekLabel(week.weekStart), week.matches])}
        >
          <ColumnChart
            unit="Matches"
            rows={data.weekly.map((week) => ({ label: weekLabel(week.weekStart), value: week.matches }))}
          />
        </ChartCard>
        <ChartCard
          title="How far applications got"
          description="Postings that reached each stage or went further."
          columns={["Status", "Reached", "There now"]}
          rows={[
            ...data.funnel.map((entry) => [stageLabel(entry.status), entry.count, countOf(entry.status)]),
            [STATUS_LABELS.rejected, "–", countOf("rejected")],
            [STATUS_LABELS.dismissed, "–", countOf("dismissed")],
          ]}
        >
          <RankedBars
            unit="Reached"
            rows={data.funnel.map((entry) => ({ label: stageLabel(entry.status), value: entry.count }))}
          />
        </ChartCard>
        <ChartCard
          title="Companies"
          description="The companies with the most matched postings."
          columns={["Company", "Matches", "Applied"]}
          rows={data.companies.map((entry) => [entry.company, entry.matches, entry.applied])}
        >
          <RankedBars
            unit="Matches"
            rows={data.companies.map((entry) => ({ label: entry.company, value: entry.matches }))}
          />
        </ChartCard>
        <SkillGaps skills={data.skills} />
      </div>
    </>
  );
}

export default function InsightsPage() {
  const insights = useInsights();
  return (
    <div className="space-y-6">
      <header className="space-y-2">
        <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Insights</h1>
        <p className="text-pretty text-muted-foreground">
          What your watchlist is turning up, and how your applications are going.
        </p>
      </header>

      {insights.isPending ? (
        <div className="space-y-4" role="status" aria-label="Loading insights">
          <Skeleton className="h-28 w-full" />
          <Skeleton className="h-72 w-full" />
        </div>
      ) : insights.isError ? (
        <Alert
          variant="error"
          title="Your insights could not be loaded"
          action={
            <Button size="sm" variant="outline" onClick={() => void insights.refetch()}>
              Try again
            </Button>
          }
        >
          {errorMessage(insights.error)}
        </Alert>
      ) : insights.data.totalMatches === 0 ? (
        <EmptyState
          icon={<ChartNoAxesColumn aria-hidden="true" />}
          title="Nothing to show yet"
          action={
            <Button asChild>
              <Link to="/watchlist">Go to your watchlist</Link>
            </Button>
          }
        >
          Insights appear once a company you watch has a posting that matches your criteria.
        </EmptyState>
      ) : (
        <InsightsContent data={insights.data} />
      )}
    </div>
  );
}
