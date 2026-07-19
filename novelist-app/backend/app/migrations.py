"""Small application-level schema migrations.

This keeps the local SQLite app upgradeable without requiring a separate
migration command during development. New deployments still use SQLAlchemy's
metadata creation first, then these idempotent migrations tighten constraints
and clean up legacy data.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

SCHEMA_VERSION = 1


async def run_migrations(conn: AsyncConnection) -> None:
    """Run all pending idempotent migrations."""
    await conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
    )

    current = await conn.scalar(text("SELECT COALESCE(MAX(version), 0) FROM schema_migrations"))
    if (current or 0) < 1:
        await _deduplicate_chapters(conn)
        await _deduplicate_outline_nodes(conn)
        await _create_unique_indexes(conn)
        await conn.execute(
            text("INSERT OR IGNORE INTO schema_migrations (version) VALUES (:version)"),
            {"version": SCHEMA_VERSION},
        )
    else:
        await _create_unique_indexes(conn)


async def _deduplicate_chapters(conn: AsyncConnection) -> None:
    await conn.execute(
        text(
            """
            DELETE FROM chapters
            WHERE id NOT IN (
                SELECT MIN(id)
                FROM chapters
                GROUP BY project_id, number
            )
            """
        )
    )


async def _deduplicate_outline_nodes(conn: AsyncConnection) -> None:
    await conn.execute(
        text(
            """
            DELETE FROM outline_nodes
            WHERE id NOT IN (
                SELECT MIN(id)
                FROM outline_nodes
                GROUP BY project_id, chapter_number
            )
            """
        )
    )


async def _create_unique_indexes(conn: AsyncConnection) -> None:
    await conn.execute(
        text(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS ux_chapters_project_number
            ON chapters (project_id, number)
            """
        )
    )
    await conn.execute(
        text(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS ux_outline_nodes_project_chapter_number
            ON outline_nodes (project_id, chapter_number)
            """
        )
    )
