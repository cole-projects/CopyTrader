# NBA edge research: backtests, game models, and "flux"

Research notes from 2026-12-18. Nothing here is wired into the live bot or the paper book. Files under `docs/` deploy nothing on Railway.

**Status:** ideas and backtest results only. Nothing below has been forward-tested in paper.

---

## 1. Strategy tested: copy buys at 38–42¢, sell at 60¢, Kelly sizing

**Answer: not profitable on its own.**

- **Why a 60¢ exit can't add edge:** in a fair market, a bet bought at 40¢ reaches 60¢ about 2/3 of the time ("optional stopping": the exit rule alone creates no edge).
- **Break-even point:** after the entry fee, it must reach 60¢ **69.4%** of the time.

Results with a flat $4 per bet, selling at 60¢ (a resting limit order, no exit fee), otherwise held to settlement:

| Trader | History | Separate bets | Reached 60¢ | Result | 90% range |
|---|---|---|---|---|---|
| BreakTheBank | 340,160 records since Jan 2026 | 207 | 68% | −2.5% | −11% to +5% |
| Siddhartha1 | 18,527 trades since Sep 2026 | 76 | 51% | −19.6% | −34% to −6% |
| ropetard | 9,953 trades since Feb 2026 | 29 | 76% | +7.2% | −12% to +26% |

- **Other exits** (55¢, 65¢, 70¢, hold to the end) and **pregame-only** didn't fix it consistently.
- **Paying 1¢ more to get in** roughly doubles BreakTheBank's loss.

### BreakTheBank with the old live Kelly sizing, clamped to $2–$7

The formula comes from `backend/app/services/kelly.py` and the Nov 24 settings backup.

- **Stake:** 0.25 × full Kelly × $70 bankroll. The bankroll is fixed and doesn't compound.
- **Full Kelly:** (p − price) ÷ (1 − price). If p ≤ price, skip the bet.
- **p:** his adaptive NBA/NFL win rate, a Beta-Binomial with priors NBA 271 games @ 42.1% and NFL 283 @ 53.4%, updated +1 per settled bet.
- **Limits:** NBA/NFL only, $70 max open at once.

| Version (105 bets, Jan 25 – Dec 16) | Staked | P&L | 90% range |
|---|---|---|---|
| Kelly $2–$7, sell at 60¢ | $320 | −$0.52 (−0.2%) | −$37 to +$33 |
| Same, paying 1¢ more | $283 | −$11 (−3.9%) | −$44 to +$20 |
| Kelly $2–$7, hold to the end | $320 | +$29 (+9.1%) | −$37 to +$92 |
| Flat $4, sell at 60¢ | $432 | +$0.39 | −$46 to +$45 |

**Flaw:** Kelly uses his *whole-sport* win rate (NFL ≈ 53%). That treats every 40¢ NFL bet as a 13-point edge, which the data doesn't support.

## 2. What separates BreakTheBank's profitable bets (1,036 settled NBA/NFL bets)

**Measure:** return per $1 at his price, held to settlement, after the entry fee. Win rate alone is misleading: he wins exactly 50% overall and still returns −0.9%.

**Test method:** a pattern counts only if it worked in *both* halves of the year (Jan–Oct, then Oct–Dec).

| Pattern | Jan–Oct | Oct–Dec | Verdict |
|---|---|---|---|
| Placed 3+ h before kickoff | +20% (108) | +9% (50) | Most consistent |
| 3+ h before AND price ≥ 30¢ | +16% (100) | +16% (47) | Same in both halves |
| NFL moneylines + over/unders | +22% (120) | +13% (95) | Good; NFL spreads and all NBA lose |
| Longshots under 30¢ | — | — | Bad: under 20¢ won 0/15; 20–30¢ returned −41% |
| 38–42¢ only | +23% (56) | −16% (40) | Flipped. Doesn't hold up |

- **No real difference:** favorite vs. underdog, his bet size, in-game bets.
- **Single-fill bets lost −24%, but that's only known in hindsight.** A "copy only after his second buy" rule could use it. Untested.
- **Caveat:** about 40 slices were compared, so 2–3 will look good by luck. The filters were also chosen on this same data. Only forward paper results count.

### Best filter, and how close it gets to "better than 50-50"

