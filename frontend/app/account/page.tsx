"use client";

import { useEffect, useState } from "react";
import {
  getOpenPositions,
  getPortfolioSummary,
  getExposure,
  getBalance,
  getPendingOrders,
  getStrategySettings,
  getClosedPositions,
  closePosition,
  closeAllPositions,
  pauseAutomation,
  resumeAutomation,
  emergencyStop,
  getTrackedTraders,
  Position,
  ClosedPosition,
  PortfolioSummary,
  Exposure,
  StrategySettings,
  TrackedTrader,
} from "@/lib/api";
import Link from "next/link";
import { ClosedPositionsCard } from "../components/closed-positions";
import { OpenPositionsCard } from "../components/open-positions";
import { PnlCalendar } from "../components/pnl-calendar";
import { TraderReportCards } from "../components/trader-report";
import { inScoreboard } from "../lib/scoreboard";
import { Banner, Button, Card, Empty, Page, Stat, money, signedMoney, pnlClass } from "../components/ui";

interface Balance {
  balance: number | null;
  available_funds: number | null;
  mode: string;
  connected: boolean;
  keys_configured: boolean;
  live_trading: boolean;
  connection_error: string | null;
}

interface PendingOrders {
  count: number;
  pending_orders: unknown[];
}

/** Says where realized P&L comes from, with the bot's own figure beside it when they differ. */
function realizedHint(portfolio: PortfolioSummary | null) {
  if (!portfolio) return "";
  const realized = `Realized ${signedMoney(portfolio.realized_pnl)}`;
  const unrealized = `unrealized ${signedMoney(portfolio.unrealized_pnl)}`;
  const lots = portfolio.closed_positions;
  const confirmed = portfolio.realized_confirmed_lots ?? 0;
  if (!portfolio.realized_source || portfolio.realized_source === "bot") return `${realized} (bot record) · ${unrealized}`;
  const source = portfolio.realized_source === "polymarket" ? "per Polymarket" : `per Polymarket on ${confirmed} of ${lots} lots`;
  const recorded = portfolio.recorded_realized_pnl;
  const differs = recorded != null && Math.abs(recorded - portfolio.realized_pnl) >= 0.005;
  return `${realized} ${source}${differs ? ` (bot recorded ${signedMoney(recorded)})` : ""} · ${unrealized}`;
}

