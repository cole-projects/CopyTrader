# Sizing simulation: same 90 copied trades, Nov 8–23, 2026

Same trades, your actual entry prices, exchange-verified exits and Polymarket US fees. Only the stake changes.
Stake = share cost before fees; fees are added on top and scale with stake. ROI = P&L / stake. Max drawdown = worst peak-to-trough of cumulative P&L, trades ordered by close time.

His sizing (scaled) = each trade's stake proportional to the size of **the specific fill of his that the bot copied**, scaled so total stake equals your actual Kelly total (.37).

## All 90

| Strategy | Staked | P&L | ROI | Won/Lost | Avg win | Avg loss | Max drawdown | Fees |
|---|---|---|---|---|---|---|---|---|
| Kelly (actual) | $390.37 | $-132.74 | -34.0% | 35/55 | $3.94 | $-4.92 | $170.11 (44% of staked) | $20.31 |
| Flat $3 | $270.00 | $-67.16 | -24.9% | 35/55 | $2.97 | $-3.11 | $83.94 (31% of staked) | $13.42 |
| Flat $5 | $450.00 | $-111.94 | -24.9% | 35/55 | $4.94 | $-5.18 | $139.91 (31% of staked) | $22.37 |
| His sizing (scaled) | $390.37 | $-117.97 | -30.2% | 35/55 | $3.60 | $-4.44 | $224.77 (58% of staked) | $17.45 |

Largest five losing trades (market, stake, loss, your price):

- **Kelly (actual):** asc-nfl-was-nyg-2026-11-12-pos-8pt5 $9.66 → $-10.36 at 24.0¢; asc-nfl-was-nyg-2026-11-12-pos-7pt5 $9.19 → $-9.84 at 25.0¢; aec-nfl-jax-ten-2026-11-15 $8.93 → $-9.64 at 16.5¢; aec-nfl-ind-hou-2026-11-19 $8.76 → $-9.46 at 15.5¢; asc-nfl-sf-dal-2026-11-15-pos-1pt5 $8.49 → $-9.02 at 33.5¢
- **Flat $3:** aec-nfl-ind-hou-2026-11-19 $3.00 → $-3.24 at 15.5¢; aec-nfl-jax-ten-2026-11-15 $3.00 → $-3.24 at 16.5¢; aec-nba-no-okc-2026-11-20 $3.00 → $-3.23 at 19.0¢; aec-nba-mil-orl-2026-11-13 $3.00 → $-3.22 at 22.0¢; asc-nfl-was-nyg-2026-11-12-pos-8pt5 $3.00 → $-3.22 at 24.0¢
- **Flat $5:** aec-nfl-ind-hou-2026-11-19 $5.00 → $-5.40 at 15.5¢; aec-nfl-jax-ten-2026-11-15 $5.00 → $-5.40 at 16.5¢; aec-nba-no-okc-2026-11-20 $5.00 → $-5.38 at 19.0¢; aec-nba-mil-orl-2026-11-13 $5.00 → $-5.37 at 22.0¢; asc-nfl-was-nyg-2026-11-12-pos-8pt5 $5.00 → $-5.36 at 24.0¢
- **His sizing (scaled):** aec-nba-ind-cle-2026-11-20 $78.63 → $-83.80 at 33.0¢; aec-nfl-tb-det-2026-11-22 $35.03 → $-36.63 at 34.2¢; asc-nfl-cin-was-2026-11-23-neg-6pt5 $34.70 → $-35.95 at 48.0¢; asc-nfl-cin-was-2026-11-23-neg-5pt5 $34.14 → $-35.23 at 53.0¢; aec-nba-mem-min-2026-11-21 $23.37 → $-24.46 at 34.0¢

## NBA

| Strategy | Staked | P&L | ROI | Won/Lost | Avg win | Avg loss | Max drawdown | Fees |
|---|---|---|---|---|---|---|---|---|
| Kelly (actual) | $40.45 | $-32.33 | -79.9% | 4/19 | $1.76 | $-2.07 | $32.33 (80% of staked) | $2.63 |
| Flat $3 | $69.00 | $-40.23 | -58.3% | 4/19 | $5.06 | $-3.18 | $40.23 (58% of staked) | $4.12 |
| Flat $5 | $115.00 | $-67.04 | -58.3% | 4/19 | $8.43 | $-5.30 | $67.04 (58% of staked) | $6.87 |
| His sizing (scaled) | $114.75 | $-121.68 | -106.0% | 4/19 | $0.01 | $-6.41 | $121.68 (106% of staked) | $6.97 |

