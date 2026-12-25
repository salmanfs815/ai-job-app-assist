/* eslint-disable react-refresh/only-export-components -- route table, not a component module */
import { lazy, Suspense, type ReactNode } from "react";
import { Link, type RouteObject } from "react-router";

import { AppShell } from "@/app/layout/AppShell";
import { RequireAuth } from "@/app/layout/RequireAuth";
import { Button } from "@/components/ui/button";
import { EmptyState, Skeleton } from "@/components/ui/feedback";
import { LandingPage } from "@/features/landing/LandingPage";

// Route-level code splitting: each page is its own chunk.
const AdminPage = lazy(() => import("@/features/admin/AdminPage"));
const AnalyzePage = lazy(() => import("@/features/analyze/AnalyzePage"));
const ResumesPage = lazy(() => import("@/features/resumes/ResumesPage"));
const SettingsPage = lazy(() => import("@/features/settings/SettingsPage"));
const FeedPage = lazy(() => import("@/features/feed/FeedPage"));
const FeedDetailPage = lazy(() => import("@/features/feed/FeedDetailPage"));
const InsightsPage = lazy(() => import("@/features/insights/InsightsPage"));
const WatchlistPage = lazy(() => import("@/features/watchlist/WatchlistPage"));

function PageFallback() {
  return (
    <div className="space-y-4" role="status" aria-label="Loading page">
      <Skeleton className="h-9 w-64" />
      <Skeleton className="h-5 w-96 max-w-full" />
      <Skeleton className="h-64 w-full" />
    </div>
  );
}

function page(element: ReactNode): ReactNode {
  return <Suspense fallback={<PageFallback />}>{element}</Suspense>;
}

function NotFoundPage() {
  return (
    <EmptyState
      page
      title="Page not found"
      action={
        <Button asChild>
          <Link to="/">Back to the start</Link>
        </Button>
      }
    >
      That address does not match anything here.
    </EmptyState>
  );
}

export const routes: RouteObject[] = [
  {
    element: <AppShell />,
    children: [
      { index: true, element: <LandingPage /> },
      { path: "analyze", handle: { title: "Analyze a resume" }, element: page(<AnalyzePage />) },
      {
        path: "resumes",
        handle: { title: "Saved resumes" },
        element: <RequireAuth feature="saved resumes">{page(<ResumesPage />)}</RequireAuth>,
      },
      {
        path: "feed",
        handle: { title: "Your feed" },
        element: <RequireAuth feature="your job feed">{page(<FeedPage />)}</RequireAuth>,
      },
      {
        path: "feed/:matchId",
        handle: { title: "Posting" },
        element: <RequireAuth feature="your job feed">{page(<FeedDetailPage />)}</RequireAuth>,
      },
      {
        path: "watchlist",
        handle: { title: "Watchlist" },
        element: <RequireAuth feature="your watchlist">{page(<WatchlistPage />)}</RequireAuth>,
      },
      {
        path: "insights",
        handle: { title: "Insights" },
        element: <RequireAuth feature="your insights">{page(<InsightsPage />)}</RequireAuth>,
      },
      {
        path: "admin",
        handle: { title: "Admin" },
        element: <RequireAuth feature="the admin page">{page(<AdminPage />)}</RequireAuth>,
      },
      {
        path: "settings",
        handle: { title: "Settings" },
        element: <RequireAuth feature="account settings">{page(<SettingsPage />)}</RequireAuth>,
      },
      { path: "*", handle: { title: "Page not found" }, element: <NotFoundPage /> },
    ],
  },
];
