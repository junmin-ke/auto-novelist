"""Main FastAPI application."""

import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import DATA_DIR
from app.database import async_session, init_db
from app.routers import ai, chapters, orchestration, projects


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await init_db()
    from app.services.skill_executor import restore_orchestration_registry

    async with async_session() as db:
        await restore_orchestration_registry(db)
    yield


app = FastAPI(
    title="Auto Novelist API",
    description="AI 自动小说创作平台 - 后端 API",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS — allow frontend dev server
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:5173",
        "http://localhost:3001",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(projects.router)
app.include_router(chapters.router)
app.include_router(ai.router)
app.include_router(orchestration.router)


@app.get("/api/health")
async def health_check():
    return {"status": "ok", "service": "auto-novelist-api"}


# ── User Preferences ──

PREFERENCES_FILE = DATA_DIR / "user-preferences.json"
DEFAULT_PREFERENCES = {
    "favorite_genres": [],
    "preferred_protagonist": None,
    "preferred_perspective": None,
    "preferred_tone": None,
    "typical_chapter_count": 15,
    "style_references": [],
    "dislikes": [],
}


def _load_preferences() -> dict:
    if PREFERENCES_FILE.exists():
        try:
            return json.loads(PREFERENCES_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return DEFAULT_PREFERENCES.copy()


def _save_preferences(prefs: dict):
    PREFERENCES_FILE.parent.mkdir(parents=True, exist_ok=True)
    PREFERENCES_FILE.write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")


@app.get("/api/preferences")
async def get_preferences():
    return _load_preferences()


@app.put("/api/preferences")
async def update_preferences(data: dict):
    current = _load_preferences()
    current.update(data)
    _save_preferences(current)
    return current


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
