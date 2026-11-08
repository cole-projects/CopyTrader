# CopyTrader strategy mechanics vs Polymarket trader patterns

Research date: 7 November 2026. Code was read in this repo; no strategy files were changed. Public trader stats are third-party snapshots and disagree with each other on some totals. Treat dollar figures as order-of-magnitude, not audited.

CopyTrader is a **single-wallet sports copy bot** for Polymarket US. It does not pick games, make markets, or size with Kelly. It copies buys from a tracked international wallet onto an identical US NBA/NFL moneyline or spread, at a **fixed dollar stake**, if risk gates pass. It holds until the source sells or the US contract settles.

---

## 1. What the code actually does

Three execution paths share the same idea and split on size and data:

| Path | Stake / exposure source | Entry | Exit |
| --- | --- | --- | --- |
| **Live** (`worker/main.py`, `RiskEngine`, `LiveExecutor`) | `StrategySettings.copy_limits(live=True)` | Poll source wallet every ~7s; match identical US contract; wait on price if needed; send a US buy | Source sell, or US settlement via `position_closer` |
| **Paper monitor** (`paper_copy.py`) | `copy_limits(live=False)` | Same sports + price-window rules; simulated fill at US ask | Source sell (paper close at his price) |
| **Backtest** (`paper_backtest.py`) | **Live** `copy_limits`, not paper | Last 50 unique closed NBA/NFL trades; skip if no US match, exposure full, or price window times out | His historical sell, or drop still-open lots |

Live and paper settings are independent. Defaults in `StrategySettings`: live $3 stake / $15 max open / 2¢ / 120s; paper $5 / $50 / 5¢ / 180s. Production has used other numbers (including $10 / $50 and $3 / $33).

There is **no Kelly, fractional Kelly, or win-rate sizing in code**. Stake is a flat USD amount. Exposure is a flat USD cap. Slots ≈ `max_open_exposure / stake`.

### Entry logic

1. **Detect a new buy.** `SourceTradeMonitor` and paper `poll_new_source_trades` hit Polymarket Data API ` /v2/activity`. First poll only sets a watermark so history is not copied. Later `TRADE` rows after the watermark are candidates. Worker loop is 7 seconds.
2. **Sports filter.** Paper and backtest keep NBA/NFL full-game moneyline or spread (`is_copyable_sports_trade`; totals dropped). Live runs every trade through `MarketMatcher`. NBA/NFL slugs go to `SportsMatcher`. Anything else is **not** auto-copied: same-title US hits are stored as unverified and skipped until approved.
3. **Identical US contract.** `SportsMatcher` requires same league, teams, start time, and the same moneyline or the same spread line. US outcome is Yes if that team is the long side, else No. No match → skip (`NO_MARKET_MATCH`). Live also requires the US market to still be tradable (`is_tradable`).
4. **One lot per market/outcome.** Already-open → `POSITION_ALREADY_OPEN` / skip. Does not add to a winner.
5. **Fixed stake, not his size.** Quantity = `stake / fill_price`. His $11 median fill or $100k ladder is ignored.
6. **Price window** (`price_window.py`). Clock starts at **his buy time**, not detection time. US executable buy is Yes ask, or `1 − bid` for No. If the US price is more than `max_price_difference_cents` worse than his fill, live/paper **park** (`WAITING_FOR_PRICE` / `_PRICE_WAITS`) and retry until `max_signal_age_seconds`, then `PRICE_TIMEOUT`. Missing US quote waits; it does not fill at his price. If it is his price or cheaper, it can take immediately.
7. **Other live gates** (`worker/risk.py`): signal older than max age → `SIGNAL_EXPIRED`; US min qty costs more than stake → `ORDER_MINIMUM_NOT_MET`; open live cost + pending orders + this stake > max exposure → `EXPOSURE_LIMIT`; no US quote on a live buy → `INSUFFICIENT_LIQUIDITY`.
8. **Live order.** `LiveExecutor` only sends **BUY**. Sells never go through this path. Limit is built from source price + cent tolerance (`pricing.build_live_order`). Duplicate `order_id` is refused.

Paper parks waits as `PaperOrder` rows. Live parks in process memory (`_PRICE_WAITS`), so a worker restart drops in-flight waits.

### Exit logic

There is no stop-loss, take-profit, or time stop of our own.

