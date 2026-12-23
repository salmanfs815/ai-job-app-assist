"""Watchlist use cases, including keeping the ``targets`` index in sync.

Every watchlist change rewrites the affected target documents so
``GET /internal/watch-targets`` always reads the current union of boards and
ingestion knows which users subscribe to a board.

Adding a company or saving criteria also re-matches the postings already
stored for the affected boards against the user's current criteria (ADR
0011), so loosening criteria — or joining a board another user already
watches — surfaces existing postings immediately instead of waiting for the
watcher to re-send them (it never does: unchanged postings produce no event).
"""

import logging

from app.core.clock import Clock, utc_now
from app.domain.postings import Match
from app.domain.watchlist import CompanyBoard, MatchCriteria, Watchlist, WatchTarget
from app.repositories.base import (
    MatchRepository,
    PostingRepository,
    TargetRepository,
    WatchlistRepository,
)

logger = logging.getLogger(__name__)


class WatchlistService:
    def __init__(
        self,
        watchlists: WatchlistRepository,
        targets: TargetRepository,
        postings: PostingRepository,
        matches: MatchRepository,
        clock: Clock = utc_now,
    ) -> None:
        self._watchlists = watchlists
        self._targets = targets
        self._postings = postings
        self._matches = matches
        self._clock = clock

    async def get(self, user_id: str) -> Watchlist:
        return await self._watchlists.get(user_id) or Watchlist(user_id=user_id)

    async def add_company(self, user_id: str, board: CompanyBoard) -> Watchlist:
        watchlist = (await self.get(user_id)).with_company(board, self._clock())
        await self._watchlists.upsert(watchlist)
        await self._subscribe(board, user_id)
        await self._rematch(watchlist, (board.target_key,))
        return watchlist

    async def remove_company(self, user_id: str, target_key: str) -> Watchlist:
        watchlist = (await self.get(user_id)).without_company(target_key, self._clock())
        await self._watchlists.upsert(watchlist)
        await self._unsubscribe(target_key, user_id)
        return watchlist

    async def set_criteria(self, user_id: str, criteria: MatchCriteria) -> Watchlist:
        watchlist = (await self.get(user_id)).with_criteria(criteria, self._clock())
        await self._watchlists.upsert(watchlist)
        await self._rematch(watchlist, tuple(board.target_key for board in watchlist.companies))
        return watchlist

    async def watch_targets(self) -> list[CompanyBoard]:
        """The de-duplicated union of boards any user watches, sorted for stability."""
        targets = await self._targets.list_all()
        boards = {target.target_key: target.board for target in targets if target.user_ids}
        return [boards[key] for key in sorted(boards)]

    async def _rematch(self, watchlist: Watchlist, target_keys: tuple[str, ...]) -> int:
        """Create matches for stored postings that now meet the user's criteria.

        Additions only, mirroring ingestion: an existing match in any status
        (dismissed included) is left untouched, tightening criteria never
        removes matches, and closed postings never create new matches. New
        matches are stamped now, so they arrive unread at the top of the feed.
        Idempotent — match ids are deterministic and existing matches are
        skipped — so re-saving the same criteria is a no-op and a failure
        part-way can be healed by saving again. Work is bounded by the
        50-company cap: one partition query per affected board, plus the
        user's existing matches loaded once.
        """
        if not target_keys:
            return 0
        now = self._clock()
        existing = {match.posting_key for match in await self._matches.list_for_user(watchlist.user_id)}
        created = 0
        for target_key in target_keys:
            for posting in await self._postings.list_for_target(target_key):
                if posting.closed or posting.key in existing:
                    continue
                if watchlist.criteria.matches(posting):
                    await self._matches.upsert(Match.from_posting(watchlist.user_id, posting, now))
                    existing.add(posting.key)
                    created += 1
        if created:
            logger.info("Re-match created %d match(es) for user %s", created, watchlist.user_id)
        return created

    async def _subscribe(self, board: CompanyBoard, user_id: str) -> None:
        target = await self._targets.get(board.target_key)
        user_ids = target.user_ids if target is not None else ()
        if user_id not in user_ids:
            user_ids = (*user_ids, user_id)
        await self._targets.upsert(WatchTarget(board=board, user_ids=user_ids))

    async def _unsubscribe(self, target_key: str, user_id: str) -> None:
        target = await self._targets.get(target_key)
        if target is None:
            return
        remaining = tuple(uid for uid in target.user_ids if uid != user_id)
        if remaining:
            await self._targets.upsert(WatchTarget(board=target.board, user_ids=remaining))
        else:
            await self._targets.delete(target_key)