**Rule:** price ≥ 30¢ AND (placed 3+ h before kickoff OR NFL moneyline/over-under).

- **303 bets:** won 59% when 52% was needed to break even, for **+15.5%** return.
- **Chance it's at least break-even:** about 100% when the results are reshuffled (bootstrap), and 97% on Oct–Dec only.
- **Paying 1¢ more** cuts it to +13.2%.
- **Volume:** 264 bets in the last 90 days, about 85 a month in football season. Expect far fewer outside it.

## 3. Bet size

**Recommendation: about 2.5% of the *current* bankroll per bet, minimum $2, maximum $7, total open ≤ 50% of the bankroll.**
In dollars: $2 on $70, $5 on $200, $7 only above about $280.

- **Concurrency:** up to **19** filtered bets were open at once on NFL Sundays.
- **Kelly check:** the backtest edge (+6.2 points over price + fee) gives full Kelly ≈ 13%. Halving the edge for realism and taking ¼ of that gives about 1.6–3%.
- **Simulation:** 2,000 simulated seasons on a $70 bankroll, paying 1¢ more than him:

| Stake | Full backtest edge | Half the edge | Zero edge (chance of losing half) |
|---|---|---|---|
| Flat $2 | $70 → $144 | $70 → $107 | 14% |
| Flat $4 | $70 → $218 | $70 → $143 (9% lose half) | 36% |
| Flat $7 | $70 → $328 | $70 → $185 (26% lose half) | 57% |
| 2% of bankroll | $70 → $139 | $70 → $95 (0% lose half) | 3% |

**Correlation:** bets on the same game are correlated, so real swings are bigger than these simulations. Stay at the low end until paper confirms the edge.

## 4. Basketball factors ("flux")

**Edge rule:** a factor helps only if you learn it before the price moves, the market reacts to it wrongly, or it beats the closing price after fees.

### Before tip-off

| Factor | Measure | Importance |
|---|---|---|
| Who plays | Injury status, confirmed starters (~30 min before tip), minutes limits | Biggest (5–15 point swings); speed matters most |
| Team strength | Opponent-adjusted net rating, recent form, current-roster lineups | Large, but well priced |
| Rest and travel | Back-to-backs, 3 games in 4 nights, miles, time zones, altitude (DEN, UTA), road-trip length | Medium; often underweighted |
| Home or away | About 2–2.5 points now; varies by arena | Small to medium, well priced |
| Matchup and style | Pace, 3-point rate, rebounding and turnover gaps, rim protection | Medium (over/unders) |
| Referees | Crew assigned on game-day morning; foul, free-throw and scoring rates | Small to medium (over/unders) |
| Coach | Rotation length, blowout habits, timeouts, late-game play, rest decisions | Small; explains in-game patterns |
| Motivation | Tanking, locked seeding, rest before big games | Medium late in the season |
| Market | Opening vs. current price, sharp books vs. Polymarket | A Polymarket lag behind sharp books is an edge |

**Mental health:** not public, and guessing is unreliable and unfair to the players. Use what can be measured: "personal reasons" on the injury report, returns from long absences, minutes load, announced minutes limits.

### During the game

| Factor | Why it matters | Possible edge |
|---|---|---|
| Score and time left (plus possession) | About 90% of live win probability | None by itself; the baseline |
| Shooting luck | Half-game 3-point % is mostly noise | Market overreaction to hot shooting (top test) |
| Foul trouble / bonus | Star sits | Price slow to account for the lost minutes |
| Mid-game injury | Biggest shock during a game | Speed |
| Who's on the court | Bench stretches, star rest | Bench-heavy swings |
| Pace | Mostly affects over/unders | Live totals |
| Rebounds, turnovers, free throws | Hold up better than shooting % | Shows who's "really" ahead |
| Blowouts | Starters pulled | Late spreads and totals |
| Late-game tactics | Intentional fouls, timeouts, possession | The last 2 minutes need their own model |
| "Momentum" and runs | Mostly noise | Test as an overreaction only |

### Sources

