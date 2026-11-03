# CopyTrader — Claude Code Master Build Specification

## Mission

Act as a senior full-stack engineer with expertise in Python, FastAPI, Next.js, PostgreSQL, event-driven monitoring, exchange APIs, and automated trading safeguards. Build **CopyTrader**, a local-first prediction-market copy-trading application.

The user discovers traders using tools such as VisibleTrader, supplies a public Polymarket wallet address or profile URL, and chooses which trader(s) to follow. CopyTrader detects their new trades and, where an **exact equivalent contract** is available on Polymarket US, seeks to copy the same outcome using a **fixed small dollar budget**, not the source trader's stake size. It must observe strict price, time, exposure, and account-access controls.

The highest-priority technical question is: **How quickly can we detect a source trader's trade and obtain a confirmed fill at an acceptable price?** Build observability that answers this without confusing simulation and real execution.

**Current development instructions (important):**
- **Build and run locally first.** Do not push to GitHub, create a repository remotely, deploy to Railway, or provision paid cloud infrastructure yet.
- **Do not require the user to create or connect a Polymarket account now.** Build the app, supported public-data monitoring, mock exchange adapter, and paper mode first. Provide a clear *Connect Polymarket US* flow for later, with credentials entered only into secure backend configuration when the user is ready.
- Do not place real-money orders, use live trading credentials, or switch live trading on without later explicit authorization. Live mode should default to disabled.
- Include GitHub and cloud deployment as **future steps**, with Docker and Railway-ready scaffolding if helpful, but no deployment action now.
- Do not fabricate integrations. Document any API/data limitations and make mock/paper operation work independently.

## 1. Product behavior

1. Find a trader outside the app (for example, VisibleTrader or Polymarket).
2. Paste their public Polymarket wallet address or profile URL into CopyTrader.
3. Validate and resolve the trader (where supported) and monitor **new** buy/sell activity, not historical purchases upon initial follow.
4. Match source contracts to **verified identical** Polymarket US contracts: same event, exact outcome, participants, event time and settlement rules.
5. Check the user's fixed stake, tolerance, max open exposure, source position state, order constraints and signal lifetime.
6. If eligible, in paper mode simulate the entry; once a separate future connection/authorization is completed, support US exchange order placement.
7. Expose all monitoring, positions, manual closing and performance diagnostics in the dashboard.

Example: source trader buys $50,000 Lakers YES at 40¢. Our default trade is **up to $3 of equivalent Lakers YES** if a Polymarket US match exists, the actual executable price is no higher than 42¢, the signal is still live and the global risk constraints permit it. Never scale the copied amount proportionally to the source stake.

### Platform separation

Polymarket International wallet activity is a **public signal source only**. The intended future execution venue is **Polymarket US**, if the user's eligible account, its API permissions and relevant orders are supported. Never execute on the international venue or work around geographic/access restrictions. The platforms have distinct market listings, order books and APIs. Dollar-denominated prices do not eliminate cross-exchange differences. **Do not assume all international trades are copyable.**

## 2. Feasibility gate — do this first

Inspect current *official* documentation and SDKs for:
- International Polymarket wallet-specific public trade/activity/position endpoints, event timestamps, data publication/ingestion delays, rate limits, and streaming availability.
- Polymarket US market metadata, market identity, book/quote feeds, matching/settlement rules, order preview/minimum size, fractional contract increments, fees, and market status.
- Polymarket US account authentication, credentials, account eligibility, API access, order placement/cancellation/status/fills, and SDK availability.

Write a short `docs/API_FEASIBILITY.md` listing supported paths, documented constraints, and blockers. If US access cannot be tested without an account, isolate the interface behind an adapter, provide an accurately labeled mock, and do **not** claim real order execution works. Make the rest of the system functional locally.

Candidate monitoring address for testing:
`0x3a8aa345d5db7ec5138298c8c4f4540259be7699`

Do not hardcode assumptions about the account identity or actual activity. Validate the API response.

## 3. Technology architecture

