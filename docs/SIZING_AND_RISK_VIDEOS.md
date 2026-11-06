# Sizing and risk videos

Short list for running a small sports copy-trading model. Practical sizing and risk, not a full quant syllabus.

## Kelly / fractional Kelly

- **KELLY CRITERION | Ed Thorp | Optimal Position Sizing For Stock Trading** — *Financial Wisdom*. Sports-odds example first, then why full Kelly is too aggressive and fractional Kelly is what you actually use.
- **The Math Behind Optimal Bet Sizing | Kelly Criterion** — search that exact title. Why betting too big on a winning game still ruins you, and why half Kelly keeps most of the growth with smaller drawdowns.

## Correlation / Taleb

- **Why Correlation is Unreliable** — *Nassim Nicholas Taleb* (Greenwich Economic Forum, 2022). Historical correlation is a bad risk tool; things that looked independent move together under stress.
- **Taleb on Bloomberg Discussing the Importance of Hedging** — *Bloomberg / Taleb clips*. He’d rather be bad at timing and good at not blowing up; tail protection over prediction.
- **Fooled by Metrics (Correlation)** — *Nassim Nicholas Taleb*. Short version of why a correlation number in a sample does not mean the bets are actually diversified.

## López de Prado / overfitting

- **Dangers of Backtest Overfitting** — *Alex Bernal* (talk by Marcos López de Prado). A backtest can look great because you tried enough settings; the “best” last-50 result is often noise.
- **"Advances in Financial Machine Learning" Live Interview with Marcos López de Prado** — *Quantopian Book Conversations*. Purged CV, why normal train/test splits leak in finance, and why you cannot treat overlapping trades as independent trials.

## How this maps to copy trading

Kelly says don’t size off a round number. Taleb says five Jags lines are one bet. López de Prado says don’t trust a backtest that you tuned until it looked good.
