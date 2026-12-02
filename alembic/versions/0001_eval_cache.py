"""eval cache and budget tables

Revision ID: 0001_eval_cache
Revises:
Create Date: 2026-12-02
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_eval_cache"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "eval_run",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("org_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("site_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("suite_name", sa.String(200), nullable=False),
        sa.Column("mode", sa.String(20), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cache_hit_rate", sa.Float(), nullable=False, server_default="0"),
        sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("subject_calls", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("review_calls", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("subject_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("review_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("subject_duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("review_duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "eval_cache_entry",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("org_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("site_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("cache_kind", sa.String(16), nullable=False),
        sa.Column("cache_key", sa.String(128), nullable=False, unique=True),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("source_tool", sa.String(120), nullable=True),
        sa.Column("prompt_version", sa.String(120), nullable=True),
        sa.Column("model_profile", sa.String(120), nullable=True),
        sa.Column("hit_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "eval_run_case",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("org_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("site_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("run_id", sa.Uuid(), sa.ForeignKey("eval_run.id"), nullable=False, index=True),
        sa.Column("case_id", sa.String(200), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("subject_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("review_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("eval_run_case")
    op.drop_table("eval_cache_entry")
    op.drop_table("eval_run")