- **Frontend:** Next.js App Router, TypeScript, Tailwind CSS. Clean responsive dashboard.
- **Backend:** Python FastAPI; async HTTP client; Pydantic schema validation.
- **Persistent background monitoring:** separate always-running Python worker process. HTTP endpoints alone do not detect wallet activity; do not depend on request-scoped FastAPI `BackgroundTasks` for the monitoring loop.
- **Database:** local PostgreSQL, SQLAlchemy and Alembic migrations. Store durable trading events, settings, orders, fills, state transitions and configuration snapshots.
- **Local runtime:** Docker Compose for PostgreSQL and optional services; straightforward local launch scripts for frontend, API and worker. Document no-Docker path if reasonable.
- **Redis:** not needed for version 1; future upgrade for event queue, caching, coordination and retries. PostgreSQL can support a modest durable work queue with correct locking for the MVP.
- **Later deployment:** private GitHub repository, persistent cloud API + worker + PostgreSQL, e.g. Railway. Do not push or deploy now.

Worker and API should share PostgreSQL and persist settings; dashboard changes should apply without restarts. Handle unexpected shutdowns, reconnects, idempotency, retries and recovery. Avoid model/LLM inference on the critical execution path. Verify market mappings ahead of time.

## 4. One dashboard, exactly three primary pages

### Page A — Account

Show account connection status (initially *Not connected*), balance and available funds (mock if not connected, clearly labeled), total open exposure, exposure cap, number of active positions, pending orders, realized/unrealized P&L, trade history and trade status. Make mock/paper/live modes unmistakable.

For each position show market, outcome, source trader, entry/current prices, original cost, current value, P&L and status; offer **Close Trade**. Also offer a prominent confirmation-protected **Close All Trades** action.

- Close one position: submit a suitable exit, reconcile filled/partially filled/failed status. Manual exits should not be immediately reopened from the same source position.
- Close All: require explicit confirmation, pause new automatic entries, cancel outstanding entries, attempt exits for all positions, and report each outcome. Never claim all closed merely because requests were submitted. The exchange may not fill exits promptly or at favorable prices.
- Pause Automation: stop new entries without automatically exiting existing positions.
- Emergency Stop: stop new entries, cancel pending entry orders; make closing holdings a separately confirmed option.
- Manual close should remain available when automation is paused.

### Page B — Settings

All configurable without code edits; saved to PostgreSQL:

| Configuration | Starting default |
|---|---|
| Fixed maximum stake per copied trade | $3, adjustable (including $3–$5) |
| Global maximum committed open exposure | $15 |
| Maximum source-price difference / tolerance | 2¢ |
| Maximum elapsed time since original trade | 120 seconds; slider 15–600 seconds |
| Price recovery monitoring | On |
| Copy mode | Single trader |
| Copy source exits | On (only with reliable source activity) |
| Paper mode | On |
| Live execution | Off and unavailable until verified connection and authorization |
| Global automation | Paused by default |

**Trader list:** one simple paste field for public wallet/profile URL; validate and resolve if supported. Allow add, pause/resume, remove; removal does not automatically close open holdings. Optional nickname, visible platform/trackability and last-seen event time. Never ask for another trader's private key, password, or seed phrase.

**Single-Trader Mode:** allow only one chosen tracked trader to generate new entries while retaining saved traders; **Multiple-Trader Mode:** enabled traders may generate signals, sharing the global exposure cap. Existing copied positions remain subject to management when selection changes.

**Price recovery lifetime slider:** the **source trade's timestamp** defines the deadline, not our detection timestamp. For example, 120 seconds after the source buy; if detected at age 125 seconds, skip immediately. Allow in-game and pregame trades: no special game-start cutoff. Changes to limits should consistently apply to pending opportunities, with documented behavior; do not retroactively resize filled orders.

