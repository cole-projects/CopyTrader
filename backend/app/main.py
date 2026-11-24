from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routers import health, account, settings, latency, markets, diagnostics, positions, account_actions, paper_trading, source_monitoring, market_mappings, paper_executor, report, live_ops
from app.config import settings as app_settings

app = FastAPI(
    title="CopyTrader API",
    description="Local-first copy-trading for Polymarket",
    version="0.1.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(account.router)
app.include_router(account_actions.router)
app.include_router(settings.router)
app.include_router(latency.router)
app.include_router(markets.router)
app.include_router(diagnostics.router)
app.include_router(positions.router)
app.include_router(paper_trading.router)
app.include_router(source_monitoring.router)
app.include_router(market_mappings.router)
app.include_router(paper_executor.router)
app.include_router(report.router)
app.include_router(live_ops.router)


@app.on_event("startup")
def start_research_paper_book() -> None:
    """Paper-only forward test of other traders (separate tables, no order path)."""
    from app.database import SessionLocal
    from app.services import pnl_reconcile
    from app.services.research_book import start_background

    try:
        start_background(SessionLocal)
        pnl_reconcile.start_background(SessionLocal)
    except Exception:
        import logging

        logging.getLogger(__name__).warning("Research paper book did not start", exc_info=True)


@app.get("/")
async def root():
    return {
        "message": "CopyTrader API",
        "paper_mode": app_settings.paper_mode,
        "live_trading": app_settings.live_trading
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
