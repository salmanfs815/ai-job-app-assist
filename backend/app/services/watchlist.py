"""Watchlist use cases, including keeping the ``targets`` index in sync.

Every watchlist change rewrites the affected target documents so
``GET /internal/watch-targets`` always reads the current union of boards and
ingestion knows which users subscribe to a board.
"""

from app.core.clock import Clock, utc_now
from app.domain.watchlist import CompanyBoard, MatchCriteria, Watchlist, WatchTarget
from app.repositories.base import TargetRepository, WatchlistRepository


class WatchlistService:
    def __init__(
        self,
        watchlists: WatchlistRepository,
        targets: TargetRepository,
        clock: Clock = utc_now,
    ) -> None:
        self._watchlists = watchlists
        self._targets = targets
        self._clock = clock

    async def get(self, user_id: str) -> Watchlist:
        return await self._watchlists.get(user_id) or Watchlist(user_id=user_id)

    async def add_company(self, user_id: str, board: CompanyBoard) -> Watchlist:
        watchlist = (await self.get(user_id)).with_company(board, self._clock())
        await self._watchlists.upsert(watchlist)
        await self._subscribe(board, user_id)
        return watchlist

    async def remove_company(self, user_id: str, target_key: str) -> Watchlist:
        watchlist = (await self.get(user_id)).without_company(target_key, self._clock())
        await self._watchlists.upsert(watchlist)
        await self._unsubscribe(target_key, user_id)
        return watchlist

    async def set_criteria(self, user_id: str, criteria: MatchCriteria) -> Watchlist:
        watchlist = (await self.get(user_id)).with_criteria(criteria, self._clock())
        await self._watchlists.upsert(watchlist)
        return watchlist

    async def watch_targets(self) -> list[CompanyBoard]:
        """The de-duplicated union of boards any user watches, sorted for stability."""
        targets = await self._targets.list_all()
        boards = {target.target_key: target.board for target in targets if target.user_ids}
        return [boards[key] for key in sorted(boards)]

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