**Future Upgrades**: clearly visible collapsible roadmap, including:
- Redis in-memory event queuing, price cache, worker coordination, bounded retries, scaling throughput (note this won't speed up upstream publication of source trades).
- Faster supported streaming feeds.
- Per-trader performance analytics.
- Better verified international/US market mapping.
- Multiple execution workers, more markets/exchanges.
- Cloud deployment and GitHub (only after the first local working version).

**Connect Polymarket US — future onboarding flow:** show *Not connected* with setup instructions; support eventual backend-side credentials and permissions checks, secure secret storage, verification steps and explicit live-trading enablement. Do not demand credentials during local development or simulate a connected live account.

### Page C — Latency Lab

Purpose: real execution performance and reasons trades were missed. Distinguish *source publication latency* from *our processing/execution latency*.

**Primary latency starts when our worker first detects a new source trade, and ends at the exchange-confirmed fill time.** For full execution report detection-to-**complete fill**; separately report detection-to-**first fill**. Acknowledgment/order submission alone is not a fill. Only **confirmed live fills** belong in corresponding live latency aggregates. Never mix paper-trading timings into live fill latency.

Show:
- Median, mean (average), P95 of confirmed live execution latency; sample sizes and first-vs-full-fill distinctions.
- Copy success rate using clearly defined denominators, full vs partial outcomes.
- Missed/unsuccessful trades grouped by reason.
- Actual source-to-our-fill price difference; source price vs executable US quote.
- Filter by trader, market, date, status and configuration version.
- Source trade time, first detection time, match/decision time, order submitted/acknowledged time, first and final fill timestamps for diagnostic breakdowns.

**All detected signals must still be persisted even when skipped, canceled, expired, rejected, or never filled.** These do **not** enter successful fill latency statistics; they do enter diagnostics and miss/success-rate analysis. Example reason codes:
`PRICE_TIMEOUT`, `SOURCE_EXITED`, `EXPOSURE_LIMIT`, `NO_MARKET_MATCH`, `ORDER_MINIMUM_NOT_MET`, `INSUFFICIENT_LIQUIDITY`, `ORDER_REJECTED`, `DUPLICATE_SIGNAL`, `SIGNAL_EXPIRED`, `API_ERROR`, `MANUAL_PAUSE`.

Store per-signal source trade ID, price, side, market, time, detection timestamp, verified US match, actual current US quotes, best observed executable price, relevant account/exposure status, configuration snapshot, state history, and human-readable reason. Example: *Signal expired after 120 seconds; max allowed price 42¢, lowest observed executable US ask 44¢.* Logging must not claim observation of prices that were not actually sampled. An event never picked up by the source feed cannot be counted as a detected miss; separately measure monitoring gaps and data-source delays.

**Paper mode:** test strategy with real data (or mocks when feeds unavailable), estimate fills only, maintain separate simulated positions/P&L. **No paper-trade execution latency in the live Latency Lab.** Clearly indicate simulations are not evidence of actual exchange fill speed. Local development can display empty live metrics and populated demo/paper metrics as separate entities.

## 5. Trader event monitoring and lifecycle

Track public buys/sells with wallet, market/contract/outcome ID, action, quantity, price, source timestamp and durable unique trade ID. Respect API limits. Initial onboarding should establish a cursor and **not** retroactively copy old trades. Repeated polling must not resubmit duplicate fills. Persist source activity and maintain source position state to the extent supported.

Use a durable event lifecycle such as:
`DETECTED -> MATCHING -> ELIGIBILITY_CHECK -> WAITING_FOR_PRICE -> READY_TO_SUBMIT -> SUBMITTED -> ACKNOWLEDGED -> PARTIALLY_FILLED -> FILLED`, with alternative terminal `SKIPPED`, `CANCELED`, `EXPIRED`, `REJECTED`, `FAILED`. Log timestamps and transitions.

For repeated buys: **one active copied position per source trader, exact market and exact outcome.** Ignore source add-ons while that copied position is open. Permit another entry only for a genuinely new source position after a full exit and new entry. Multiple source-trader mappings into one US contract must not create unsafe over-exposure.

If source closes before our order fills, cancel waiting signal and any unfilled corresponding entry order if possible; reconcile race conditions and partial fills. If mirroring exits is on, close at most what we own, with sensible proportional handling for reliable partial exits. If manual close occurs, suppress reopening from the same unchanged source position.

## 6. Verified market matching

International signal and US execution are two distinct order books. **Only exact equivalent US contracts** may be copied. Check event identity, market type, participant(s), dates/time, outcomes and full resolution/settlement terms. A similar title is not enough.

Build a periodic catalog/sync and **precompute verified market-ID mappings** in PostgreSQL to make new-signal lookup fast. Cache only verified matches. On an unfamiliar/unverified event, skip and log `NO_MARKET_MATCH` rather than executing a guessed match or delaying the hot path indefinitely. Label the coverage and confidence in the dashboard. Exchange prices may differ naturally even without currency conversion.

## 7. Trading and risk rules

- Default fixed maximum wager **$3** per entry, adjustable (not copied proportionally from source). Use market-supported precision and count fees toward budget as appropriate. If quantity increments, minimums, price or liquidity don't permit a valid order **at or below budget**, skip; do not round up above budget.
- Default global **$15** maximum open exposure, including original cost committed in filled positions plus reserved cost for outstanding entry orders. Treat exposure consistently, avoid double-counting fills/reservations and enforce atomic locks/transactions under concurrency. At $3 each, up to five full-size simultaneously committed bets; capacity opens when positions are closed/settled and outstanding reservations released.
- **Price tolerance default 2¢:** Bob buys YES at 40¢ → max our verified US executable limit 42¢. Do not compare only against last trade; use executable ask/order book depth and all-in cost constraints. Also retain optional configurable US-market movement guard (versus initial US quote at detection) if appropriate. Apply the same direction and exact outcome, never infer opposite sides.
- **Price recovery:** if too expensive but otherwise eligible, monitor until the configured deadline (default 120 seconds from original source timestamp); execute when it comes into range if the source still has that position, global exposure is available, venue is active and order-size rules permit. When expired, mark `PRICE_TIMEOUT` and stop. A pending signal is not an unlimited resting order; if using actual limit orders, set/cancel expiration and reconcile their exchange state.
- Allow trades mid-game, no kickoff/tipoff cutoff for MVP.
- Support manual exits, source exits, full and partial fills, canceled/rejected orders, and eventual settlement.
- All order submissions must be idempotent and reconciled before retries; uncertain API responses must not create duplicate monetary exposure.

## 8. Minimum trade sizes and order previews

Verify minimum quantities and increments using current official Polymarket US metadata/API or supported order-preview functionality. Do not assume a universal minimum in USD. Keep MVP focused on straightforward binary YES/NO markets that can accept a valid $3–$5 order; otherwise skip with a reason code. Order cost, fees, number of contracts and available market depth must be checked before submission.

## 9. API endpoints and schema

Create documented FastAPI endpoints and typed schemas for:
- Account state, balances, positions, fills, history, individual close, close-all.
- Global settings, pause/resume, paper/live selection (gated), emergency stop.
- Tracked trader add/validate/list/remove/pause/resume, single/multi selection.
- Latency Lab metrics, success/miss events, filters, detail/history.
- Monitoring/worker health, exchange connectivity, market mapping diagnostics.

Database models/migrations as needed for: account setup, tracked traders and cursors, strategy settings and versioned snapshots, market catalogs/mappings, source trade events, pending copy opportunities, order requests/acks/fills, exposures/reservations, positions, settlement and exit activity, event state transitions, reason codes, measured timings, API health diagnostics.

## 10. Security and operational safety

- Local development must work without exchange credentials. `.env.example` with placeholders; never commit secrets.
- Server-side secrets only; password protect the dashboard once a real account is connected; use secure session/authentication suitable for eventual remote access.
- Paper trading default; live trading disabled until independently verified permissions and explicit user activation, with confirm dialogs and visible mode labels.
- Strict per-order amount, combined exposure, quote/price collars, cancellation and emergency stop controls.
- Manual close buttons require confirmation. Display actual exchange status; exchange acknowledgment is not proof of a fill.
- No credential leakage in logs; prevent accidental live orders in tests or development.
- Health checks, reconnects, rate-limit backoff, timestamps in UTC, consistent units and clock sync; track upstream timestamp semantics/precision before interpreting feed lag.
- Risk disclaimer: copying publicly observable trades does not reproduce the original trader's returns, especially if the trader is a market maker or trades both sides.

## 11. Testing plan

Automated unit/integration tests with mocks for:
- Public wallet/profile validation and initial cursor behavior.
- Source buys/sells, repeated buys, deduplication and event ordering.
- Exact market matching and rejection of merely similar titles.
- Two-minute signal expiration from source timestamp, adjustable slider and late detection.
- Price tolerance and price recovery, loss of liquidity, event cancel on source exit.
- One source position per trader/market/outcome.
- Order minimum/precision, fee budget, insufficient depth.
- Atomic $15 exposure cap under concurrent events, correct reservations and release.
- Partial fills, cancellation race conditions, uncertain API responses and idempotent retries.
- Manual close, Close All, emergency pause, manual-exit suppression of reopening.
- Paper/live isolation; no test can submit real-money orders.
- Live latency stats count only confirmed fills; correct distinction between first and full fills; skipped signals logged with specific reasons and config snapshots.

Run tests, lint/type checks and local startup, and report any unresolved blockers honestly.

## 12. Implementation phases

1. **API feasibility research:** official documentation, SDK interfaces, permissions and signal timing availability; record exact findings. Do not require credentials.
2. **Local development setup:** Next.js, FastAPI, PostgreSQL, migrations, worker, Docker Compose, dev scripts, `.env.example`.
3. **Real public signal monitoring:** validated wallets, durable cursors, trade event deduplication, capture source timestamps and first detection times.
4. **Verified US market mapping & risk engine:** synchronize catalogs, precompute strict matches, quote/size checks, fixed stakes, exposure reservations, 120-second recovery lifecycle and exit rules.
5. **Paper trading:** self-contained simulation with real permitted data where available; no live orders and no live fill latency claims.
6. **Three-page dashboard:** Account, Settings (including Future Upgrades), Latency Lab. Fully wired to local backend and persistent configuration.
7. **US live execution adapter and account-connection design:** implement only what docs substantiate; safely stub unverified operations. Do not activate; user will register/connect Polymarket US **after the first working local version**.
8. **Local validation:** run app and tests; demonstrate tracked signals, skipped reasons, close controls in paper mode, and accurate empty/live-vs-paper latency states.
9. **Later, only with explicit instruction:** private GitHub push, Railway or other persistent hosting, actual Polymarket US account connection, credentials, limited authorized real-order calibration and live Latency Lab measurement.

## 13. Expected deliverables

- Working local Next.js frontend and FastAPI backend.
- Always-running locally launched Python monitoring worker.
- PostgreSQL persistence and migrations.
- Exchange data adapter(s), US market catalog/mapping adapter and mock US execution adapter.
- Paper trading and risk engine.
- Full three-page dashboard, with settings sliders and manual trade controls.
- Detailed failure/event log and Latency Lab framework (no fictional real fill metrics).
- Secure future US account-connect flow design, initially unconnected.
- Automated tests, Docker/local scripts, setup README, API feasibility report and architecture notes.
- A concise inventory of verified live API capabilities vs mocked/unavailable functions, and the exact next steps for the user to connect an account later.

## 14. Build priorities

1. Accurate source-trade detection and source-timestamp recording.
2. Strict verified market equivalence.
3. Deterministic low-latency evaluation without skipping risk safeguards.
4. Idempotent and reconciled execution path.
5. Transparent missed-trade diagnostics, configuration snapshots and per-stage timing.
6. Accurate confirmed-live-fill latency metrics **only once real trading is later enabled**.
7. Simple, clear UI and future extensibility.

**Do not stop at a plan. Inspect the repository and official APIs, implement the local working version, test it, and clearly flag any steps that require later account authorization. Do not push or deploy yet.**
