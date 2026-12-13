"""Search criteria submitted from the search form."""
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

PortfolioType = Literal["personal", "github_pages", "vercel", "netlify", "other_hosts"]

REQUIRABLE_FIELDS = (
    "full_name",
    "professional_title",
    "location",
    "skills",
    "projects",
    "github",
    "linkedin",
    "business_email",
    "business_phone",
    "resume_url",
)
RequiredField = Literal[
    "full_name",
    "professional_title",
    "location",
    "skills",
    "projects",
    "github",
    "linkedin",
    "business_email",
    "business_phone",
    "resume_url",
]


def _clean_list(values: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for value in values or []:
        value = " ".join(str(value).split())
        if value and value.lower() not in seen:
            seen.add(value.lower())
            out.append(value)
    return out


class SearchCriteria(BaseModel):
    titles: list[str] = Field(default_factory=list, max_length=20)
    keywords: list[str] = Field(default_factory=list, max_length=20)
    skills: list[str] = Field(default_factory=list, max_length=40)
    countries: list[str] = Field(default_factory=list, max_length=30)
    state: str | None = Field(default=None, max_length=100)
    city: str | None = Field(default=None, max_length=100)
    min_years_experience: int | None = Field(default=None, ge=0, le=60)
    portfolio_types: list[PortfolioType] = Field(default_factory=lambda: ["personal"])
    website_domain: str | None = Field(default=None, max_length=255)
    max_results: int = Field(default=100, ge=1, le=5000)
    # When every query has been read before max_results is reached, keep going with
    # new variations of the same criteria (see query_builder.more_queries).
    auto_continue: bool = False
    required_fields: list[RequiredField] = Field(default_factory=list)
    excluded_keywords: list[str] = Field(default_factory=list, max_length=30)
    excluded_domains: list[str] = Field(default_factory=list, max_length=200)
    min_score: int | None = Field(default=None, ge=0, le=100)
    provider: Literal["brave", "serper", "github"] | None = None

    @field_validator("titles", "keywords", "skills", "countries", "excluded_keywords", mode="before")
    @classmethod
    def _dedupe(cls, value):
        return _clean_list(value or [])

    @field_validator("state", "city", mode="before")
    @classmethod
    def _blank_to_none(cls, value):
        value = " ".join(str(value).split()) if value else ""
        return value or None

    @field_validator("website_domain", mode="before")
    @classmethod
    def _clean_domain(cls, value):
        if not value:
            return None
        value = str(value).strip().lower().removeprefix("https://").removeprefix("http://")
        return value.removeprefix("www.").split("/")[0] or None

    @field_validator("excluded_domains", mode="before")
    @classmethod
    def _clean_domains(cls, value):
        cleaned = []
        for item in _clean_list(value or []):
            domain = item.lower().removeprefix("https://").removeprefix("http://").removeprefix("www.")
            domain = domain.split("/")[0]
            if domain and domain not in cleaned:
                cleaned.append(domain)
        return cleaned

    @model_validator(mode="after")
    def _defaults(self):
        if not self.portfolio_types:
            self.portfolio_types = ["personal"]
        return self

    @property
    def role_terms(self) -> list[str]:
        """Phrases that describe who we are looking for."""
        return self.titles or self.keywords

    def summary(self) -> str:
        who = ", ".join(self.role_terms[:3] or self.skills[:3]) or "Portfolios"
        where = ", ".join([p for p in (self.city, self.state) if p] + self.countries[:2])
        return f"{who} in {where}" if where else who