| Need | Source | Notes |
|---|---|---|
| Past and live games: play-by-play, box, odds, injuries | ESPN public API (`site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard`, `/summary?event=`) | **Works** (checked 2026-12-18); unofficial |
| NBA.com live data / stats.nba.com | cdn.nba.com, stats.nba.com | **Return 403 to automated requests.** Don't work around it |
| Live scores pushed to you | Polymarket sports websocket `wss://sports-api.polymarket.com/ws` | Free; reply `pong` to the 5 s `ping`. Polymarket says it may be delayed and shouldn't drive trades |
| Licensed feed | Sportradar | Enterprise pricing; push updates |
| Injuries | Official NBA injury report (timestamped PDFs), ESPN/CBS, team reporters on X | No official API |
| Sportsbook odds | The Odds API (free tier / about $30 a month) | Spots Polymarket lagging sharp books |
| Polymarket prices before and during games | `data-api.polymarket.com/v2/trades?condition_id=` (full history) | Rebuilds price paths for past games |

### Polymarket endpoint changes (found 2026-12-18)

- **CLOB `/prices-history` is retired (HTTP 410).**
  - **Replacement:** `data-api.polymarket.com/v2/prices-history?token_id=&start=&end=&bucket_seconds=`.
  - **How far back it goes:** 1-minute buckets cover only about 8 days and hourly about 3 months, with nothing before about Sep 2026.
  - **Still on the old endpoint:** `trader_report.fetch_close` (closing prices for the Trader score) and `paper_backtest`. **Not fixed yet.**
- **Data API v1 is retired.** Use `/v2/activity?user=` and `/v2/trades?condition_id=`.

## 5. Model design (not built)

### Models, each voting a win probability per game

1. Elo ratings (the Elo K-factor is tuned)
2. Efficiency stats (net rating, pace, shooting, turnovers, rebounding, free throws)
3. Who's playing (player value × availability)
4. Schedule rules (rest, travel, time zones, altitude)
5. Matchup and referee crew
6. Market baseline: the Polymarket opening price, the one to beat
7. Live win probability (section 6)
8. BreakTheBank filter signal

### Recursive tournament voting

1. **Rounds:** each round is one week of past games, played in order.
2. **Matches:** models are paired off. The winner predicts better *and* makes money after fees against the Polymarket price.
3. **Weights:** winners gain weight, losers lose it.
4. **Recursion:** each round, the top two are blended into a new voter that enters the next round.
5. **Kelly fraction:** candidates (0, 0.10, 0.25, 0.50) compete, and the range narrows around the winner each round. The winner is the fastest bankroll growth with **no drop over 30%**.
6. **Held-back season:** the latest season is tested once at the end. If the combined vote can't beat the market baseline there, **K = 0** (don't bet).

### Connecting the models: log-odds stacking anchored to the market

```
z  = logit(market price)
   + w_game × (logit(game model) − logit(market price))
   + w_btb  × (1 if BreakTheBank bet this side and it fits the filter, else 0)
p* = 1 / (1 + e^(−z))      # combined fair value
```

- **Fitting:** weights are fitted walk-forward with logistic regression (market price as the offset), refit weekly.
- **Caps:** each weight is capped between 0 and 1. A weight near 0 means that model adds nothing beyond the market.

| Decision | Rule |
|---|---|
| Copy a buy | p* > price + fee + margin (e.g. 2 points) |
| Stake | K × (p* − cost) ÷ (1 − cost) × bankroll, within $2–$7 |
| Sell an open bet | Best bid − sale fee > p* + margin (the market is overpaying) |
| Avoid jumping in and out | Signal must hold for 2 updates; never act on model data older than 30 s |

**Why not neural networks or reinforcement learning:** about 1,200 games a season is too little data. They would mostly learn noise.

### Running alongside the copy bot

- **How they communicate:** the game model writes one row per open bet (bet, fair value, time updated) to a shared table. The worker reads it each loop.
- **When the worker sells:** if fair value is missing or stale, it holds. It sells only when the price is above fair value plus fees and margin. A sell order can also rest a few cents above fair value.
- **Safety:**
  - paper first;
  - the model can only *sell* existing positions;
  - a separate on/off switch per book;
  - the current live setup is unchanged until approved;
  - the worker change restarts the live worker, so ask before pushing.

**Cheapest first test:** replay BreakTheBank's and ropetard's past bets with prices rebuilt from trades. Compare hold-to-the-end with "sell when the price runs well above fair value."

## 6. How to calculate flux

### Step 1: Live win probability

