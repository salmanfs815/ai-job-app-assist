"""Composition root: builds the object graph for one application instance."""

from dataclasses import dataclass

from app.auth.tokens import EntraTokenValidator, JwksCache, TokenValidator, http_jwks_fetcher
from app.core.settings import Settings
from app.domain.pricing import ModelPrice
from app.domain.rate_limit import TokenBucketLimiter
from app.integrations.boards import BoardResolver, stub_board_resolver
from app.integrations.llm import LLMClient
from app.repositories.base import (
    MatchRepository,
    PostingRepository,
    ProcessedEventRepository,
    ResultsRepository,
    ResumeRepository,
    RollupRepository,
    TargetRepository,
    UsageRepository,
    UserRepository,
    WatchlistRepository,
)
from app.repositories.memory import (
    InMemoryMatchRepository,
    InMemoryPostingRepository,
    InMemoryProcessedEventRepository,
    InMemoryResumeRepository,
    InMemoryRollupRepository,
    InMemoryTargetRepository,
    InMemoryUsageRepository,
    InMemoryUserRepository,
    InMemoryWatchlistRepository,
    NoopResultsRepository,
)
from app.services.admin import AdminService
from app.services.feed import FeedService
from app.services.ingestion import IngestionService
from app.services.insights import InsightsService
from app.services.resumes import ResumeService
from app.services.rollups import RollupRecorder
from app.services.usage import UsageService
from app.services.users import UserService
from app.services.watchlist import WatchlistService


@dataclass(slots=True)
class AppContainer:
    settings: Settings
    llm: LLMClient
    limiter: TokenBucketLimiter
    usage: UsageService
    results: ResultsRepository
    users: UserService
    resumes: ResumeService
    watchlist: WatchlistService
    feed: FeedService
    ingestion: IngestionService
    insights: InsightsService
    admin: AdminService
    board_resolver: BoardResolver
    matches: MatchRepository
    postings: PostingRepository
    accounts: UserRepository
    rollups: RollupRepository
    usage_records: UsageRepository
    # None when Entra is not configured: sign-in is unavailable, guests still work.
    token_validator: TokenValidator | None


def _price_override(settings: Settings) -> ModelPrice | None:
    if settings.llm_input_cost_per_1m_usd is None or settings.llm_output_cost_per_1m_usd is None:
        return None
    return ModelPrice(settings.llm_input_cost_per_1m_usd, settings.llm_output_cost_per_1m_usd)


def _token_validator(settings: Settings) -> TokenValidator | None:
    if settings.auth_mode != "entra" or not settings.entra_configured:
        return None
    return EntraTokenValidator(
        issuer=settings.resolved_entra_issuer,
        audiences=settings.resolved_entra_audiences,
        jwks=JwksCache(http_jwks_fetcher(settings.resolved_entra_jwks_uri)),
        required_scope=settings.entra_required_scope,
    )