Largest five losing trades (market, stake, loss, your price):

- **Kelly (actual):** aec-nba-no-sa-2026-11-21 $5.48 → $-5.83 at 9.0¢; aec-nba-no-okc-2026-11-20 $4.19 → $-4.51 at 19.0¢; aec-nba-mil-orl-2026-11-13 $3.90 → $-4.19 at 22.0¢; aec-nba-cha-lal-2026-11-17 $3.05 → $-3.26 at 28.0¢; aec-nba-ind-phi-2026-11-15 $2.88 → $-3.08 at 28.0¢
- **Flat $3:** aec-nba-no-okc-2026-11-20 $3.00 → $-3.23 at 19.0¢; aec-nba-mil-orl-2026-11-13 $3.00 → $-3.22 at 22.0¢; aec-nba-tor-phi-2026-11-12 $3.00 → $-3.21 at 28.0¢; aec-nba-ind-phi-2026-11-15 $3.00 → $-3.21 at 28.0¢; aec-nba-cha-lal-2026-11-17 $3.00 → $-3.21 at 28.0¢
- **Flat $5:** aec-nba-no-okc-2026-11-20 $5.00 → $-5.38 at 19.0¢; aec-nba-mil-orl-2026-11-13 $5.00 → $-5.37 at 22.0¢; aec-nba-tor-phi-2026-11-12 $5.00 → $-5.35 at 28.0¢; aec-nba-ind-phi-2026-11-15 $5.00 → $-5.35 at 28.0¢; aec-nba-cha-lal-2026-11-17 $5.00 → $-5.34 at 28.0¢
- **His sizing (scaled):** aec-nba-ind-cle-2026-11-20 $78.63 → $-83.80 at 33.0¢; aec-nba-mem-min-2026-11-21 $23.37 → $-24.46 at 34.0¢; aec-nba-ind-ny-2026-11-22 $7.62 → $-7.99 at 30.0¢; aec-nba-ind-phi-2026-11-15 $3.18 → $-3.40 at 28.0¢; aec-nba-lal-pho-2026-11-15 $0.72 → $-0.76 at 40.0¢

## NFL

| Strategy | Staked | P&L | ROI | Won/Lost | Avg win | Avg loss | Max drawdown | Fees |
|---|---|---|---|---|---|---|---|---|
| Kelly (actual) | $349.91 | $-100.41 | -28.7% | 31/36 | $4.22 | $-6.43 | $140.86 (40% of staked) | $17.68 |
| Flat $3 | $201.00 | $-26.94 | -13.4% | 31/36 | $2.70 | $-3.07 | $64.04 (32% of staked) | $9.30 |
| Flat $5 | $335.00 | $-44.89 | -13.4% | 31/36 | $4.49 | $-5.12 | $106.73 (32% of staked) | $15.50 |
| His sizing (scaled) | $275.61 | $3.71 | 1.3% | 31/36 | $4.06 | $-3.40 | $107.86 (39% of staked) | $10.48 |

Largest five losing trades (market, stake, loss, your price):

- **Kelly (actual):** asc-nfl-was-nyg-2026-11-12-pos-8pt5 $9.66 → $-10.36 at 24.0¢; asc-nfl-was-nyg-2026-11-12-pos-7pt5 $9.19 → $-9.84 at 25.0¢; aec-nfl-jax-ten-2026-11-15 $8.93 → $-9.64 at 16.5¢; aec-nfl-ind-hou-2026-11-19 $8.76 → $-9.46 at 15.5¢; asc-nfl-sf-dal-2026-11-15-pos-1pt5 $8.49 → $-9.02 at 33.5¢
- **Flat $3:** aec-nfl-ind-hou-2026-11-19 $3.00 → $-3.24 at 15.5¢; aec-nfl-jax-ten-2026-11-15 $3.00 → $-3.24 at 16.5¢; asc-nfl-was-nyg-2026-11-12-pos-8pt5 $3.00 → $-3.22 at 24.0¢; asc-nfl-was-nyg-2026-11-12-pos-7pt5 $3.00 → $-3.21 at 25.0¢; asc-nfl-sf-dal-2026-11-15-pos-1pt5 $3.00 → $-3.19 at 33.5¢
- **Flat $5:** aec-nfl-ind-hou-2026-11-19 $5.00 → $-5.40 at 15.5¢; aec-nfl-jax-ten-2026-11-15 $5.00 → $-5.40 at 16.5¢; asc-nfl-was-nyg-2026-11-12-pos-8pt5 $5.00 → $-5.36 at 24.0¢; asc-nfl-was-nyg-2026-11-12-pos-7pt5 $5.00 → $-5.35 at 25.0¢; asc-nfl-sf-dal-2026-11-15-pos-1pt5 $5.00 → $-5.31 at 33.5¢
- **His sizing (scaled):** aec-nfl-tb-det-2026-11-22 $35.03 → $-36.63 at 34.2¢; asc-nfl-cin-was-2026-11-23-neg-6pt5 $34.70 → $-35.95 at 48.0¢; asc-nfl-cin-was-2026-11-23-neg-5pt5 $34.14 → $-35.23 at 53.0¢; asc-nfl-pit-cin-2026-11-15-pos-3pt5 $2.97 → $-3.12 at 49.5¢; aec-nfl-bal-car-2026-11-22 $2.98 → $-3.10 at 42.8¢

