from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.domain.watchlist import CompanyBoard, MatchCriteria, Platform, Region, RemotePreference, Watchlist

PlatformName = Literal["greenhouse", "lever", "ashby"]
RegionName = Literal["global", "eu"]
RemotePreferenceName = Literal["any", "remote", "hybrid", "onsite"]


class CompanyBoardResponse(BaseModel):
    platform: PlatformName
    token: str
    region: RegionName
    companyName: str | None
    targetKey: str

    @classmethod
    def from_domain(cls, board: CompanyBoard) -> "CompanyBoardResponse":
        return cls(
            platform=board.platform.value,
            token=board.token,
            region=board.region.value,
            companyName=board.company_name,
            targetKey=board.target_key,
        )


class CriteriaModel(BaseModel):
    includeKeywords: list[str] = Field(default_factory=list, max_length=50)
    excludeKeywords: list[str] = Field(default_factory=list, max_length=50)
    titleOnly: bool = False
    locations: list[str] = Field(default_factory=list, max_length=50)
    remote: RemotePreferenceName = "any"

    @classmethod
    def from_domain(cls, criteria: MatchCriteria) -> "CriteriaModel":
        return cls(
            includeKeywords=list(criteria.include_keywords),
            excludeKeywords=list(criteria.exclude_keywords),
            titleOnly=criteria.title_only,
            locations=list(criteria.locations),
            remote=criteria.remote.value,
        )

    def to_domain(self) -> MatchCriteria:
        return MatchCriteria(
            include_keywords=tuple(self.includeKeywords),
            exclude_keywords=tuple(self.excludeKeywords),
            title_only=self.titleOnly,
            locations=tuple(self.locations),
            remote=RemotePreference(self.remote),
        )


class WatchlistResponse(BaseModel):
    companies: list[CompanyBoardResponse]
    criteria: CriteriaModel
    updatedAt: datetime | None

    @classmethod
    def from_domain(cls, watchlist: Watchlist) -> "WatchlistResponse":
        return cls(
            companies=[CompanyBoardResponse.from_domain(c) for c in watchlist.companies],
            criteria=CriteriaModel.from_domain(watchlist.criteria),
            updatedAt=watchlist.updated_at,
        )


class AddCompanyRequest(BaseModel):
    platform: PlatformName
    token: str = Field(min_length=1, max_length=120)
    region: RegionName = "global"
    companyName: str | None = Field(default=None, max_length=200)

    def to_domain(self) -> CompanyBoard:
        return CompanyBoard(
            platform=Platform(self.platform),
            token=self.token.strip(),
            region=Region(self.region),
            company_name=self.companyName,
        )


class ResolveCompanyRequest(BaseModel):
    """A careers URL (boards.greenhouse.io/acme, jobs.lever.co/acme, jobs.ashbyhq.com/acme)
    or a bare board token."""

    input: str = Field(min_length=1, max_length=500)


class ResolveCompanyResponse(BaseModel):
    platform: PlatformName
    token: str
    region: RegionName
    companyName: str | None
    openRoles: int
