"""ORM models."""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, UTCDateTime, utcnow


class JobStatus:
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"
    COMPLETED = "completed"
    FAILED = "failed"

    ACTIVE = (PENDING, RUNNING)
    RESUMABLE = (PAUSED, STOPPED, FAILED)


class SiteStatus:
    QUEUED = "queued"
    PROCESSING = "processing"
    DONE = "done"
    FAILED = "failed"
    SKIPPED = "skipped"  # robots.txt or access restriction; never retried automatically


class SearchJob(Base):
    """A search (or URL import) run together with its resumable progress."""

    __tablename__ = "search_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    source: Mapped[str] = mapped_column(String(20), default="search")  # search | import
    status: Mapped[str] = mapped_column(String(20), default=JobStatus.PENDING, index=True)
    provider: Mapped[str | None] = mapped_column(String(40), nullable=True)
    criteria: Mapped[dict] = mapped_column(JSON, default=dict)
    queries: Mapped[list] = mapped_column(JSON, default=list)
    # Discovery checkpoint: next query and result page to request.
    query_index: Mapped[int] = mapped_column(Integer, default=0)
    query_page: Mapped[int] = mapped_column(Integer, default=0)
    discovery_done: Mapped[bool] = mapped_column(Boolean, default=False)
    duplicates: Mapped[int] = mapped_column(Integer, default=0)
    filtered: Mapped[int] = mapped_column(Integer, default=0)
    elapsed_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    sites: Mapped[list["Site"]] = relationship(
        back_populates="job", cascade="all, delete-orphan", passive_deletes=True
    )
    logs: Mapped[list["JobLog"]] = relationship(
        back_populates="job", cascade="all, delete-orphan", passive_deletes=True
    )


class Site(Base):
    """A discovered website queued for scraping within a job."""

    __tablename__ = "sites"
    __table_args__ = (UniqueConstraint("job_id", "site_key", name="uq_sites_job_site_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("search_jobs.id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(String(2048))
    site_key: Mapped[str] = mapped_column(String(512), index=True)
    title: Mapped[str | None] = mapped_column(String(512), nullable=True)
    snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    query: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default=SiteStatus.QUEUED, index=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    portfolio_id: Mapped[int | None] = mapped_column(
        ForeignKey("portfolios.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    job: Mapped[SearchJob] = relationship(back_populates="sites")


class Portfolio(Base):
    """Structured data extracted from one website. Unknown fields stay NULL."""

    __tablename__ = "portfolios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int | None] = mapped_column(
        ForeignKey("search_jobs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    site_key: Mapped[str] = mapped_column(String(512), unique=True)
    portfolio_url: Mapped[str] = mapped_column(String(2048))
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    professional_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    matched_role: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    country: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    skills: Mapped[list] = mapped_column(JSON, default=list)
    # Lower-cased ",skill,skill," copy of `skills` for portable LIKE filtering.
    skills_text: Mapped[str] = mapped_column(Text, default="")
    experience: Mapped[str | None] = mapped_column(Text, nullable=True)
    years_experience: Mapped[int | None] = mapped_column(Integer, nullable=True)
    github: Mapped[str | None] = mapped_column(String(512), nullable=True)
    linkedin: Mapped[str | None] = mapped_column(String(512), nullable=True)
    contact_page: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    business_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    # Only a number the owner published for contact (a tel: link or a labelled number).
    business_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    resume_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    education: Mapped[list] = mapped_column(JSON, default=list)
    projects: Mapped[list] = mapped_column(JSON, default=list)
    website_status: Mapped[str] = mapped_column(String(20), default="active")  # active | unavailable
    match_score: Mapped[int] = mapped_column(Integer, default=0, index=True)
    score_breakdown: Mapped[dict] = mapped_column(JSON, default=dict)
    is_portfolio: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    source_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    # field name -> URL of the page the value was read from
    sources: Mapped[dict] = mapped_column(JSON, default=dict)
    pages_scraped: Mapped[list] = mapped_column(JSON, default=list)
    rendered_with: Mapped[str | None] = mapped_column(String(20), nullable=True)  # static | browser
    extraction_method: Mapped[str] = mapped_column(String(20), default="rules")  # rules | rules+ai
    favorite: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    # Names of fields corrected by hand; a re-scrape leaves these alone.
    edited_fields: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    scraped_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class JobLog(Base):
    __tablename__ = "job_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("search_jobs.id", ondelete="CASCADE"), index=True)
    ts: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    level: Mapped[str] = mapped_column(String(10), default="info")
    message: Mapped[str] = mapped_column(Text)

    job: Mapped[SearchJob] = relationship(back_populates="logs")


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    is_secret: Mapped[bool] = mapped_column(Boolean, default=False)