## NFL moneyline

| Strategy | Staked | P&L | ROI | Won/Lost | Avg win | Avg loss | Max drawdown | Fees |
|---|---|---|---|---|---|---|---|---|
| Kelly (actual) | $78.00 | $-18.48 | -23.7% | 8/6 | $4.04 | $-8.47 | $46.94 (60% of staked) | $4.35 |
| Flat $3 | $42.00 | $2.00 | 4.8% | 8/6 | $2.64 | $-3.18 | $16.55 (39% of staked) | $2.08 |
| Flat $5 | $70.00 | $3.33 | 4.8% | 8/6 | $4.40 | $-5.31 | $27.59 (39% of staked) | $3.46 |
| His sizing (scaled) | $108.40 | $4.00 | 3.7% | 8/6 | $5.47 | $-6.62 | $39.75 (37% of staked) | $4.34 |

Largest five losing trades (market, stake, loss, your price):

- **Kelly (actual):** aec-nfl-jax-ten-2026-11-15 $8.93 → $-9.64 at 16.5¢; aec-nfl-ind-hou-2026-11-19 $8.76 → $-9.46 at 15.5¢; aec-nfl-pit-cin-2026-11-15 $8.08 → $-8.58 at 34.5¢; aec-nfl-tb-det-2026-11-22 $7.90 → $-8.26 at 34.2¢; aec-nfl-sf-dal-2026-11-15 $7.68 → $-8.15 at 36.0¢
- **Flat $3:** aec-nfl-ind-hou-2026-11-19 $3.00 → $-3.24 at 15.5¢; aec-nfl-jax-ten-2026-11-15 $3.00 → $-3.24 at 16.5¢; aec-nfl-pit-cin-2026-11-15 $3.00 → $-3.19 at 34.5¢; aec-nfl-sf-dal-2026-11-15 $3.00 → $-3.18 at 36.0¢; aec-nfl-tb-det-2026-11-22 $3.00 → $-3.14 at 34.2¢
- **Flat $5:** aec-nfl-ind-hou-2026-11-19 $5.00 → $-5.40 at 15.5¢; aec-nfl-jax-ten-2026-11-15 $5.00 → $-5.40 at 16.5¢; aec-nfl-pit-cin-2026-11-15 $5.00 → $-5.31 at 34.5¢; aec-nfl-sf-dal-2026-11-15 $5.00 → $-5.31 at 36.0¢; aec-nfl-tb-det-2026-11-22 $5.00 → $-5.23 at 34.2¢
- **His sizing (scaled):** aec-nfl-tb-det-2026-11-22 $35.03 → $-36.63 at 34.2¢; aec-nfl-bal-car-2026-11-22 $2.98 → $-3.10 at 42.8¢; aec-nfl-ind-hou-2026-11-19 $0.01 → $-0.01 at 15.5¢; aec-nfl-pit-cin-2026-11-15 $0.00 → $-0.00 at 34.5¢; aec-nfl-sf-dal-2026-11-15 $0.00 → $-0.00 at 36.0¢

## NFL moneyline: his +10.5% vs your −23.7%

| Step | ROI | Change |
|---|---|---|
| His whole positions | 10.5% |  |
| His copied trades only (his size, his price) | 6.9% | -3.6 pts |
| Your stake sizes (his price) | -18.3% | -25.2 pts |
| Your entry prices | -18.1% | +0.2 pts |
| Your exits | -18.1% | +0.0 pts |
| Your fees = your result | -23.7% | -5.6 pts |

