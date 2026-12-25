import { ArrowLeft, ExternalLink, FileText, Gauge, Mail, X } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { toast } from "sonner";

import { APP_NAME } from "@/app/layout/usePageChange";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Badge, EmptyState, Skeleton, Spinner } from "@/components/ui/feedback";
import { Label, NativeSelect } from "@/components/ui/form";
import type { AnalyzePrefill } from "@/features/analyze/prefill";
import { StatusMenu } from "@/features/feed/StatusMenu";
import { STATUS_LABELS } from "@/features/feed/status";
import type { ScoreResult } from "@/lib/api";
import { ApiError, errorMessage } from "@/lib/errors";
import { formatDate } from "@/lib/format";
import { useDismissFeedItem, useFeedItem, useResumes, useScoreFeedItem } from "@/lib/queries";

function compensationText(pay: {
  min: number | null;
  max: number | null;
  currency: string | null;
  interval: string | null;
}): string | null {
  if (pay.min === null && pay.max === null) return null;
  const range = [pay.min, pay.max]
    .filter((value): value is number => value !== null)
    .map((value) => value.toLocaleString())
    .join("–");
  return `${pay.currency ?? ""} ${range}${pay.interval ? ` / ${pay.interval}` : ""}`.trim();
}

export default function FeedDetailPage() {
  const { matchId = "" } = useParams();
  const navigate = useNavigate();
  const detail = useFeedItem(matchId);
  const resumes = useResumes();
  const score = useScoreFeedItem();
  const dismiss = useDismissFeedItem();
  const resumeSelectId = useId();

  const savedResumes = resumes.data?.items ?? [];
  const [chosenResumeId, setChosenResumeId] = useState("");
  const [result, setResult] = useState<ScoreResult | null>(null);

  // The default resume is preselected until the user picks another.
  const defaultResumeId = savedResumes.find((resume) => resume.isDefault)?.id ?? savedResumes[0]?.id ?? "";
  const resumeId = chosenResumeId || defaultResumeId;

  const postingTitle = detail.data?.title;
  useEffect(() => {
    if (postingTitle) document.title = `${postingTitle} · ${APP_NAME}`;
  }, [postingTitle]);

  if (detail.isPending) {
    return (
      <div className="space-y-4" role="status" aria-label="Loading posting">
        <Skeleton className="h-9 w-80 max-w-full" />
        <Skeleton className="h-5 w-64 max-w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  if (detail.isError) {
    const notFound = detail.error instanceof ApiError && detail.error.status === 404;
    return (
      <EmptyState
        page
        title={notFound ? "That posting is not in your feed" : "This posting could not be loaded"}
        action={
          <Button asChild variant="outline">
            <Link to="/feed">Back to your feed</Link>
          </Button>
        }
      >
        {notFound
          ? "It may have been dismissed from another session, or the link is wrong."
          : errorMessage(detail.error)}
      </EmptyState>
    );
  }

  const item = detail.data;
  const title = item.title ?? "Untitled posting";
  const description = item.descriptionText?.trim() ?? "";
  const pay = item.compensation ? compensationText(item.compensation) : null;
  const cachedForResume = item.scores.find((entry) => entry.resumeId === resumeId);
  const shown = result && result.resumeId === resumeId ? result : null;

  function openAnalyze(action: AnalyzePrefill["action"]) {
    const prefill: AnalyzePrefill = {
      jobDescriptionText: description,
      companyName: item.company ?? undefined,
      roleTitle: item.title ?? undefined,
      resumeId: resumeId || undefined,
      action,
    };
    void navigate("/analyze", { state: { prefill } });
  }

  function runScore() {
    score.mutate(
      { id: item.id, resumeId: resumeId || undefined },
      {
        onSuccess: (scored) => {
          setResult(scored);
          toast.success(
            scored.cached
              ? `Cached score: ${scored.score}/100 (no generation charged).`
              : `Scored ${scored.score}/100 against "${scored.resumeName}".`,
          );
        },
      },
    );
  }

  return (
    <div className="space-y-6">
      <Button asChild variant="ghost" size="sm" className="-ml-2">
        <Link to="/feed">
          <ArrowLeft aria-hidden="true" /> Back to feed
        </Link>
      </Button>

      <header className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">{title}</h1>
          {item.unread ? <Badge>Unread</Badge> : null}
          {item.postingClosed ? <Badge variant="warning">No longer listed</Badge> : null}
        </div>
        <p className="text-pretty text-muted-foreground">
          {[
            item.company,
            item.locations.join(" · ") || null,
            item.remote && item.remote !== "unknown" ? item.remote : null,
            item.department,
            item.employmentType,
            pay,
          ]
            .filter(Boolean)
            .join(" — ")}
        </p>
        <p className="text-sm text-muted-foreground">
          Matched {formatDate(item.createdAt)}
          {item.publishedAt ? ` · posted ${formatDate(item.publishedAt)}` : ""}
        </p>
      </header>

      <Card>
        <CardHeader>
          <CardTitle>Application status</CardTitle>
          <CardDescription>
            Track this application. Its history stays even if the posting is taken down.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <StatusMenu item={item} />
          <ol aria-label="Status history" className="space-y-1 text-sm text-muted-foreground">
            {item.history.map((change, index) => (
              <li key={`${index}-${change.at}`}>
                {STATUS_LABELS[change.status]} · {formatDate(change.at)}
              </li>
            ))}
          </ol>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>What next?</CardTitle>
          <CardDescription>
            Score this posting against a saved resume, or open the existing tailoring flows with the job description
            already filled in.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {savedResumes.length > 0 ? (
            <div className="space-y-2">
              <Label htmlFor={resumeSelectId}>Score against my resume</Label>
              <NativeSelect
                id={resumeSelectId}
                value={resumeId}
                disabled={score.isPending}
                onChange={(event) => {
                  setChosenResumeId(event.target.value);
                  setResult(null);
                  score.reset();
                }}
              >
                {savedResumes.map((resume) => (
                  <option key={resume.id} value={resume.id}>
                    {resume.name}
                    {resume.isDefault ? " (default)" : ""}
                  </option>
                ))}
              </NativeSelect>
            </div>
          ) : (
            <Alert variant="info" title="No saved resume yet">
              <Link className="underline underline-offset-4" to="/resumes">
                Save a resume
              </Link>{" "}
              to score postings against it. Tailoring below still works with a pasted resume.
            </Alert>
          )}

          <div className="flex flex-wrap gap-2">
            <Button disabled={score.isPending || savedResumes.length === 0 || !description} onClick={runScore}>
              {score.isPending ? <Spinner /> : <Gauge aria-hidden="true" />}
              {score.isPending ? "Scoring…" : "Score against my resume"}
            </Button>
            <Button variant="secondary" disabled={!description} onClick={() => openAnalyze("resume")}>
              <FileText aria-hidden="true" /> Tailor my resume
            </Button>
            <Button variant="secondary" disabled={!description} onClick={() => openAnalyze("cover")}>
              <Mail aria-hidden="true" /> Write cover letter
            </Button>
            {item.applyUrl || item.url ? (
              <Button asChild variant="outline">
                <a href={item.applyUrl ?? item.url ?? undefined} target="_blank" rel="noreferrer">
                  <ExternalLink aria-hidden="true" /> Open posting
                </a>
              </Button>
            ) : null}
            {item.status !== "dismissed" ? (
              <Button
                variant="ghost"
                disabled={dismiss.isPending}
                onClick={() =>
                  dismiss.mutate(item.id, {
                    onSuccess: () => {
                      toast.success("Dismissed. Find it again with the Dismissed filter.");
                      void navigate("/feed");
                    },
                    onError: (cause) => toast.error(errorMessage(cause)),
                  })
                }
              >
                <X aria-hidden="true" /> Dismiss
              </Button>
            ) : null}
          </div>

          {!description ? (
            <p className="text-sm text-muted-foreground">
              This posting arrived without description text, so scoring and tailoring are unavailable. Open the posting
              to read it on the company board.
            </p>
          ) : null}

          {score.isError ? (
            <Alert variant="error" title="Scoring failed">
              {errorMessage(score.error)}
            </Alert>
          ) : null}

          {shown || cachedForResume ? (
            <section aria-label="Alignment score" className="space-y-3 rounded-lg border p-4">
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-lg font-semibold">Match score: {(shown ?? cachedForResume)?.score}/100</p>
                {(shown ?? cachedForResume)?.demo ? <Badge variant="warning">Demo score</Badge> : null}
                {shown?.cached || (!shown && cachedForResume) ? <Badge variant="outline">Cached</Badge> : null}
              </div>
              <p className="text-sm text-pretty">{(shown ?? cachedForResume)?.rationale}</p>
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <h2 className="text-sm font-semibold">Strengths</h2>
                  {(shown ?? cachedForResume)?.strengths.length ? (
                    <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">
                      {(shown ?? cachedForResume)?.strengths.map((point) => (
                        <li key={point}>{point}</li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-1 text-sm text-muted-foreground">None called out.</p>
                  )}
                </div>
                <div>
                  <h2 className="text-sm font-semibold">Gaps</h2>
                  {(shown ?? cachedForResume)?.gaps.length ? (
                    <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">
                      {(shown ?? cachedForResume)?.gaps.map((point) => (
                        <li key={point}>{point}</li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-1 text-sm text-muted-foreground">None called out.</p>
                  )}
                </div>
              </div>
              <p className="text-xs text-muted-foreground">
                An estimate of resume-to-job alignment, not a guarantee of ATS or hiring results. Repeat scores for the
                same posting and resume version are cached and do not use your daily allowance.
              </p>
            </section>
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Job description</CardTitle>
        </CardHeader>
        <CardContent>
          {description ? (
            <div className="text-sm leading-relaxed whitespace-pre-wrap">{description}</div>
          ) : (
            <p className="text-sm text-muted-foreground">No description text was supplied for this posting.</p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
