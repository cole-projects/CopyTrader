# Trader scouting: NBA/NFL copy candidates vs BreakTheBank (research only)

Generated 2026-11-24. Nothing here changed live trading, the live trader, staking or limits. All simulations are separate from live records.

## Method

- Universe: top 200 sports traders by P&L on Polymarket's leaderboard (all-time, month, week): 478 wallets. 98 were active in the last 7 days with ≥50% of recent volume in NBA/NFL.
- History: every NBA/NFL trade, redemption, merge and split since Sep 1, 2026 (public data API). Results from the CLOB market records.
- Copy simulation = your live rules: one \$3 bet per market and side at his first buy; 30¢ floor; skip if the price moved >2¢ by the time you'd fill; follow his first sell (exit at his sell price), else hold to settlement; Polymarket US fees (8.63% × p × (1−p) per share, fitted from your fills).
- Copy slippage: price ~14 s after his buy (your median copy delay) from CLOB price history. Calibrated on your 90 real fills: predicted +0.23¢ vs actual +0.27¢.
- Simulator check: on the 90 BreakTheBank markets you actually copied it gives −26.0% vs your real −24.9% (same fill on 87 of 90).
- **Screening** = games Sep 1–Nov 7 (used to pick the shortlist). **Out-of-sample** = games Nov 8–23 (not used for selection).
- Shortlist filters (screening data only): full history, ≥35 copyable bets, ≥60% of his money in moneyline/spread, ≤25% hedged markets, ≤50% in-game entries. 36 wallets passed; top 12 by the lower end of their 90% range + BreakTheBank.

## Ranking (evidence of repeatable, copyable profit)

| # | Trader | Screen copy ROI (bets) | Out-of-sample copy ROI (bets) | Full period ROI, 90% range | Chance ROI ≤ 0 | Max DD (\$3 bets) | NBA / NFL copy ROI | His own ROI (screen → OOS) | Notes |
|---|---|---|---|---|---|---|---|---|---|
| 1 | qinlaoban (0x1aa20e9c) | 16.8% (58) | 5.7% (36) | 12.5% (-3.9 to 29.6) | 11% | \$16 | 12.5 / — | 21.9% → 22.4% | NBA only. Positive in both periods; 0% in-game; ~2 fills per game; 31% of his money in totals/props you can't copy. |
| 2 | tian888 (0xa3fec54e) | 14.4% (43) | 0.8% (38) | 8.0% (-8.2 to 24.1) | 21% | \$15 | 8.0 / — | 8.1% → 23.9% | NBA only. 23% of copies exit when he sells (bot follows). Small sample. |
| 3 | Siddhartha1 (0xc95ed399) | 27.9% (39) | -0.2% (174) | 4.9% (-6.2 to 16.5) | 24% | \$83 | -2.1 / 16.2 | 42.6% → 12.8% | NFL strong, NBA flat. Behaviour changed OOS (position size \$15k → \$3.5k, many more NBA bets). |
| 4 | 0xBc43… (0xbc43c8bf) | 22.5% (159) | -49.3% (35) | 9.5% (-2.8 to 21.5) | 10% | \$81 | -43.2 / 22.0 | 9.2% → -28.3% | NFL strong in screen, collapsed OOS (−49%). Unstable. |
| 5 | bands1 (0xa080dadd) | 8.4% (125) | -9.9% (59) | 2.6% (-9.5 to 14.3) | 36% | \$52 | 0.2 / 3.3 | 4.6% → 2.5% | Most consistent weekly record (8 of 12 weeks up) but no clear edge. |
| 6 | robloxgamblemaster (0x6ac5bb06) | 6.9% (148) | -3.8% (145) | 1.6% (-7.5 to 10.4) | 38% | \$58 | 3.8 / -49.4 | 5.0% → 2.5% | His profit comes from huge positions (\$36k median, 19 fills); flat copies near zero. |
| 7 | ianf2026 (0x81d972db) | 21.2% (101) | -33.4% (51) | 2.9% (-9.9 to 15.5) | 34% | \$64 | 2.9 / — | 34.6% → -21.7% | Top screen result collapsed OOS (−33%). |
| 8 | BreakTheBank (0xf0318c32) | -6.8% (421) | 0.2% (242) | -4.2% (-10.7 to 2.5) | 85% | \$153 | -13.0 / 5.2 | 16.6% → -10.2% | His dollar ROI +7.5% but equal-weight −0.3%: his profit is from bet sizing/adding, not copyable at flat stakes. NFL +5%, NBA −13%. |
| 9 | darkumbreon88 (0x0235dc24) | 3.7% (315) | -4.3% (326) | -0.4% (-5.4 to 4.7) | 55% | \$85 | -2.6 / 2.4 | -9.6% → 8.8% | 641 bets around zero. Mostly favourites (64¢ avg). |
| 10 | hgawx (0xb5b60d82) | 7.6% (40) | -15.4% (18) | 0.5% (-13.0 to 13.8) | 48% | \$15 | 0.5 / — | 6.1% → 4.4% | 60% of copies depend on following his exits; small sample. |
| 11 | SunlineTicker (0x4df332e2) | -2.9% (1312) | -3.9% (417) | -3.2% (-7.2 to 0.8) | 91% | \$186 | -1.9 / -6.3 | -0.3% → -3.5% | 1,729 bets, consistently slightly negative; 23% hedged. |
| 12 | purplegatto (0x032eb1bc) | -3.7% (685) | -6.6% (319) | -4.6% (-9.5 to 0.1) | 95% | \$148 | -4.7 / -4.6 | -1.5% → 8.2% | 1,004 bets, negative; 17% hedged. |
| 13 | ropetard (0x2c866881) | -6.9% (112) | -5.8% (107) | -6.3% (-8.6 to -4.4) | 100% | \$45 | -6.3 / — | 3.5% → 1.2% | Scalper: sells 96% of positions; copies lose every period. Not copyable. |

