# CopyTrader live update: verification report (2026-11-24)

Status: **the fixed $3 stake is live** (a settings change, with no restart). **Every code change below is built and tested on branch `live-update-2026-11-24` and not yet deployed.** Pushing to main redeploys the API, web and worker, which restarts the live worker, so it waits for approval.

## 1. Fixed $3 stake: applied and verified

| Check | Result |
|---|---|
| Backup taken first | `backups/strategy_settings_before_fixed3_2026-11-24.json` (quarter-Kelly, $70 bankroll) |
| Change | `sizing_mode` kelly → fixed, `fixed_stake_usd` 3.00. Nothing else changed. |
| Shared, persistent setting | Lives in the `strategy_settings` DB row. The worker re-reads it on every evaluation and again at order time, and the dashboard reads and writes the same row. It survives restarts and redeploys. |
| Kelly no longer used | `copy_stake()` returns the fixed stake when mode ≠ kelly, and the same-game Kelly rule turns off in fixed mode |
| Unchanged | Trader BreakTheBank · cap $70 · tolerance 2¢ · age 120 s · floor 30¢ · copy his sells on · price recovery on · not paused · live mode env unchanged |
| Tested without a real order | Dry run inside the worker. 62¢ and 35¢ were eligible at $3.00, 18¢ gave BELOW_MIN_PRICE, +3¢ gave PRICE_TOLERANCE, and 200 s gave SIGNAL_EXPIRED. |
| Re-read just now | Production: fixed / 3.0 / 70 / 2.0 / 120 / 30 / recovery on / not paused |
| Dashboard label | The Settings page already shows the $3 stake from the backend. The new Live page shows **"Fixed Stake — $3.00"**, derived from the same row (needs deploy). |

**Expected effect:** about 2.5–3× more copies. Kelly was the main filter (section 3). With $3 stakes the $70 cap fits about 22 open copies at once, and it will now bind more often.

## 2. P&L accounting

Polymarket's own records (our fills, commissions, settlements), checked on all 90 live markets since Nov 8:

| | Amount |
|---|---|
| Bot recorded | **−$117.46** |
| Polymarket (authoritative) | **−$132.64** (−32.3% on $410.15 staked) |
| Difference | −$15.18 |
| Fees inside that figure | $19.78 buy + $0.53 sell (the $2.16 Nov 23 taker rebate is account-level and not included) |

75 markets match and 15 are corrected:

| Bug | Markets | Effect | Root cause | Fixed in code |
|---|---|---|---|---|
| Zero-share lots | Giants pos-1.5, pos-2.5 | −$8.06 dropped | After a full sell, Polymarket's position read lagged, so the partial-sell branch scaled the lot to 0 shares / $0 and kept no result | A full sell is now a full close at the real fill price. Partial sells book the sold part's P&L (`realized_pnl_usd`). |
| Win recorded at entry | LAR −16.5 | +$4.26 missing | The settlement was older than the newest 50 account rows, so the lot was closed at its stale mark | Each affected market's own history is read. With no settlement or sale on record, the lot stays open instead of closing at a mark. |
| Losses above $0 | CIN −6.5, −8.5 (+ IND-HOU, PIT-CIN cents) | −$9.85 | Same as LAR | Same |
| Missing buy fee | 7 lots on Nov 22 | −$1.57 | Fee was added only when the dashboard later synced costs | Executor records Polymarket's commission at fill time (`entry_fee_usd`, included in cost) |

Safeguards around the historical correction:
- It writes only to `pnl_reconciliations`. Positions, fills and orders are never edited, so the wrong original numbers remain as evidence. A test asserts this.
- It cannot open, edit or close a live lot. It reruns hourly and on demand ("Check against Polymarket").
- Realized, unrealized, fees and paper figures are kept separate on the Performance page.

Regression tests: zero-share full sell, partial sell keeps its P&L, old settlement found per market (win), losing settlement books $0, no record leaves the lot open, fee captured at fill, duplicate execution counted once, and the reconciliation itself (5 cases).

## 3. The 165 BreakTheBank signals not copied (Nov 8–23)

Every one of his 255 first entries was checked: whether it was detected, whether the market exists on US, and which rule applied.

| Cause | Count |
|---|---|
| **Kelly "no edge"**: Kelly used a fixed win rate per sport (NBA 40.3%, NFL 63.6%), so any NBA bet priced ≥ ~40¢ or NFL ≥ ~64¢ got a $0 stake | **130** (124 NBA, 6 NFL) |
| Before live trading started (Nov 8 4:10 PM ET) | 21 |
| Exposure cap / other risk checks (consistent with the 12 cap blocks found earlier) | 13 |
| No identical line on Polymarket US | 1 |

Ruled out:
- **Detection.** The bot stored at least one buy in all 251 markets he traded. The first buy was missed in only 1.
- **US availability.** 164 of the 165 markets existed on US.
- **Mapping.** The bot's own matcher maps all 90 copied markets plus 164 of the missed ones.

