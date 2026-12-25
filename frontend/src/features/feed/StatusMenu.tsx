import { ChevronDown, Undo2 } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { STATUS_LABELS } from "@/features/feed/status";
import type { FeedItem, MatchStatus } from "@/lib/api";
import { errorMessage } from "@/lib/errors";
import { useSetFeedItemStatus } from "@/lib/queries";

/**
 * Moves a posting along the application pipeline. A menu rather than a select: arrowing
 * through a closed select commits every value on the way, which would fill the history.
 * Dismissing has its own button; a dismissed posting offers only the undo.
 */
export function StatusMenu({ item }: { item: FeedItem }) {
  const setStatus = useSetFeedItemStatus();
  const title = item.title ?? "Untitled posting";
  const allowed = item.allowedStatuses ?? [];

  function change(status: MatchStatus) {
    setStatus.mutate(
      { id: item.id, status },
      {
        onSuccess: () => toast.success(`${title}: ${STATUS_LABELS[status]}.`),
        onError: (cause) => toast.error(errorMessage(cause)),
      },
    );
  }

  if (item.status === "dismissed") {
    const previous = allowed[0];
    return previous ? (
      <Button
        variant="outline"
        size="sm"
        disabled={setStatus.isPending}
        aria-label={`Restore ${title}`}
        onClick={() => change(previous)}
      >
        <Undo2 aria-hidden="true" /> Restore
      </Button>
    ) : null;
  }

  return (
    // Non-modal: a modal menu puts aria-hidden on the page while its controls stay focusable.
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button
          variant="outline"
          size="sm"
          disabled={setStatus.isPending || allowed.length === 0}
          aria-label={`Status: ${STATUS_LABELS[item.status]}. Change status of ${title}`}
        >
          {STATUS_LABELS[item.status]} <ChevronDown aria-hidden="true" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {allowed
          .filter((status) => status !== "dismissed")
          .map((status) => (
            <DropdownMenuItem key={status} onSelect={() => change(status)}>
              {STATUS_LABELS[status]}
            </DropdownMenuItem>
          ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
