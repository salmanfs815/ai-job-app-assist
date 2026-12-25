import { useEffect, useRef, type RefObject } from "react";
import { useLocation, useMatches } from "react-router";

export const APP_NAME = "Job Application Assistant";

/**
 * Does what a full page load would: names the page and moves focus to its content, so
 * keyboard and screen reader users are not left on the link they followed.
 */
export function usePageChange(main: RefObject<HTMLElement | null>): string {
  const { pathname } = useLocation();
  const title = useMatches().reduce(
    (found, match) => (match.handle as { title?: string } | undefined)?.title ?? found,
    "",
  );
  const previous = useRef(pathname);

  useEffect(() => {
    document.title = title ? `${title} · ${APP_NAME}` : APP_NAME;
  }, [pathname, title]);

  useEffect(() => {
    if (previous.current === pathname) return;
    previous.current = pathname;
    // Scrolling belongs to <ScrollRestoration>.
    main.current?.focus({ preventScroll: true });
  }, [pathname, main]);

  return title;
}