## Copyability details

| Trader | Fills per game | Hedged markets | In-game first entries | Sells before settle (\$ sold / \$ bought) | Median position | His money in copyable types | Avg slippage at 14 s | Moves >2¢ |
|---|---|---|---|---|---|---|---|---|
| qinlaoban | 2 | 1% | 0% | 0.01 | \$2,835 | 68% | -0.05¢ | 0% |
| tian888 | 2.0 | 8% | 9% | 0.04 | \$7,000 | 67% | -0.44¢ | 0% |
| Siddhartha1 | 3 | 0% | 1% | 0.07 | \$5,000 | 89% | 0.27¢ | 0% |
| 0xBc43… | 18.5 | 6% | 13% | 0.00 | \$15,657 | 83% | 0.34¢ | 0% |
| bands1 | 8 | 1% | 10% | 0.00 | \$9,800 | 78% | 0.32¢ | 0% |
| robloxgamblemaster | 19 | 2% | 1% | 0.00 | \$35,526 | 86% | 0.32¢ | 0% |
| ianf2026 | 6 | 4% | 16% | 0.04 | \$3,735 | 70% | 0.00¢ | 0% |
| BreakTheBank | 12.0 | 1% | 5% | 0.00 | \$19,948 | 97% | 0.49¢ | 0% |
| darkumbreon88 | 4.0 | 4% | 0% | 0.00 | \$206 | 97% | 0.15¢ | 0% |
| hgawx | 1 | 0% | 1% | 0.05 | \$4,010 | 74% | -0.04¢ | 0% |
| SunlineTicker | 2.0 | 23% | 4% | 0.00 | \$612 | 78% | 0.06¢ | 0% |
| purplegatto | 2 | 17% | 5% | 0.00 | \$262 | 91% | -0.62¢ | 0% |
| ropetard | 1.0 | 12% | 3% | 1.01 | \$10,272 | 98% | -0.05¢ | 0% |

## What the evidence says

- No candidate has a statistically established copyable edge. The best full-period result (qinlaoban, +12.5% on 94 bets) still has about a 1-in-10 chance of being zero or worse.
- Screening winners did not hold up: the 3 wallets whose screening range was entirely above zero went −49%, −33% and −0.2% out of sample. With 36 wallets screened, about 2 would clear that bar by luck alone.
- Big leaderboard profits mostly come from position size and repeated entries, which flat \$3 copies don't capture (BreakTheBank, robloxgamblemaster).
- Rough sample needed to confirm an edge: about 190 bets for +12% ROI, about 1,100 bets for +5%.

## BreakTheBank: copied vs not copied (Nov 8–23)

- 255 BreakTheBank signals in the window; the bot copied 90 (simulated −26.0%, real −24.9%). The 165 it didn't copy simulate at +8.3%.
- Of those 165: 25 came before live start, 12 hit the \$70 exposure cap, 128 are unexplained (no US market match, price moved, or bot down). The bot doesn't store skip reasons, so this can't be resolved from records.

## Data limitations

- Survivorship/selection bias: candidates come from leaderboards ranked on past profit (month and week especially).
- 11 very high-frequency wallets have only partial history and were excluded from the shortlist.
- US market availability wasn't checked per market (moneyline and spread assumed copyable); BreakTheBank shows many signals don't actually get copied.
- Traders' own fees aren't visible; their ROI is before fees.
- Slippage uses ~1-minute price history; exits assume your sell fills at his sell price.
- Exposure cap and order-book depth not modelled.
- Short history: NFL ~11 weeks, NBA ~5 weeks; out-of-sample is only 2 weeks.