export default function AccountPage() {
  const [positions, setPositions] = useState<Position[]>([]);
  const [history, setHistory] = useState<ClosedPosition[]>([]);
  const [portfolio, setPortfolio] = useState<PortfolioSummary | null>(null);
  const [exposure, setExposure] = useState<Exposure | null>(null);
  const [balance, setBalance] = useState<Balance | null>(null);
  const [pendingOrders, setPendingOrders] = useState<PendingOrders | null>(null);
  const [settings, setSettings] = useState<StrategySettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [closeAllConfirm, setCloseAllConfirm] = useState(false);
  const [closeNotice, setCloseNotice] = useState<string | null>(null);
  const [okNotice, setOkNotice] = useState<string | null>(null);
  const [emergencyConfirm, setEmergencyConfirm] = useState(false);
  const [isAutomationPaused, setIsAutomationPaused] = useState(false);
  const [traders, setTraders] = useState<TrackedTrader[]>([]);

  const fetchData = async () => {
    try {
      const [pos, closed, port, exp, bal, pend, sett, traders] = await Promise.all([
        getOpenPositions().catch(() => []),
        getClosedPositions().catch(() => []),
        getPortfolioSummary().catch(() => null),
        getExposure().catch(() => null),
        getBalance().catch(() => null),
        getPendingOrders().catch(() => null),
        getStrategySettings().catch(() => null),
        getTrackedTraders().catch(() => []),
      ]);

      setPositions(pos);
      setHistory(closed.filter((row) => row.is_live !== false));
      setPortfolio(port);
      setExposure(exp);
      setBalance(bal);
      setPendingOrders(pend);
      setSettings(sett);
      if (sett) setIsAutomationPaused(Boolean(sett.automation_paused));
      setTraders(traders);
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
      const result = await closePosition(position.id, position.current_price);
      setOkNotice(
        `Closed ${position.title || position.market} for ${signedMoney(result.pnl)} P&L`
      );
      setError(null);
      await fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to close position");
    }
  };

  const handleCloseAll = async () => {
    try {
      const result = await closeAllPositions();
      setCloseAllConfirm(false);
      const problems = result.results
        .filter((r) => !String(r.status).startsWith("closed"))
        .map((r) => `${r.market}: ${r.error}`);
      setCloseNotice([result.message, ...problems].join("\n"));
      await fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to close all positions");
    }
  };

  const handlePauseAutomation = async () => {
    try {
      await pauseAutomation();
      setIsAutomationPaused(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to pause automation");
    }
  };

  const handleResumeAutomation = async () => {
    try {
      await resumeAutomation();
      setIsAutomationPaused(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to resume automation");
    }
  };

  const handleEmergencyStop = async () => {
    try {
      await emergencyStop();
      setEmergencyConfirm(false);
      setIsAutomationPaused(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to trigger emergency stop");
    }
  };

  if (loading) {
    return (
      <Page title="Account">
        <p className="text-sm text-gray-500">Loading…</p>
      </Page>
    );
  }

  const liveTradingOn = balance?.live_trading === true;

  return (
    <Page title="Account" subtitle="Your Polymarket US account, including trades placed there">
      {error && <Banner tone="bad">{error}</Banner>}
      {closeNotice && (
        <Banner tone="warn">
          <div className="flex items-start justify-between gap-4">
            <p className="whitespace-pre-line">{closeNotice}</p>
            <button onClick={() => setCloseNotice(null)} className="shrink-0 text-sm underline">
              Dismiss
            </button>
          </div>
        </Banner>
      )}
      {okNotice && <Banner tone="ok">{okNotice}</Banner>}
      {liveTradingOn && (
        <Banner tone="bad">Live trading is on. New copies spend real money.</Banner>
      )}

      <Card
        title="Watching"
        description="Live copies follow wallets added in Settings. Add or remove them there."
      >
        {traders.length === 0 ? (
          <Empty>
            No live wallet yet.{" "}
            <Link href="/settings?tab=live" className="underline">
              Add one in Settings
            </Link>
            .
          </Empty>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <ul className="space-y-1">
              {traders.map((trader) => (
                <li key={trader.wallet} className="break-all font-mono text-sm text-gray-800">
                  {trader.wallet}
                </li>
              ))}
            </ul>
            <Link href="/settings?tab=live" className="text-sm text-gray-600 underline">
              Change in Settings
            </Link>
          </div>
        )}
      </Card>

      <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-3">
        <Stat
          label="Connection"
          value={balance?.connected ? "Connected" : "Offline"}
          hint={
            balance?.connected
              ? liveTradingOn
                ? "Live orders are armed"
                : "Keys work. Live orders are off"
              : balance?.connection_error || "Add Polymarket US keys"
          }
        />
        <Stat
          label="Portfolio"
          value={balance?.connected ? money(balance.balance) : "—"}
          hint={
            balance?.connected && balance.available_funds != null
              ? `${money(balance.available_funds)} available`
              : "Polymarket US portfolio"
          }
        />
        <Stat label="Pending orders" value={pendingOrders?.count || 0} />
      </div>

      <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <Stat label="Open positions" value={portfolio?.open_positions || 0} />
        <Stat
          label="Total P&L"
          value={<span className={pnlClass(portfolio?.total_pnl)}>{signedMoney(portfolio?.total_pnl)}</span>}
          hint={realizedHint(portfolio)}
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
          value={money(exposure?.total_exposure)}
          hint={`of ${money(settings?.max_open_exposure_usd || 15)} max`}
        />
        <Stat label="Trades" value={portfolio?.total_trades_executed || 0} />
      </div>

      <Card
        title="Controls"
        description={
          isAutomationPaused
            ? "Monitoring is stopped. New trades are not being watched."
            : "Monitoring is on. The worker is watching for new trades."
        }
      >
        <div className="flex flex-wrap gap-2">
          {isAutomationPaused ? (
            <Button onClick={handleResumeAutomation}>Resume monitoring</Button>
          ) : (
            <Button variant="secondary" onClick={handlePauseAutomation}>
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
        </div>
      </Card>

      <OpenPositionsCard
        positions={positions}
        mode="live"
        description="Trades placed on Polymarket show up here. Prices refresh every 5 seconds. Close sells that market on Polymarket US."
        empty="No open positions."
        onClose={handleCloseOne}
      />

      <ClosedPositionsCard
        trades={history.filter((trade) => inScoreboard(trade.opened_at))}
        description="Live copies opened since the strategy start, the same lots as Total P&L. P&L is Polymarket's own figure once the hourly check confirms it; where the bot recorded something different, that is shown underneath. Tap a trade for details."
      />
      {/* Starts at the current strategy; earlier trades stay stored (Account: "Previous traders"). */}
      <PnlCalendar trades={history.filter((trade) => inScoreboard(trade.opened_at))} openPositions={positions} />
      <TraderReportCards />
    </Page>
  );
}
