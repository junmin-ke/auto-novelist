import asyncio

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from app.migrations import run_migrations
from app.models.project import Chapter, OutlineNode, Project
from app.services.llm_client import parse_json_response


def test_parse_json_response_extracts_fenced_and_trailing_text():
    assert parse_json_response('```json\n{"titles": ["A"]}\n```\n说明') == {
        "titles": ["A"]
    }
    assert parse_json_response('前缀文字 [{"title": "A"}] 后缀文字') == [
        {"title": "A"}
    ]


def test_parse_json_response_rejects_non_json():
    with pytest.raises(ValueError):
        parse_json_response("没有 JSON")


def test_chapter_and_outline_unique_constraints(session_factory):
    async def scenario():
        async with session_factory() as db:
            project = Project(title="Unique", genre="test")
            db.add(project)
            await db.flush()
            db.add_all(
                [
                    Chapter(project_id=project.id, number=1, title="A"),
                    Chapter(project_id=project.id, number=1, title="B"),
                ]
            )
            with pytest.raises(IntegrityError):
                await db.commit()
            await db.rollback()

            db.add_all(
                [
                    OutlineNode(project_id=project.id, chapter_number=1, title="A"),
                    OutlineNode(project_id=project.id, chapter_number=1, title="B"),
                ]
            )
            with pytest.raises(IntegrityError):
                await db.commit()

    asyncio.run(scenario())


def test_migration_deduplicates_legacy_rows():
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite:///:memory:",
            poolclass=StaticPool,
        )
        try:
            async with engine.begin() as conn:
                await conn.execute(
                    text(
                        """
                        CREATE TABLE chapters (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            project_id INTEGER NOT NULL,
                            number INTEGER NOT NULL,
                            title VARCHAR(256) NOT NULL DEFAULT '',
                            status VARCHAR(32) DEFAULT 'pending',
                            word_count INTEGER DEFAULT 0,
                            retry_count INTEGER DEFAULT 0
                        )
                        """
                    )
                )
                await conn.execute(
                    text(
                        """
                        CREATE TABLE outline_nodes (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            project_id INTEGER NOT NULL,
                            chapter_number INTEGER NOT NULL,
                            sort_order INTEGER NOT NULL DEFAULT 0,
                            title VARCHAR(256) NOT NULL DEFAULT ''
                        )
                        """
                    )
                )
                await conn.execute(
                    text(
                        """
                        INSERT INTO chapters (project_id, number, title)
                        VALUES (1, 1, 'A'), (1, 1, 'B'), (1, 2, 'C')
                        """
                    )
                )
                await conn.execute(
                    text(
                        """
                        INSERT INTO outline_nodes (project_id, chapter_number, title)
                        VALUES (1, 1, 'A'), (1, 1, 'B'), (1, 2, 'C')
                        """
                    )
                )
                await run_migrations(conn)

                chapter_count = await conn.scalar(text("SELECT COUNT(*) FROM chapters"))
                outline_count = await conn.scalar(text("SELECT COUNT(*) FROM outline_nodes"))
                assert chapter_count == 2
                assert outline_count == 2
        finally:
            await engine.dispose()

    asyncio.run(scenario())