def build_container(settings: Settings) -> AppContainer:
    usage_repository: UsageRepository
    results: ResultsRepository
    user_repository: UserRepository
    resume_repository: ResumeRepository
    watchlist_repository: WatchlistRepository
    target_repository: TargetRepository
    posting_repository: PostingRepository
    match_repository: MatchRepository
    processed_event_repository: ProcessedEventRepository
    rollup_repository: RollupRepository
    if settings.persistence_enabled:
        # Imported lazily so local/mock runs do not need the Cosmos SDK configured.
        from app.repositories.cosmos import CosmosContainers, CosmosResultsRepository, CosmosUsageRepository
        from app.repositories.cosmos_accounts import CosmosResumeRepository, CosmosUserRepository
        from app.repositories.cosmos_rollups import CosmosRollupRepository
        from app.repositories.cosmos_watchlist import (
            CosmosMatchRepository,
            CosmosPostingRepository,
            CosmosProcessedEventRepository,
            CosmosTargetRepository,
            CosmosWatchlistRepository,
        )
        from app.repositories.fallback import FallbackUsageRepository

        containers = CosmosContainers(
            endpoint=settings.cosmos_endpoint,
            key=settings.cosmos_key,
            database_name=settings.cosmos_database_name,
        )
        usage_repository = FallbackUsageRepository(
            CosmosUsageRepository(containers, settings.cosmos_usage_container_name),
            InMemoryUsageRepository(),
        )
        results = CosmosResultsRepository(containers, settings.cosmos_container_name)
        user_repository = CosmosUserRepository(containers, settings.cosmos_users_container_name)
        resume_repository = CosmosResumeRepository(containers, settings.cosmos_resumes_container_name)
        watchlist_repository = CosmosWatchlistRepository(containers, settings.cosmos_watchlists_container_name)
        target_repository = CosmosTargetRepository(containers, settings.cosmos_targets_container_name)
        posting_repository = CosmosPostingRepository(containers, settings.cosmos_postings_container_name)
        match_repository = CosmosMatchRepository(containers, settings.cosmos_matches_container_name)
        processed_event_repository = CosmosProcessedEventRepository(
            containers, settings.cosmos_processed_events_container_name
        )
        rollup_repository = CosmosRollupRepository(containers, settings.cosmos_usage_container_name)
    else:
        usage_repository = InMemoryUsageRepository()
        results = NoopResultsRepository()
        user_repository = InMemoryUserRepository()
        resume_repository = InMemoryResumeRepository()
        watchlist_repository = InMemoryWatchlistRepository()
        target_repository = InMemoryTargetRepository()
        posting_repository = InMemoryPostingRepository()
        match_repository = InMemoryMatchRepository()
        processed_event_repository = InMemoryProcessedEventRepository()
        rollup_repository = InMemoryRollupRepository()

    llm = LLMClient(
        api_key=settings.openai_api_key,
        model=settings.openai_model,
        max_output_tokens=settings.llm_max_output_tokens,
    )
    rollups = RollupRecorder(rollup_repository)
    usage = UsageService(
        usage_repository,
        user_daily_limit=settings.user_daily_generation_limit,
        guest_daily_limit=settings.guest_daily_generation_limit,
        daily_budget_usd=settings.global_daily_llm_budget_usd,
        price_override=_price_override(settings),
        rollups=rollups,
    )
    resumes = ResumeService(resume_repository, max_per_user=settings.max_resumes_per_user)

    return AppContainer(
        settings=settings,
        llm=llm,
        limiter=TokenBucketLimiter(
            capacity=settings.rate_limit_burst,
            refill_per_second=settings.rate_limit_refill_per_second,
        ),
        usage=usage,
        results=results,
        users=UserService(
            user_repository,
            resume_repository,
            usage_repository,
            results,
            watchlists=watchlist_repository,
            matches=match_repository,
            targets=target_repository,
            rollups=rollups,
        ),
        watchlist=WatchlistService(watchlist_repository, target_repository, posting_repository, match_repository),
        feed=FeedService(
            matches=match_repository,
            postings=posting_repository,
            users=user_repository,
            resumes=resumes,
            usage=usage,
            llm=llm,
        ),
        ingestion=IngestionService(
            postings=posting_repository,
            matches=match_repository,
            targets=target_repository,
            watchlists=watchlist_repository,
            processed_events=processed_event_repository,
            rollups=rollups,
        ),
        insights=InsightsService(matches=match_repository, postings=posting_repository, resumes=resumes),
        admin=AdminService(
            rollups=rollup_repository,
            usage_records=usage_repository,
            usage=usage,
            users=user_repository,
            targets=target_repository,
        ),
        board_resolver=stub_board_resolver() if settings.board_resolver == "stub" else BoardResolver(),
        matches=match_repository,
        postings=posting_repository,
        accounts=user_repository,
        rollups=rollup_repository,
        usage_records=usage_repository,
        resumes=resumes,
        token_validator=_token_validator(settings),
    )