- **Source sell:** if `copy_source_exits` is on (default), close what we hold in that market/outcome. Live sells on Polymarket US (`close_positions`). Paper credits simulated cash at **his** sell price, not a US quote. If we never opened, log `SOURCE_EXIT_NOT_HELD`. Waiting price parks are cancelled.
- **US settlement:** worker reconciles open live lots against US positions (`reconcile_settled_live_positions`). Resolved contracts close at 0 or 1 (or cash value). This is how most of the Nov 4–6 live closes happened: he holds to the whistle, we do too.
- **Manual:** Account “close all” / emergency stop. Emergency stop also pauses automation.

Assumption baked in: he is a **hold-to-end directional buyer** on the contracts we copy. Early sells are copied when they appear; we do not invent an exit.

### Position sizing

- Flat `fixed_stake_usd` (live) or `paper_fixed_stake_usd` (paper).
- Cash check on paper: skip if paper balance < cost.
- Live does not Kelly-scale to the $34 wallet. If the US account has cash, it will send the configured stake until exposure or a broker error stops it.

### Risk controls

The real risk control is **slots**, not correlation:

`slots ≈ max_open_exposure_usd / fixed_stake_usd`

Examples: $10 / $50 = 5; $3 / $33 = 11; $3 / $15 = 5.

Exposure is **sum of entry costs** of open lots (plus pending order budgets), not mark-to-market, not “one game,” not “one team.” Five Jags moneylines and spreads are five slots. There is no same-game, same-team, or league cap.

Other controls: 5¢/120s-style price window (whatever is saved), one position per contract, sports-only auto-copy, live/paper pause flags, `LIVE_TRADING` / `PAPER_MODE` env gate.

No: Kelly, volatility targeting, hedge of the other side, max loss per day, max correlated exposure.

### Timeframes

- Detection: ~7s poll, plus Data API lag.
- Entry window: up to `max_signal_age_seconds` from **his** fill (default 120s).
- Hold: hours, until game settlement, unless he sells earlier.
- Backtest: last 50 unique **closed** sports trades, replayed in time order with the same exposure and price window. Fill price is international CLOB history as a stand-in for the US ask. Still-open lots at the end are not counted as copies.

### Assumptions in the code

1. An international NBA/NFL moneyline or spread has a **verified identical** US contract, or we skip. Historical gamma/US catalogs often fail this (backtests have shown large `no_market_match` counts).
2. Being a few seconds late with a 5¢ cap is close enough to his fill. Public copy studies say delay often eats the whole edge.
3. His sell, if any, is the right US exit. We do not model maker-to-taker, merge-both-sides, or rebate.
4. Independent lots: exposure treats two spreads on the same game as two uncorrelated bets.
5. Paper close-on-his-sell uses **his** exit price; live close uses the US book or settlement. Paper can look cleaner than live.
6. Backtest uses **live** limits even when run from the paper UI, so it answers “what would live have done,” not “what would paper settings do.”

---

## 2. US-facing Polymarket patterns vs CopyTrader

Public writeups (OddsFantasy, Wakeloom, POLBOTS, OrcaLayer, Rivo, Polymarket’s own market-maker interview) split sports wallets into a few buckets. CopyTrader is only the last one, and only on the US book.

| Pattern | What it is | Overlap with CopyTrader | Diverge |
| --- | --- | --- | --- |
| **Copy trading** | Mirror a public wallet after you see the fill | This is the whole product | We copy onto **US** identical contracts, fixed size, 7s poll, 5¢/120s wait. Studies of copying intl sports desks at 2–30s delay lost ~0.8–1.1¢/share (OddsFantasy) or went negative after fees (OrcaLayer, CopyGrade) |
| **Directional sports / hold to settlement** | Buy a side, ride 0 or 1 | Matches how we **exit** when he does not sell | We do not choose the side; we inherit his. No CLV filter |
| **Same-game ladder / correlated stack** | Several spreads + moneyline on one game | We will copy each line until slots fill | We have no same-game cap. This is how the Jags night cleared five slots |
| **In-play speed / latency** | Trade the game state before the book | None | 7s poll cannot harvest a 1–5 minute in-play bump. Held to the whistle, OddsFantasy found those desks **lose** |
| **Market making / both sides** | Rest quotes; or buy Yes+No under $1 and merge | None | We only buy one mapped outcome. We never quote. Maker rebates are his, not ours |
| **Mean reversion / fade the move** | Fade a spike | None | We chase his print if US is within 5¢ |
| **Leaderboard whale** | Ranked on total $ PnL and volume | We pointed at a top sports wallet | His $8M / ~$400M volume / $5M drawdowns are not copyable at $34. Leaderboards mix MM, one big bet, and unrealized PnL (Wakeloom) |
| **Sport-specialist** | Edge in one sport, not others (Rivo, Oct 2026) | We restrict to NBA+NFL | We still copy **both** NBA and NFL with the same stake. Rivo: skill did not travel across sports |
| **US vs international book** | US lists `aec-nba-…` / `asc-nfl-…` under CFTC rules | Matching layer exists specifically for this | Many of his intl trades have **no** US twin. Copier sample ≠ his full book |

