"""FastAPI application setup."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routes import auth, watchlists, securities, chat, skills, files, memory, logs
from app.routes import settings as settings_routes
from app.routes import etf as etf_routes
from app.routes import portfolio as portfolio_routes
from app.routes import bindings as bindings_routes
from app.routes import calendar as calendar_routes
from app.routes import alerts as alert_routes
from app.routes import artifacts as artifact_routes
from app.routes import briefing as briefing_routes
from app.routes import radar as radar_routes
from app.routes import prediction_markets as prediction_market_routes
from app.routes import scheduler as scheduler_routes
from app.routes import diagnostics as diagnostics_routes

# Create FastAPI app
app = FastAPI(
    title="Financial Tracker API",
    description="Stock watchlist tracker with live market data",
    version="0.1.0",
    debug=settings.DEBUG,
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["*"],
    max_age=3600,
)

# Include routers
app.include_router(auth.router, prefix="/api/auth", tags=["Authentication"])
app.include_router(watchlists.router, prefix="/api/watchlists", tags=["Watchlists"])
app.include_router(securities.router, prefix="/api/securities", tags=["Securities"])
app.include_router(chat.router, prefix="/api/chat", tags=["Chat"])
app.include_router(skills.router, prefix="/api/skills", tags=["Skills"])
app.include_router(files.router, prefix="/api/files", tags=["Files"])
app.include_router(bindings_routes.router, prefix="/api/bindings", tags=["Bindings"])
app.include_router(memory.router, prefix="/api/memory", tags=["Memory"])
app.include_router(settings_routes.router, prefix="/api/settings", tags=["Settings"])
app.include_router(etf_routes.router, prefix="/api/etf", tags=["ETF"])
app.include_router(portfolio_routes.router, prefix="/api/portfolio", tags=["Portfolio"])
app.include_router(logs.router, prefix="/api/logs", tags=["Logs"])
app.include_router(calendar_routes.router, prefix="/api/calendar", tags=["Calendar"])
app.include_router(alert_routes.router, prefix="/api/alerts", tags=["Alerts"])
app.include_router(artifact_routes.router, prefix="/api/artifacts", tags=["Artifacts"])
app.include_router(briefing_routes.router, prefix="/api/briefing", tags=["Briefing"])
app.include_router(radar_routes.router, prefix="/api/radar", tags=["Radar"])
app.include_router(
    prediction_market_routes.router,
    prefix="/api/prediction-markets",
    tags=["Prediction Markets"],
)
app.include_router(scheduler_routes.router, prefix="/api/scheduler", tags=["Scheduler"])
app.include_router(
    diagnostics_routes.router, prefix="/api/diagnostics", tags=["Diagnostics"]
)


@app.on_event("startup")
async def init_database():
    """Auto-create tables in SQLite mode (replaces Alembic)."""
    if settings.SINGLE_USER_MODE or settings.is_sqlite:
        from app.database import init_db

        init_db()
        print(f"✓ Database initialized ({settings.DATABASE_URL})")


@app.on_event("startup")
async def report_resolved_dependency_versions():
    """Log resolved dependency versions against the reviewed pins (#238).

    Reports the resolved LiteLLM version so local, CI, Docker, and desktop
    builds are observable at startup. Reads installed-package metadata only —
    never ``config_manager`` / ``Settings`` / API keys — so no configuration
    secrets are exposed. A mismatch warns that the environment drifted from the
    pin in ``backend/requirements.txt``.
    """
    from app.lib.diagnostics import litellm_version_diagnostics

    diag = litellm_version_diagnostics()
    resolved, pinned, matches = diag["resolved"], diag["pinned"], diag["matches_pin"]
    if matches:
        print(f"✓ LiteLLM resolved: {resolved} (pin: {pinned})")
    else:
        print(
            f"⚠ LiteLLM version mismatch: resolved={resolved}, pin={pinned}"
            " — reinstall from backend/requirements.txt"
        )


@app.on_event("startup")
async def migrate_model_registry():
    """Rewrite legacy built-in model ids to their OpenRouter equivalents (#302)."""
    try:
        from app.lib.agent.models import rewrite_stored_registry

        if rewrite_stored_registry():
            print("[OK] Model registry migrated to OpenRouter ids")
    except Exception as e:
        print(f"[WARNING] Model registry migration failed: {e}")


@app.on_event("startup")
async def seed_file_config():
    """Copy starter agents/skills/instructions/mcp-servers if missing."""
    try:
        from app.lib.files.seed import seed_all

        summary = seed_all()
        total = sum(len(v) for v in summary.values())
        if total:
            print(
                f"✓ Seeded {total} starter file(s): "
                + ", ".join(f"{k}={len(v)}" for k, v in summary.items() if v)
            )
    except Exception as e:
        print(f"⚠ File seeder failed: {e}")


@app.on_event("startup")
async def migrate_legacy_skills():
    """Export DB skills → filesystem (one-shot, idempotent via config marker)."""
    try:
        from app.database import SessionLocal
        from app.lib.files.legacy_skills_migration import run as run_legacy_skills

        db = SessionLocal()
        try:
            result = run_legacy_skills(db)
            if result.get("exported"):
                print(
                    f"✓ Legacy skill migration: exported={result['exported']} "
                    f"skipped={result['skipped']} errors={result['errors']}"
                )
        finally:
            db.close()
    except Exception as e:
        print(f"⚠ Legacy skill migration failed: {e}")


@app.on_event("startup")
async def start_scheduler():
    """Start the background market-data refresh scheduler."""
    try:
        from app.lib.scheduler import (
            scheduler,
            schedule_briefing_catchup,
            sync_view_schedules,
        )

        scheduler.start()
        schedule_briefing_catchup()
        sync_view_schedules()  # register per-view recurring jobs post-seed (#176)
        print("✓ Background scheduler started")
    except Exception as e:
        print(f"⚠ Scheduler failed to start: {e}")


@app.on_event("shutdown")
async def stop_scheduler():
    """Shut down the background scheduler gracefully."""
    try:
        from app.lib.scheduler import scheduler

        if scheduler.running:
            scheduler.shutdown(wait=False)
            print("✓ Background scheduler stopped")
    except Exception:
        pass


@app.get("/")
async def root():
    """Root endpoint."""
    return {
        "message": "Financial Tracker API",
        "version": "0.1.0",
        "docs": "/docs",
    }


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy"}
