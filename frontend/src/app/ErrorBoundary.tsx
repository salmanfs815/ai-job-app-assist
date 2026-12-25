import { Component, type ErrorInfo, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/feedback";

interface ErrorBoundaryState {
  error: Error | null;
}

/**
 * Last-resort boundary so a render or lazy-chunk failure shows a recoverable
 * message instead of a blank page (observed 2026-12-22: Loading… then blank,
 * with no error shown to the user).
 */
export class ErrorBoundary extends Component<{ children: ReactNode }, ErrorBoundaryState> {
  override state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  override componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("Unhandled UI error:", error, info.componentStack);
  }

  override render(): ReactNode {
    if (!this.state.error) return this.props.children;
    return (
      <div className="mx-auto flex min-h-dvh w-full max-w-5xl items-center px-4 py-6">
        <EmptyState
          page
          title="Something went wrong loading the app"
          action={<Button onClick={() => window.location.reload()}>Reload the page</Button>}
        >
          Reloading usually fixes this. If it keeps happening, clear this site&apos;s data in your browser and try
          again.
        </EmptyState>
      </div>
    );
  }
}