US-facing copiers also cannot use the international CLOB as takers. CopyTrader’s matcher is the strategy: no identical US contract, no trade. That is stricter than generic “copy the leaderboard” apps, and it is why backtests print a wall of `no_market_match`.

---

## 3. Break the Bank

Wallet: `0xf0318c32136c2db7fec88b84869aee6a1106c80c`  
Profile: [polymarket.com/@breakthebank](https://polymarket.com/@breakthebank)

### Public numbers (as of 6–7 Nov 2026)

Trackers disagree. Use ranges.

| Source | PnL | Volume | Win rate | Sample | Notes |
| --- | --- | --- | --- | --- | --- |
| Polymarket profile | +$7.6M | $396M | — | 1,482 markets | Joined Jan 2026 |
| Rivo | +$7.8M | $88.2M “money traded” | **36%** overall | 35,615 trades; 10,811 wins / 19,432 losses settled | NFL **76%**, 7,495 settled, **+$9.3M**; NBA **46%**, 8,996 settled, **+$457k**; soccer 38%, −$2.1M; typical trade **$5**, avg entry **46¢** |
| POLBOTS | +$8.2M | $396M | — | 1,482 markets | **98% maker** fills; **293 fills/day**; median fill **$11**; 4% sells; worst drawdown **~$5.3–5.6M**; weeks in profit **62%**; “not copyable: market maker” |
| Polytrace | +$8M | 396M shares | — | 1,065 settled / 90d | 90-day return **+2.6%** on $82.7M invested |
| Polydune | +$7.9M | $392M | **41%** of resolved markets | 1,596 markets | #2 sports; #11 profitable wallets |
| Polycopy | +$10.6M | $357M | **39%** | 1,677 resolved in one cut | “Holds to resolution”; also “looks like a market maker”; 7d recently **down ~$1.1M** |
| CopyGrade | — | — | — | 371 trades / 90d | Copy replay after latency/fees: **about −100%**; score 38/100 avoid |

NFL vs NBA is the cleanest public split: **large samples on both**, NFL much higher win rate and almost all the sports profit. Overall ~36–41% win rate is not a small-sample fluke. It is consistent with buying ~46¢ outcomes and still making money on NFL favorites/spreads while NBA and soccer drag.

Style tells from those pages, plus this repo’s live tape:

- Sports-heavy, especially NFL.
- Many small fills (median ~$5–$11) and also huge open books (EPL, politics) CopyTrader will not copy.
- High fill rate (hundreds per day). POLBOTS: mostly **resting** orders. That is maker flow a US **taker** copy cannot harvest.
- Mostly **does not** buy both sides (only ~5% of markets / a few open hedges). Closer to a one-sided sports book than OddsFantasy’s two-sided merge desks — but still not a slow recreational picker.
- Often holds to settlement (Polycopy ~57%; this repo’s live closes were 0/1 settlements, not early sells).
- Ladders the same game (Jags ML + several Jags spreads on 5 Nov).
- Drawdowns of **millions**. Best month vs worst month are not a smooth equity curve (POLBOTS: Oct +$9.5M, Aug −$4.2M; peak then −$5.3M).

This repo’s **copier** tape (live Account, 6 Nov 2026): 11 closed copies, **−$37.17**, cash **$34.57**. Nov 4 NBA mixed −$4.36; Nov 5 five correlated Jags/Ravens lines **−$38.80**; Nov 6 Heat **+$6.00**. Spent ~$8–9 on the NFL night (then-$10 stake) and ~$4.60–4.80 on earlier NBA.

### Is the inconsistency a red flag given sizing math?

**Yes, for this bot and this bankroll. Not because the wallet is fake.**

Two different questions get mixed:

1. **Is Break the Bank a real, large-sample sports wallet?** Yes. Tens of thousands of fills, years of 2026 tape, NFL sample in the thousands. Inconsistency NBA vs NFL is **skill concentration**, which Rivo also found across the copy-trader universe: top-in-sport did not stay top out of sport.
2. **Can a $34 US copy account harvest that?** No. The edges that show up in his headline PnL are mostly things CopyTrader **does not implement**: maker rebates, hundreds of fills a day, soccer/politics/futures, surviving a $5M hole, and prices he got as a resting order. CopyGrade’s copy replay going to zero after latency is the same warning OddsFantasy and OrcaLayer give for sports copy in general.

**Kelly overlay (not in the code).** CopyTrader sizes a constant `$S` on every eligible buy. Fractional Kelly would size `f * bankroll` and would shrink when bets are correlated.

- NBA at ~46% wins and ~46¢ entries is **about zero Kelly** even before copy slippage. After a worse US fill, f* is negative: the rule is **do not bet**. The bot still bets $3 or $10.
- NFL at 76% *if independent* can support a large f*. Half Kelly on a $34 book is on the order of **a few dollars** per independent bet (~$3 is the right *unit*, not $10).
- Those NFL copies are **not independent**. Five Jags lines are one game. Half Kelly on one game is still a few dollars **total**, not five times $10. $10 × 5 = $50 is more than the whole wallet. Even $3 × 5 = $15 is ~**44% of $34** on one kickoff — above full Kelly for almost any honest sports edge.
- $10 / $50 looks like “5 slots of diversification.” On this trader it is **five slices of the same night**. $3 / $33 is worse: 11 slices.

So the red flag is not “36% win rate means he is unlucky.” A 36% win rate at 46¢ can be a fine business at his scale. The red flag is:

1. Headline win rate is a mix of NFL, NBA, soccer, politics — CopyTrader only takes NBA+NFL ML/spread, where NBA is the weak half.
2. Variance is huge (multi-million drawdowns). A $34 book is one correlated night from ruin; he is not.
3. Public copy-quality scores treat him as **maker / too fast to copy**.
4. This repo already realized that: **−$37 on 11 copies**, one game −$39.

Practical sizing that matches the math we actually have: keep **few slots** (the exposure cap), keep **small $ per slot** (~$3 on ~$34 is already aggressive once slots correlate), do **not** scale to $10 until cash is several times the max open cap, and treat same-game ladders as one bet even though the code does not.

---

## Sources

- Repo: `worker/main.py`, `worker/risk.py`, `worker/executor.py`, `worker/matcher.py`, `worker/sports.py`, `worker/monitor.py`, `backend/app/services/paper_copy.py`, `paper_backtest.py`, `price_window.py`, `wallet_activity.py`, `position_closer.py`, `backend/app/models/settings.py`
- [Rivo trader page](https://rivo.markets/trader/polymarket/0xf0318c32136c2db7fec88b84869aee6a1106c80c) and [best trader per sport](https://rivo.markets/research/best-trader-per-sport-2026-10-15)
- [OddsFantasy: how top sports traders make money](https://oddsfantasy.com/en/blog/how-top-polymarket-sports-traders-make-money)
- [Wakeloom: copying the leaderboard](https://www.wakeloom.com/en/guides/polymarket-leaderboard-copy-pitfalls/)
- [POLBOTS BreakTheBank](https://polbots.com/wallets/breakthebank), [CopyGrade](https://copygrade.com/wallet/0xf0318c32136c2db7fec88b84869aee6a1106c80c), [Polytrace](https://polytrace.app/traders/0xf0318c32136c2db7fec88b84869aee6a1106c80c), [Polycopy](https://polycopy.app/trader/0xf0318c32136c2db7fec88b84869aee6a1106c80c)
- [OrcaLayer: strategies that don’t work](https://orcalayer.com/blog/polymarket-strategies-that-dont-work)
- [Polymarket: Meet Your Market Maker](https://news.polymarket.com/p/meet-your-market-maker)
