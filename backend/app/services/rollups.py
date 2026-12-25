"""Counts product events into one document per UTC day (ADR 0015)."""

import logging
from collections.abc import Mapping
from datetime import date

from app.core.clock import Clock, utc_now
from app.domain.rollups import Metric
from app.domain.usage import utc_day
from app.repositories.base import RollupRepository

logger = logging.getLogger(__name__)


class RollupRecorder:
    def __init__(self, repository: RollupRepository, *, clock: Clock = utc_now) -> None:
        self._repository = repository
        self._clock = clock

    async def add(self, counts: Mapping[Metric, int], *, day: date | None = None) -> None:
        """Best effort: statistics must never fail the request they describe."""
        changes = {metric: count for metric, count in counts.items() if count > 0}
        if not changes:
            return
        try:
            await self._repository.increment(day or utc_day(self._clock()), changes)
        except Exception:
            logger.warning("Could not record daily counts.", exc_info=True)
