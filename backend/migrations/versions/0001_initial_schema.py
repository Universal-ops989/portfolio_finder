"""initial schema

Revision ID: 0001
Revises: 
Create Date: 2026-12-03 16:30:04.374442
"""
from alembic import op
import sqlalchemy as sa


revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('search_jobs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('provider', sa.String(length=40), nullable=True),
    sa.Column('criteria', sa.JSON(), nullable=False),
    sa.Column('queries', sa.JSON(), nullable=False),
    sa.Column('query_index', sa.Integer(), nullable=False),
    sa.Column('query_page', sa.Integer(), nullable=False),
    sa.Column('discovery_done', sa.Boolean(), nullable=False),
    sa.Column('duplicates', sa.Integer(), nullable=False),
    sa.Column('filtered', sa.Integer(), nullable=False),
    sa.Column('elapsed_seconds', sa.Float(), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('search_jobs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_search_jobs_status'), ['status'], unique=False)

    op.create_table('settings',
    sa.Column('key', sa.String(length=100), nullable=False),
    sa.Column('value', sa.Text(), nullable=False),
    sa.Column('is_secret', sa.Boolean(), nullable=False),
    sa.PrimaryKeyConstraint('key')
    )
    op.create_table('job_logs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('ts', sa.DateTime(timezone=True), nullable=False),
    sa.Column('level', sa.String(length=10), nullable=False),
    sa.Column('message', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['search_jobs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('job_logs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_job_logs_job_id'), ['job_id'], unique=False)

    op.create_table('portfolios',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=True),
    sa.Column('site_key', sa.String(length=512), nullable=False),
    sa.Column('portfolio_url', sa.String(length=2048), nullable=False),
    sa.Column('full_name', sa.String(length=255), nullable=True),
    sa.Column('professional_title', sa.String(length=255), nullable=True),
    sa.Column('matched_role', sa.String(length=255), nullable=True),
    sa.Column('country', sa.String(length=120), nullable=True),
    sa.Column('location', sa.String(length=255), nullable=True),
    sa.Column('skills', sa.JSON(), nullable=False),
    sa.Column('skills_text', sa.Text(), nullable=False),
    sa.Column('experience', sa.Text(), nullable=True),
    sa.Column('years_experience', sa.Integer(), nullable=True),
    sa.Column('github', sa.String(length=512), nullable=True),
    sa.Column('linkedin', sa.String(length=512), nullable=True),
    sa.Column('contact_page', sa.String(length=2048), nullable=True),
    sa.Column('business_email', sa.String(length=320), nullable=True),
    sa.Column('resume_url', sa.String(length=2048), nullable=True),
    sa.Column('education', sa.JSON(), nullable=False),
    sa.Column('projects', sa.JSON(), nullable=False),
    sa.Column('website_status', sa.String(length=20), nullable=False),
    sa.Column('match_score', sa.Integer(), nullable=False),
    sa.Column('score_breakdown', sa.JSON(), nullable=False),
    sa.Column('is_portfolio', sa.Boolean(), nullable=False),
    sa.Column('source_url', sa.String(length=2048), nullable=True),
    sa.Column('sources', sa.JSON(), nullable=False),
    sa.Column('pages_scraped', sa.JSON(), nullable=False),
    sa.Column('rendered_with', sa.String(length=20), nullable=True),
    sa.Column('extraction_method', sa.String(length=20), nullable=False),
    sa.Column('favorite', sa.Boolean(), nullable=False),
    sa.Column('scraped_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['search_jobs.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('site_key')
    )
    with op.batch_alter_table('portfolios', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_portfolios_country'), ['country'], unique=False)
        batch_op.create_index(batch_op.f('ix_portfolios_favorite'), ['favorite'], unique=False)
        batch_op.create_index(batch_op.f('ix_portfolios_is_portfolio'), ['is_portfolio'], unique=False)
        batch_op.create_index(batch_op.f('ix_portfolios_job_id'), ['job_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_portfolios_match_score'), ['match_score'], unique=False)
        batch_op.create_index(batch_op.f('ix_portfolios_matched_role'), ['matched_role'], unique=False)

    op.create_table('sites',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('url', sa.String(length=2048), nullable=False),
    sa.Column('site_key', sa.String(length=512), nullable=False),
    sa.Column('title', sa.String(length=512), nullable=True),
    sa.Column('snippet', sa.Text(), nullable=True),
    sa.Column('query', sa.String(length=1024), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('http_status', sa.Integer(), nullable=True),
    sa.Column('portfolio_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['search_jobs.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['portfolio_id'], ['portfolios.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('job_id', 'site_key', name='uq_sites_job_site_key')
    )
    with op.batch_alter_table('sites', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_sites_job_id'), ['job_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_sites_site_key'), ['site_key'], unique=False)
        batch_op.create_index(batch_op.f('ix_sites_status'), ['status'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('sites', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_sites_status'))
        batch_op.drop_index(batch_op.f('ix_sites_site_key'))
        batch_op.drop_index(batch_op.f('ix_sites_job_id'))

    op.drop_table('sites')
    with op.batch_alter_table('portfolios', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_portfolios_matched_role'))
        batch_op.drop_index(batch_op.f('ix_portfolios_match_score'))
        batch_op.drop_index(batch_op.f('ix_portfolios_job_id'))
        batch_op.drop_index(batch_op.f('ix_portfolios_is_portfolio'))
        batch_op.drop_index(batch_op.f('ix_portfolios_favorite'))
        batch_op.drop_index(batch_op.f('ix_portfolios_country'))

    op.drop_table('portfolios')
    with op.batch_alter_table('job_logs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_job_logs_job_id'))

    op.drop_table('job_logs')
    op.drop_table('settings')
    with op.batch_alter_table('search_jobs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_search_jobs_status'))

    op.drop_table('search_jobs')
