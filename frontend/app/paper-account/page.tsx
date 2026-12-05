"use client";

import { useEffect, useState } from "react";
import {
  getPaperPositions,
  getPaperPortfolioSummary,
  getPaperBalance,
  getPaperClosedPositions,
  getPaperPrevious,
  getStrategySettings,
  setupPaperAccount,
  closePaperPosition,
  closeAllPaperPositions,
  resetPaperAccount,
  runPaperBacktest,
  pausePaperMonitoring,
  resumePaperMonitoring,
  paperEmergencyStop,
  Position,
  PortfolioSummary,
  ClosedPosition,
  PaperBacktestResult,
  PreviousStrategy,
  StrategySettings,
} from "@/lib/api";
import Link from "next/link";
import { WalletBar } from "../components/wallet-bar";
import { ClosedPositionsCard } from "../components/closed-positions";
import { OpenPositionsCard } from "../components/open-positions";
import { PnlCalendar } from "../components/pnl-calendar";
import { PreviousResults } from "../components/previous-results";
import { inScoreboard } from "../lib/scoreboard";
import { Banner, Button, Card, Empty, Page, Stat, money, signedMoney, pnlClass, when } from "../components/ui";

interface PaperBalance {
  current_balance: number;
  initial_balance: number;
  available_funds: number;
  test_wallet: string;
  mode: string;
}

const WALLET_RE = /^0x[a-fA-F0-9]{40}$/;