Per trade:

| Market | Won | Your stake | Your price | His copied fill price | His copied fill $ | His whole position $ | His buys | Your fees | Your P&L |
|---|---|---|---|---|---|---|---|---|---|
| jax-ten-2026-11-15 | no | $8.93 | 16.5¢ | 17.0¢ | $0 | $116,039 | 61 | $0.71 | $-9.64 |
| ind-hou-2026-11-19 | no | $8.76 | 15.5¢ | 16.0¢ | $32 | $216,007 | 177 | $0.70 | $-9.46 |
| pit-cin-2026-11-15 | no | $8.08 | 34.5¢ | 34.0¢ | $3 | $359,576 | 69 | $0.50 | $-8.58 |
| tb-det-2026-11-22 | no | $7.90 | 34.3¢ | 33.0¢ | $86,580 | $86,616 | 2 | $0.36 | $-8.26 |
| sf-dal-2026-11-15 | no | $7.68 | 36.0¢ | 36.0¢ | $2 | $1,348,818 | 1598 | $0.47 | $-8.15 |
| nyj-lac-2026-11-22 | yes | $6.99 | 39.5¢ | 39.0¢ | $6 | $361,201 | 72 | $0.29 | $10.41 |
| min-gb-2026-11-15 | yes | $6.63 | 42.5¢ | 43.0¢ | $3 | $555,214 | 214 | $0.36 | $8.62 |
| bal-car-2026-11-22 | no | $6.48 | 42.7¢ | 42.0¢ | $7,368 | $699,847 | 84 | $0.26 | $-6.74 |
| car-no-2026-11-15 | yes | $5.41 | 49.5¢ | 49.0¢ | $1,519 | $802,912 | 74 | $0.26 | $5.25 |
| sea-lv-2026-11-15 | yes | $4.58 | 52.7¢ | 54.0¢ | $2 | $677,374 | 24 | $0.21 | $3.90 |
| ne-det-2026-11-15 | yes | $3.19 | 57.5¢ | 58.0¢ | $70,867 | $459,323 | 55 | $0.13 | $2.22 |
| kc-atl-2026-11-15 | yes | $1.38 | 62.5¢ | 63.0¢ | $61,231 | $723,163 | 61 | $0.05 | $0.78 |
| buf-min-2026-11-09 | yes | $1.16 | 61.5¢ | 62.0¢ | $8 | $503,512 | 190 | $0.03 | $0.70 |
| min-sf-2026-11-22 | yes | $0.83 | 62.7¢ | 63.0¢ | $40,283 | $184,496 | 9 | $0.02 | $0.47 |

## Data flags

- asc-nfl-lar-ari-2026-11-15-neg-16pt5: bot exit 0.525 but exchange settled at 1
- asc-nfl-was-nyg-2026-11-12-pos-2pt5: bot recorded 0 shares; used exchange fill 12.56 sh @ 0.475, exit 0.165 (bot's recorded sale price)
- asc-nfl-was-nyg-2026-11-12-pos-1pt5: bot recorded 0 shares; used exchange fill 10.74 sh @ 0.5, exit 0.185 (bot's recorded sale price)
- asc-nfl-cin-was-2026-11-23-neg-6pt5: bot exit 0.433 but exchange settled at 0
- asc-nfl-cin-was-2026-11-23-neg-8pt5: bot exit 0.318 but exchange settled at 0
- 7 trades on Nov 22: the bot's recorded cost left out the buy fee (.57 total).
- Dashboard P&L for these 90 trades: −$117.46. Rebuilt from exchange records: −$132.74.
- His fees are not available (his activity shows no fee field; closed positions report zero). His results are before any fees.
- He never sold in these markets, only bought and redeemed, so his exit = settlement (exact).
- Flat and scaled stakes assume the same fill price at the larger size; order book depth at the time wasn't recorded.
- Flat $5 peaks at $85 open at once and his sizing at $78.90; your $70 exposure cap would have blocked some trades. Not modeled (trade selection kept fixed).
- A $2.16 taker fee rebate (Nov 23) is account-level and not allocated to trades.
- Trades under $1 use a fitted fee (8.63% × p × (1−p) per share) when scaled up, because the exchange rounds fees to the cent.
