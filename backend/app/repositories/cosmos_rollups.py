"""Daily rollups in the existing ``usage`` container, partition ``rollup``, id = UTC date (ADR 0015)."""

from collections.abc import Mapping
from datetime import date
from typing import Any

from azure.cosmos import ContainerProxy
from azure.cosmos.exceptions import CosmosResourceExistsError, CosmosResourceNotFoundError

from app.domain.rollups import ROLLUP_OWNER_ID, DailyRollup, Metric
from app.domain.usage import GLOBAL_USAGE_TTL_SECONDS
from app.repositories.base import RepositoryUnavailableError
from app.repositories.cosmos import CosmosContainers, is_missing_container, query_days, run_blocking


class CosmosRollupRepository:
    def __init__(self, containers: CosmosContainers, container_name: str) -> None:
        self._containers = containers
        self._name = container_name

    @property
    def _container(self) -> ContainerProxy:
        return self._containers.container(self._name)

    async def increment(self, day: date, counts: Mapping[Metric, int]) -> None:
        def _patch() -> None:
            # "incr" is applied by the server, so concurrent requests cannot lose counts.
            self._container.patch_item(
                item=day.isoformat(),
                partition_key=ROLLUP_OWNER_ID,
                patch_operations=[
                    {"op": "incr", "path": f"/{metric.value}", "value": count} for metric, count in counts.items()
                ],
            )

        def _increment() -> None:
            try:
                _patch()
            except CosmosResourceNotFoundError as exc:
                if is_missing_container(exc):
                    raise
                document: dict[str, Any] = {
                    "id": day.isoformat(),
                    "userId": ROLLUP_OWNER_ID,
                    "kind": "rollup",
                    "ttl": GLOBAL_USAGE_TTL_SECONDS,
                    **{metric.value: counts.get(metric, 0) for metric in Metric},
                }
                try:
                    self._container.create_item(body=document)
                except CosmosResourceExistsError:
                    _patch()  # another request created today's document first

        try:
            await run_blocking(_increment)
        except CosmosResourceNotFoundError as exc:
            raise RepositoryUnavailableError(f"Cosmos container '{self._name}' does not exist") from exc

    async def list_days(self, first: date, last: date) -> list[DailyRollup]:
        documents = await query_days(self._container, self._name, ROLLUP_OWNER_ID, first, last)
        return [
            DailyRollup(
                day=date.fromisoformat(document["id"]),
                counts={metric: int(document.get(metric.value, 0)) for metric in Metric},
            )
            for document in documents
        ]
