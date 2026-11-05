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
  closeAllPositions,
  pauseAutomation,
  resumeAutomation,
  emergencyStop,
  Position,
  ClosedPosition,
  PortfolioSummary,
  Exposure,
  StrategySettings,
} from "@/lib/api";
import { Banner, Button, Card, Empty, Page, Stat, money, signedMoney, pnlClass, when } from "../components/ui";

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
  const [emergencyConfirm, setEmergencyConfirm] = useState(false);
  const [isAutomationPaused, setIsAutomationPaused] = useState(false);

  const fetchData = async () => {
    try {
      const [pos, closed, port, exp, bal, pend, sett] = await Promise.all([
        getOpenPositions().catch(() => []),
        getClosedPositions().catch(() => []),
        getPortfolioSummary().catch(() => null),
        getExposure().catch(() => null),
        getBalance().catch(() => null),
        getPendingOrders().catch(() => null),
        getStrategySettings().catch(() => null),
      ]);

      setPositions(pos);
      setHistory(closed.filter((row) => row.is_live !== false));
      setPortfolio(port);
      setExposure(exp);
      setBalance(bal);
      setPendingOrders(pend);
      setSettings(sett);
      if (sett) setIsAutomationPaused(Boolean(sett.automation_paused));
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
    <Page title="Account" subtitle="Positions copied onto Polymarket US">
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
      {liveTradingOn && (
        <Banner tone="bad">Live trading is on. New copies spend real money.</Banner>
      )}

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
          label="Balance"
          value={balance?.connected ? money(balance.balance) : "—"}
          hint={
            balance?.connected && balance.available_funds != null
              ? `${money(balance.available_funds)} cash`
              : "Polymarket US cash"
          }
        />
        <Stat label="Pending orders" value={pendingOrders?.count || 0} />
      </div>

      <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Open positions" value={portfolio?.open_positions || 0} />
        <Stat
          label="Total P&L"
          value={<span className={pnlClass(portfolio?.total_pnl)}>{signedMoney(portfolio?.total_pnl)}</span>}
          hint={`Unrealized ${money(portfolio?.unrealized_pnl)} · realized ${money(portfolio?.realized_pnl)}`}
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

      <Card title="Open positions" description="Prices refresh every 5 seconds from Polymarket US.">
        {positions.length === 0 ? (
          <Empty>No open positions.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-100 text-left text-gray-500">
                  <th className="pb-3 pr-4 font-medium">Market</th>
                  <th className="pb-3 pr-4 font-medium">Side</th>
                  <th className="pb-3 pr-4 text-right font-medium">Qty</th>
                  <th className="pb-3 pr-4 text-right font-medium">Entry</th>
                  <th className="pb-3 pr-4 text-right font-medium">Current</th>
                  <th className="pb-3 text-right font-medium">P&L</th>
                </tr>
              </thead>
              <tbody>
                {positions.map((pos) => (
                  <tr key={pos.id} className="border-b border-gray-100 last:border-0">
                    <td className="py-3 pr-4">
                      <p className="font-medium text-gray-900">{pos.title || pos.market}</p>
                      <p className="text-xs text-gray-500">{pos.outcome}</p>
                    </td>
                    <td className="py-3 pr-4 text-gray-700">{pos.side}</td>
                    <td className="py-3 pr-4 text-right tabular-nums">{pos.quantity.toFixed(2)}</td>
                    <td className="py-3 pr-4 text-right tabular-nums">{money(pos.entry_price, 4)}</td>
                    <td className="py-3 pr-4 text-right tabular-nums">{money(pos.current_price, 4)}</td>
                    <td className={`py-3 text-right tabular-nums font-medium ${pnlClass(pos.unrealized_pnl)}`}>
                      {signedMoney(pos.unrealized_pnl)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card
        title="Closed positions"
        description="Settled games and copies you sold. Green is a win, red is a loss."
      >
        {history.length === 0 ? (
          <Empty>No closed trades yet.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-100 text-left text-gray-500">
                  <th className="pb-3 pr-4 font-medium">Market</th>
                  <th className="pb-3 pr-4 font-medium">Closed</th>
                  <th className="pb-3 pr-4 text-right font-medium">Qty</th>
                  <th className="pb-3 pr-4 text-right font-medium">Entry</th>
                  <th className="pb-3 pr-4 text-right font-medium">Exit</th>
                  <th className="pb-3 text-right font-medium">P&L</th>
                </tr>
              </thead>
              <tbody>
                {history.map((trade) => (
                  <tr key={trade.id} className="border-b border-gray-100 last:border-0">
                    <td className="py-3 pr-4">
                      <p className="font-medium text-gray-900">{trade.market}</p>
                      <p className="text-xs text-gray-500">{trade.outcome}</p>
                    </td>
                    <td className="py-3 pr-4 text-gray-700">{when(trade.closed_at)}</td>
                    <td className="py-3 pr-4 text-right tabular-nums">
                      {(trade.quantity || 0).toFixed(2)}
                    </td>
                    <td className="py-3 pr-4 text-right tabular-nums">{money(trade.entry_price, 4)}</td>
                    <td className="py-3 pr-4 text-right tabular-nums">{money(trade.exit_price, 4)}</td>
                    <td className={`py-3 text-right tabular-nums font-medium ${pnlClass(trade.pnl)}`}>
                      {signedMoney(trade.pnl)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </Page>
  );
}