export default function PaperTradingPage() {
  const [positions, setPositions] = useState<Position[]>([]);
  const [history, setHistory] = useState<ClosedPosition[]>([]);
  const [portfolio, setPortfolio] = useState<PortfolioSummary | null>(null);
  const [balance, setBalance] = useState<PaperBalance | null>(null);
  const [settings, setSettings] = useState<StrategySettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [warning, setWarning] = useState<string | null>(null);
  const [balanceEditMode, setBalanceEditMode] = useState(false);
  const [newBalance, setNewBalance] = useState("10000");
  const [backtest, setBacktest] = useState<PaperBacktestResult | null>(null);
  const [previous, setPrevious] = useState<PreviousStrategy[]>([]);

  useEffect(() => {
    getPaperPrevious()
      .then(setPrevious)
      .catch(() => setPrevious([]));
  }, []);
  const [closeAllConfirm, setCloseAllConfirm] = useState(false);
  const [emergencyConfirm, setEmergencyConfirm] = useState(false);
  const [isPaperPaused, setIsPaperPaused] = useState(true);

  const paperWallet =
    balance?.test_wallet && WALLET_RE.test(balance.test_wallet) ? balance.test_wallet : "";

  const fetchData = async () => {
    try {
      const [pos, closed, port, bal, sett] = await Promise.all([
        getPaperPositions().catch(() => []),
        getPaperClosedPositions().catch(() => []),
        getPaperPortfolioSummary().catch(() => null),
        getPaperBalance().catch(() => null),
        getStrategySettings().catch(() => null),
      ]);

      setPositions(pos);
      setHistory(closed);
      setPortfolio(port);
      setBalance(bal);
      setSettings(sett);
      if (bal) setNewBalance(String(bal.available_funds ?? 10000));
      if (port?.paper_automation_paused != null) {
        setIsPaperPaused(Boolean(port.paper_automation_paused));
      } else if (sett?.paper_automation_paused != null) {
        setIsPaperPaused(Boolean(sett.paper_automation_paused));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load data");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
    const interval = setInterval(fetchData, 5000);
    return () => clearInterval(interval);
  }, []);

  const handleCloseOne = async (position: Position) => {
    try {
      const result = await closePaperPosition(position.id, position.current_price);
      setSuccess(`Closed ${position.title || position.market} for ${signedMoney(result.pnl)} P&L`);
      setError(null);
      await fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to close paper position");
    }
  };

  const handleCloseAll = async () => {
    try {
      const result = await closeAllPaperPositions();
      setCloseAllConfirm(false);
      setSuccess(`Closed ${result.closed} paper positions`);
      await fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to close all paper positions");
    }
  };

  const handlePause = async () => {
    try {
      await pausePaperMonitoring();
      setIsPaperPaused(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to pause paper monitoring");
    }
  };

  const handleResume = async () => {
    try {
      await resumePaperMonitoring();
      setIsPaperPaused(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to resume paper monitoring");
    }
  };

  const handleEmergencyStop = async () => {
    try {
      await paperEmergencyStop();
      setEmergencyConfirm(false);
      setIsPaperPaused(true);
      setSuccess("Paper copies stopped. Existing paper positions stay open.");
      await fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to stop paper copies");
    }
  };

  const handleReset = async () => {
    if (!confirm("Reset the paper account? This clears paper positions and P&L.")) return;
    try {
      await resetPaperAccount();
      setBacktest(null);
      setSuccess("Paper account reset");
      await fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reset paper account");
    }
  };

  const handleResetBacktest = async () => {
    setBacktest(null);
    setWarning(null);
    setSuccess("Backtest cleared. Paper monitoring positions were not changed.");
  };

  const handleUpdateBalance = async () => {
    try {
      await setupPaperAccount(paperWallet || balance?.test_wallet || "paper", parseFloat(newBalance));
      setBalanceEditMode(false);
      setSuccess("Paper balance updated");
      await fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update paper balance");
    }
  };

  if (loading) {
    return (
      <Page title="Paper">
        <p className="text-sm text-gray-500">Loading…</p>
      </Page>
    );
  }

  const exposure = portfolio?.total_cost_open ?? 0;
  const maxExposure = portfolio?.max_open_exposure_usd ?? settings?.paper_max_open_exposure_usd ?? 50;

  return (
    <Page title="Paper" subtitle="Incoming paper copies use paper settings. The backtest uses its own knobs on Settings → Backtest and does not change live or paper.">
      {error && <Banner tone="bad">{error}</Banner>}
      {warning && <Banner tone="warn">{warning}</Banner>}
      {success && <Banner tone="ok">{success}</Banner>}

      <Card
        title="Monitoring"
        description="Incoming paper copies follow this wallet from Settings. Pause, close, and emergency stop below do not place live orders."
      >
        {paperWallet ? (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="break-all font-mono text-sm text-gray-800">{paperWallet}</p>
            <Link href="/settings?tab=paper" className="text-sm text-gray-600 underline">
              Change in Settings
            </Link>
          </div>
        ) : (
          <Empty>
            No paper wallet yet.{" "}
            <Link href="/settings?tab=paper" className="underline">
              Add one in Settings
            </Link>{" "}
            to monitor incoming trades.
          </Empty>
        )}
      </Card>

      <WalletBar
        title="Backtest a wallet"
        description="Replay the last 50 unique closed NBA/NFL moneylines and spreads with backtest Kelly size, backtest max open, first US ask in the window, and US match. Overlapping games you could not have held are skipped. This does not change live or paper positions."
        current={paperWallet || null}
        secondaryLabel="Backtest"
        secondaryBusyLabel="Replaying…"
        resetLabel="Reset backtest"
        onSecondary={async (wallet) => {
          const result = await runPaperBacktest(wallet);
          setBacktest(result);
          const candidates = result.candidates ?? result.scan?.closed_unique ?? result.unique_trades ?? result.copied;
          const copied = result.copied ?? result.unique_trades ?? 0;
          const exposureSkips = result.skip_reasons?.max_exposure ?? 0;
          if (candidates === 0) {
            setSuccess(null);
            const reason = result.empty_reason;
            setWarning(
              reason === "no_sports"
                ? "Backtest ran. This wallet has no NBA/NFL moneyline or spread trades in the public history we loaded. Politics/IPO are not copied."
                : "Backtest ran. NBA/NFL trades were found, but none are fully closed yet (sold, redeemed, or resolved at 0/1)."
            );
            return;
          }
          const pnl = result.total_pnl ?? result.realized_pnl;
          const timeoutSkips = result.skip_reasons?.price_timeout ?? 0;
          const matchSkips = result.skip_reasons?.no_market_match ?? 0;
          const sizeLabel =
            (result.sizing_mode ?? "kelly") === "kelly"
              ? `backtest Kelly${result.stake_usd ? ` ${money(result.stake_usd)}` : ""}`
              : `backtest ${money(result.stake_usd)}`;
          const copiedLine = `Copied ${copied} of ${candidates} at ${sizeLabel} / ${money(result.max_exposure_usd)} max open, ${result.max_price_difference_cents ?? 5}¢ / ${result.max_signal_age_seconds ?? 180}s: ${signedMoney(pnl)} P&L.`;
          const extra = [
            exposureSkips > 0 ? `${exposureSkips} skipped because too many were already open` : "",
            timeoutSkips > 0 ? `${timeoutSkips} never came back within the price window` : "",
            matchSkips > 0 ? `${matchSkips} had no identical US market` : "",
          ]
            .filter(Boolean)
            .join(". ");
          const exposureLine = extra ? ` ${extra}.` : "";
          if (candidates < 50) {
            setSuccess(null);
            setWarning(`Only ${candidates} unique closed NBA/NFL trades in this wallet's history (target 50). ${copiedLine}${exposureLine}`);
            return;
          }
          setWarning(null);
          setSuccess(`Last 50 unique closed NBA/NFL trades. ${copiedLine}${exposureLine}`);
        }}
        onReset={handleResetBacktest}
      />

      {backtest && (
        <Card
          title="Last backtest"
          description={`Last ${backtest.candidates ?? backtest.scan?.closed_unique ?? 50} unique closed NBA/NFL trades, replayed with backtest size, max open, US match, and the US ask in the price window.`}
          action={
            <Button variant="ghost" onClick={() => void handleResetBacktest()}>
              Reset backtest
            </Button>
          }
        >
          <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div>
              <p className="text-xs text-gray-500">Total P&L</p>
              <p className={`text-lg font-semibold tabular-nums ${pnlClass(backtest.total_pnl ?? backtest.realized_pnl)}`}>
                {signedMoney(backtest.total_pnl ?? backtest.realized_pnl)}
              </p>
            </div>
            <div>
              <p className="text-xs text-gray-500">Realized</p>
              <p className={`text-lg font-semibold tabular-nums ${pnlClass(backtest.realized_pnl)}`}>
                {signedMoney(backtest.realized_pnl)}
              </p>
            </div>
            <div>
              <p className="text-xs text-gray-500">Copied</p>
              <p className="text-lg font-semibold tabular-nums">
                {backtest.copied} / {backtest.candidates ?? backtest.scan?.closed_unique ?? backtest.unique_trades ?? backtest.copied}
              </p>
            </div>
            <div>
              <p className="text-xs text-gray-500">Skipped (full)</p>
              <p className="text-lg font-semibold tabular-nums">{backtest.skip_reasons?.max_exposure ?? 0}</p>
            </div>
          </div>
          <p className="mb-3 text-sm text-gray-500">
            {backtest.copied} copied of {backtest.candidates ?? backtest.unique_trades ?? backtest.copied} unique closed trades at {(backtest.sizing_mode ?? "kelly") === "kelly" ? "backtest Kelly" : "backtest"} {money(backtest.stake_usd)} / {money(backtest.max_exposure_usd)} max open
            {backtest.max_price_difference_cents != null
              ? ` · ${backtest.max_price_difference_cents}¢ / ${backtest.max_signal_age_seconds ?? 120}s`
              : ""}
            {backtest.skip_reasons?.price_timeout
              ? ` · ${backtest.skip_reasons.price_timeout} price timeouts`
              : ""}
            {backtest.skip_reasons?.no_market_match
              ? ` · ${backtest.skip_reasons.no_market_match} no US match`
              : ""}
          </p>
          <div className="max-h-[36rem] overflow-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-100 text-left text-gray-500">
                  <th className="pb-3 pr-4 font-medium">Market</th>
                  <th className="pb-3 pr-4 text-right font-medium">Spent</th>
                  <th className="pb-3 pr-4 text-right font-medium">Entry</th>
                  <th className="pb-3 pr-4 text-right font-medium">Exit</th>
                  <th className="pb-3 text-right font-medium">P&L</th>
                </tr>
              </thead>
              <tbody>
                {(backtest.trade_log || backtest.recent_trades || []).map((row, index) => {
                  const mark = row.exit_price ?? row.current_price ?? row.price;
                  return (
                    <tr key={`${row.title}-${row.at}-${index}`} className="border-b border-gray-100 last:border-0">
                      <td className="py-3 pr-4">
                        <p className="font-medium text-gray-900">{row.title}</p>
                        <p className="text-xs text-gray-500">
                          {row.outcome}
                          {row.at ? ` · ${when(row.at)}` : ""}
                        </p>
                      </td>
                      <td className="py-3 pr-4 text-right tabular-nums">{money(row.spent)}</td>
                      <td className="py-3 pr-4 text-right tabular-nums">{money(row.entry_price ?? row.price, 4)}</td>
                      <td className="py-3 pr-4 text-right tabular-nums">{money(mark, 4)}</td>
                      <td className={`py-3 text-right tabular-nums font-medium ${pnlClass(row.pnl)}`}>
                        {signedMoney(row.pnl)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-3">
        <Stat
          label="Connection"
          value="Paper"
          hint="Simulated fills. No Polymarket US orders."
        />
        <div className="rounded-xl border border-gray-200 bg-white p-5">
          {balanceEditMode ? (
            <>
              <p className="text-sm text-gray-500">Paper funds</p>
              <input
                type="number"
                min="100"
                max="1000000"
                value={newBalance}
                onChange={(e) => setNewBalance(e.target.value)}
                className="mt-2 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm outline-none focus:border-gray-900"
              />
              <div className="mt-3 flex gap-2">
                <Button onClick={handleUpdateBalance}>Save</Button>
                <Button variant="ghost" onClick={() => setBalanceEditMode(false)}>
                  Cancel
                </Button>
              </div>
            </>
          ) : (
            <>
              <p className="text-sm text-gray-500">Balance</p>
              <p className="mt-2 text-2xl font-semibold tracking-tight">{money(balance?.available_funds)}</p>
              <button onClick={() => setBalanceEditMode(true)} className="mt-1 text-xs text-gray-500 underline">
                Change paper funds
              </button>
            </>
          )}
        </div>
        <Stat label="Pending orders" value={portfolio?.pending_orders || 0} />
      </div>

      <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <Stat label="Open positions" value={portfolio?.open_positions || 0} />
        <Stat
          label="Total P&L"
          value={<span className={pnlClass(portfolio?.total_pnl)}>{signedMoney(portfolio?.total_pnl)}</span>}
          hint={`Unrealized ${money(portfolio?.unrealized_pnl)} · realized ${money(portfolio?.realized_pnl)}`}
        />
        <Stat
          label="Win rate"
          value={portfolio?.closed_positions ? `${portfolio.win_rate_pct}%` : "—"}
          hint={
            portfolio?.closed_positions
              ? `${portfolio.winning_trades ?? 0} of ${portfolio.closed_positions} closed`
              : "Closed trades only"
          }
        />
        <Stat
          label="Exposure"
          value={money(exposure)}
          hint={`of ${money(maxExposure)} max`}
        />
        <Stat
          label="Trades"
          value={portfolio?.total_trades_executed || 0}
          hint={`${portfolio?.closed_positions || 0} closed`}
        />
      </div>

      <Card
        title="Controls"
        description={
          isPaperPaused
            ? "Paper monitoring is stopped. New simulated copies are not being watched."
            : "Paper monitoring is on. New NBA/NFL copies from this wallet use simulated money, not live orders."
        }
      >
        <div className="flex flex-wrap gap-2">
          {isPaperPaused ? (
            <Button onClick={handleResume}>Resume monitoring</Button>
          ) : (
            <Button variant="secondary" onClick={handlePause}>
              Stop monitoring
            </Button>
          )}

          {closeAllConfirm ? (
            <>
              <Button variant="danger" onClick={handleCloseAll}>
                Confirm close all
              </Button>
              <Button variant="ghost" onClick={() => setCloseAllConfirm(false)}>
                Cancel
              </Button>
            </>
          ) : (
            <Button variant="secondary" onClick={() => setCloseAllConfirm(true)}>
              Close all positions
            </Button>
          )}

          {emergencyConfirm ? (
            <>
              <Button variant="danger" onClick={handleEmergencyStop}>
                Confirm stop
              </Button>
              <Button variant="ghost" onClick={() => setEmergencyConfirm(false)}>
                Cancel
              </Button>
            </>
          ) : (
            <Button variant="danger" onClick={() => setEmergencyConfirm(true)}>
              Emergency stop
            </Button>
          )}

          <Button variant="ghost" onClick={handleReset}>
            Reset account
          </Button>
        </div>
      </Card>

      <OpenPositionsCard
        positions={positions}
        mode="paper"
        description="Current is the live Polymarket price. Close uses that mark. If the market already resolved, the lot is closed at 0 or 1."
        empty="No open paper positions. Resume monitoring and wait for a new NBA/NFL trade from the Settings wallet. Backtest is separate and does not open these lots."
        onClose={handleCloseOne}
      />

      <ClosedPositionsCard
        trades={history.filter((trade) => inScoreboard(trade.closed_at || trade.opened_at))}
        empty="No closed paper trades yet. Simulated copies close when that wallet sells or the game resolves."
      />
      {/* Starts at the current strategy; earlier trades stay stored (Account: "Previous traders"). */}
      <PnlCalendar trades={history.filter((trade) => inScoreboard(trade.closed_at || trade.opened_at))} openPositions={positions} />
      {previous.length > 0 && (
        <Card
          title="Previous traders"
          description="Paper results from wallets copied before the current one. Their trades stay stored; they just no longer count in the figures above. Paper funds carry on."
        >
          <details className="rounded-xl border border-gray-200 p-4">
            <summary className="cursor-pointer text-sm font-medium text-gray-700">
              {previous.map((p) => p.name).join(", ")}
            </summary>
            <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
              {previous.map((p) => (
                <PreviousResults key={p.name} s={p} kind="paper" />
              ))}
            </div>
          </details>
        </Card>
      )}
    </Page>
  );
}