```
f           = minutes left ÷ 48
expected    = lead + pregame_spread × f + (+0.5 with the ball / −0.5 without) + adjustments
spread_left = 13 × √f           # ~13 pts = SD of NBA final margins (tune on data)
z           = expected ÷ spread_left
Win %       = Φ(z)              # Excel: NORM.S.DIST(z, TRUE)
```

**Example:** home was a 4-point favorite, Q3 with 6:00 left (18 min), home down 5, home ball.

- f = 0.375
- expected = −5 + 1.5 + 0.5 = −3.0
- spread_left = 7.96
- z = −0.377
- **Win % = 35.3%**

### Step 2: Flux and leverage

```
flux per play = Win % after − Win % before
leverage      = φ(z) ÷ spread_left     # how much one point moves Win %; Excel: NORM.S.DIST(z, FALSE)
```

| Moment | Win % | One point moves it |
|---|---|---|
| Q3 6:00, home down 5, home ball | 35.3% | 4.7 pts |
| Home hits a 3, other team's ball | 44.9% (flux +9.6) | 5.0 pts |
| 2:00 left, tied, home ball | 59.9% | 14.6 pts |

### Step 3: Adjustments, as points added to `expected`

- **Foul trouble / injury:** star's plus-minus per 48 × minutes lost ÷ 48. Example: +8 × 6 ÷ 48 = −1 point, so 35.3% → **30.8%**.
- **Lineup on court:** lineup rating minus usual starters, × minutes ÷ 48.
- **Blowout:** shrink the pregame spread for the rest of the game toward 0.
- **Hot shooting:** never subtract points already scored. Just keep team strength (the pregame spread) unchanged.

### Step 4: Compare with the market

```
gap          = market price − model Win %
overreaction = Δ market price ÷ Δ model Win %   (sum by cause: 3s, dunks, fouls, timeouts)
```

- **Gap:** market 28¢ vs. model 35% is a 7-point gap against a ~1.5¢ fee. Buy or hold.
- **Overreaction:** a ratio above 1 every time after 3-point runs means the market overreacts. That's a pattern to trade against.

```python
from math import erf, exp, sqrt, pi
def win_prob(lead, mins_left, pregame_spread, has_ball, adjust=0.0, sigma=13.0):
    f = mins_left / 48
    expected = lead + pregame_spread * f + (0.5 if has_ball else -0.5) + adjust
    spread_left = sigma * sqrt(f)
    z = expected / spread_left
    win = 0.5 * (1 + erf(z / sqrt(2)))
    leverage = exp(-z * z / 2) / sqrt(2 * pi) / spread_left
    return win, leverage
```

## 7. Backtest scripts (`scripts/`)

These are read-only research scripts using public Polymarket endpoints. Run them from a scratch folder; their data files (JSON/JSONL, hundreds of MB) are not committed.

| Script | What it does |
|---|---|
| `fetch.py <wallet> <name>` | Downloads a wallet's full `/v2/activity` to `<name>.jsonl` |
| `paths2.py <name>` (env `LO`, `HI`, `CONC`) | For each first buy in the price band: trades after entry, first time each price level was hit, winner → `<name>_trades.json` |
| `winners.py` | Winner and game start for every NBA/NFL market BreakTheBank bought |
| `sim.py` | Band entry + exit-level backtest: flat stake, walk-forward half-Kelly, bootstrap ranges |
| `btb_kelly.py` | BreakTheBank with the live Kelly formula, $2–$7 clamp, $70 cap |
| `btb_themes.py` | Compares traits of winning vs. losing bets → `btb_positions.json` |

**Fee model:** 0.0695 × p × (1 − p) per share on entry; a resting sell is assumed fee-free.

**Known optimism in these backtests:**
- prices are from Polymarket international, not Polymarket US;
- entry is at his exact price;
- a 60¢ sell is assumed to fill as soon as anyone trades at 60¢.

## Next steps (when we come back)

1. Replay test: hold vs. model-based sells on past BreakTheBank/ropetard bets.
2. Paper-test the BreakTheBank filter (section 2) with 2.5% staking and the slice-specific Kelly p, holding to the end.
3. Fix the Trader score closing prices to use `/v2/prices-history`.
4. If the replay test is promising: build the ESPN loader, the pregame models and the tournament.
