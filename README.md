# CopyTrader

Local-first copy-trading app for Polymarket prediction markets.

## Quick Start

### 1. Start Postgres

```bash
docker compose up -d
```

Verify it's running:

```bash
docker compose ps
```

### 2. Install Backend Dependencies

```bash
pip install -r backend/requirements.txt
```

### 3. Run Migrations

```bash
cd backend
python -m alembic upgrade head
cd ..
```

### 4. Start Backend (in Terminal 1)

```bash
cd backend
./start.sh
```

Backend runs on http://localhost:8000. Open http://localhost:8000/docs for API docs.

### 5. Start Worker (in Terminal 2)

```bash
cd worker
./start.sh
```

Worker will log heartbeats every 5 seconds. This is the monitoring process that watches for new trades.

### 6. Start Frontend (in Terminal 3)

```bash
cd frontend
npm install
npm run dev
```

Frontend runs on http://localhost:3000. Navigate to [Account](/account), [Settings](/settings), or [Latency Lab](/latency).

---

## Architecture

- **Frontend**: Next.js (TypeScript, Tailwind) on :3000
- **Backend**: FastAPI (Python) on :8000
- **Worker**: Separate Python process (always running)
- **Database**: PostgreSQL (via Docker Compose)

All three can run in parallel from separate terminals.

---

## Current Status (Scaffold)

✅ Docker Compose + PostgreSQL  
✅ FastAPI + SQLAlchemy ORM  
✅ Alembic migrations  
✅ All database models created  
✅ Three-page Next.js dashboard  
✅ Worker entry point  

**Next phases:**
- Polymarket API feasibility research → `docs/API_FEASIBILITY.md`
- Real wallet monitoring and source trade detection
- Market matching (international → US)
- Paper trading simulation
- Risk engine and exposure controls
- Latency measurement framework

---

## Configuration

`.env` file controls:
- `DATABASE_URL` — Postgres connection
- `PAPER_MODE=true` — Always on for now
- `LIVE_TRADING=false` — Will be gated later
- Trading parameters (stake, exposure, price limits, signal age)

**Never commit `.env` with real credentials.**

---

## Mode & Safety

- **Paper Mode ON** (default) — All trades are simulated
- **Live Trading OFF** (gated) — Real money orders disabled until explicitly enabled
- **No credentials required** — Local development works without Polymarket API keys

---

## Troubleshooting

**"psql: command not found"**  
Install Postgres via `brew install postgresql@16`, or rely on Docker. No local Postgres needed.

**"connection refused" on :5432**  
Ensure Docker Desktop is running. Restart with:
```bash
docker compose down
docker compose up -d
```

**Backend won't start**  
Check `.env` and run migrations:
```bash
cd backend && python -m alembic upgrade head
```

**Worker logs nothing**  
Check it's running: `ps aux | grep "python.*worker/main.py"`

---

## See Also

- `CopyTrader.md` — Full spec and design doc
- `docs/API_FEASIBILITY.md` — (coming) Polymarket API capabilities & blockers