Fixed $3 removes the Kelly filter. Earlier simulation of the missed set gave +8.3%. That is an estimate, not a promise.

Smaller monitor gaps were found and fixed (needs deploy):
- 97 of his 13,025 NBA/NFL fills were never stored, because a trade indexed a few seconds after a newer one fell behind the watermark. The monitor now re-reads a 120 s window and dedupes by id.
- The fixed 100-row poll is now 500 rows with paging.
- Events are processed oldest-first.

New: a `signal_decisions` row is written for every detected trade. It records:
- trader, transaction hash, market, game, NBA/NFL, moneyline or spread
- his price and time, detection time, the US quote, stake, and exposure at detection
- the decision (EXECUTED / SKIPPED / WAITING / EXPIRED / FAILED / SOURCE_EXIT) and the exact reason; executor failures carry their specific code
- submission, fill time and fill price

The log writes through its own DB session and swallows its own errors, so it cannot block or roll back an order. Never-detected trades are distinguished from rejected ones by comparing his activity against `source_trade_events`.

## 4. Latency: what ~400 ms and ~14 s measure

| Stage (90 live fills) | Median | p95 | p99 |
|---|---|---|---|
| His trade → we see it | 13.5 s | 20.6 s | 24.5 s |
| We see it → order sent | 0.24 s | 1.6 s | 110 s* |
| Order sent → filled | 0.17 s | 0.44 s | 0.98 s |
| **We see it → filled (the "~400 ms")** | 0.45 s | 2.0 s | 111 s* |
| **His trade → filled (the "~14 s")** | 14.0 s | 22.6 s | 119 s* |

\* Price-recovery waits, where the bot held the order until the US price came back within 2¢.

- About 95% of the delay is before we see his trade: Polymarket indexing plus the 7.9 s poll loop (measured median).
- Our price vs his: median 0¢, mean +0.27¢.
- Shortening the poll would save at most about 4 s on average. It is not changed, because reliability comes first.

## 5. Forward paper test (built; starts on deploy)

- **Traders:** BreakTheBank (benchmark), qinlaoban, tian888, Siddhartha1.
- **Runs in the API service.** It has separate tables, only public endpoints, and no order code; a test asserts it imports neither the executor nor the trading client. It can be turned off with `RESEARCH_PAPER_ENABLED=0`.
- **Rules:**
  - live floor, tolerance and age
  - first entry per market
  - $3 plus the US fee
  - its own $70 cap per trader
  - it waits for the price like live does
  - it exits on his sell at the US bid, otherwise at settlement
- **US availability verified:**

  | Trader | Markets on US |
  |---|---|
  | qinlaoban | 94/94 |
  | tian888 | 83/86 (3 lines not listed) |
  | Siddhartha1 | 222/223 |

- **Tested locally on Postgres with real data.** Ingest worked, and paper fills on tonight's NBA games got a US match, the live ask, No-side pricing and fees.
- **Labelled paper everywhere.** It never switches the live trader.
- **Comparison after 4–6 weeks:** ROI with a 90% band, win rate, P&L, worst drawdown, fees, copy rate, skip reasons, NBA/NFL, moneyline/spread, and US price vs his. Fewer than 100 closed bets is flagged "early".

## 6. Evaluation rigor

- Scouting separated the screening window (Sep 1–Nov 8) from out-of-sample (Nov 8–24).
- The simulator was validated against real fills: −26.0% simulated vs −24.9% real, with the same fill on 87 of 90.
- Selection bias remains: the four were chosen from a leaderboard. Only the forward test removes that, which is why it starts fresh.
- Hedging and bankroll effects are neutralized by copying each trader's first entry at a flat $3.

## 7. Dashboard (needs deploy)

All values come from new `/api/live/*` endpoints.
- **Live:** trader, mode, sizing label, exposure bar, limits, recent copies (Polymarket-confirmed result ✓), unfilled orders, then execution analytics (latency table, slippage, fill rate, skip reasons, signal log).
- **Performance:** Polymarket-confirmed P&L vs bot record, fees, ROI by sport and bet type, corrections list, realized vs unrealized, actual vs paper.
- **Traders:** paper comparison.

## 8. Testing done

- **Unit tests:** 255 pass (230 before this work).
- **Migration 057:** additive only. Tested on Postgres 16: upgrade from 056, rerun, then downgrade and upgrade again.
- **API:** booted on a scratch database, with all endpoints exercised.
- **Pages:** screenshotted with production data loaded read-only.
- **Read-only production checks:** settings, the reconciliation run and the matcher runs.
- **No real orders were placed.** Nothing was restarted or redeployed.

## Needs your approval

Deploy the branch: it merges to main and Railway redeploys all three services. The worker restarts once, and migration 057 runs on start.

What changes live:
- monitor window and paging
- decision logging
- fee at fill
- the closer/reconcile fixes
- the paper book and hourly reconciliation threads in the API

Trading rules, stake and limits are unchanged.
