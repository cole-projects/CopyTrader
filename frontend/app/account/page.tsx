"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  getOpenPositions,
  getPortfolioSummary,
  getExposure,
  getBalance,
  getPendingOrders,
  getStrategySettings,
  closeAllPositions,
  pauseAutomation,
  resumeAutomation,
  emergencyStop,
  Position,
  PortfolioSummary,
  Exposure,
  StrategySettings,
} from "@/lib/api";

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
  pending_orders: any[];
}

export default function AccountPage() {
  const [positions, setPositions] = useState<Position[]>([]);
  const [closedPositions, setClosedPositions] = useState<Position[]>([]);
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
      const [pos, port, exp, bal, pend, sett] = await Promise.all([
        getOpenPositions().catch(() => []),
        getPortfolioSummary().catch(() => null),
        getExposure().catch(() => null),
        getBalance().catch(() => null),
        getPendingOrders().catch(() => null),
        getStrategySettings().catch(() => null),
      ]);

      setPositions(pos);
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
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <p className="text-gray-500">Loading...</p>
      </div>
    );
  }

  const liveTradingOn = balance?.live_trading === true;

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      <div className="mb-6 flex justify-between items-start">
        <div>
          <h1 className="text-3xl font-bold text-gray-900">Live Trading Account</h1>
          <p className="text-sm text-gray-600 mt-1">Monitor live Polymarket US trading positions</p>
        </div>
        <Link
          href="/settings?tab=live"
          className="text-sm text-blue-600 hover:text-blue-800 font-semibold px-3 py-2 rounded hover:bg-blue-50"
        >
          Trading Settings →
        </Link>
      </div>

      {error && (
        <div className="mb-6 bg-red-50 p-4 rounded-lg border border-red-200">
          <p className="text-red-800 font-medium">{error}</p>
        </div>
      )}

      {closeNotice && (
        <div className="mb-6 bg-amber-50 p-4 rounded-lg border border-amber-200 flex justify-between gap-4">
          <p className="text-amber-900 font-medium whitespace-pre-line">{closeNotice}</p>
          <button onClick={() => setCloseNotice(null)} className="text-amber-900 text-sm underline">
            Dismiss
          </button>
        </div>
      )}

      {liveTradingOn && (
        <div className="mb-6 bg-red-50 p-4 rounded-lg border-l-4 border-red-600">
          <p className="text-red-900 font-bold">⚠️ LIVE MODE - REAL MONEY</p>
          <p className="text-red-800 text-sm mt-2">
            You are trading with REAL funds on Polymarket US. All orders are live and will execute immediately.
            Please review your settings and risk parameters before trading.
          </p>
        </div>
      )}

      {/* Connection & Balance */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mb-8">
        <div className="bg-blue-50 rounded-lg shadow p-6 border-2 border-blue-200">
          <p className="text-sm font-bold text-gray-700">Polymarket US Connection</p>
          <p className={`text-2xl font-bold mt-2 ${balance?.connected ? "text-green-700" : "text-blue-700"}`}>
            {balance?.connected ? "Connected" : "Not Connected"}
          </p>
          <p className="text-xs text-gray-600 mt-1">
            {balance?.connected
              ? "Read-only. Live orders are still off."
              : balance?.connection_error || "Add a Polymarket US key ID and secret in .env"}
          </p>
        </div>
        <div className="bg-green-50 rounded-lg shadow p-6 border-2 border-green-200">
          <p className="text-sm font-bold text-gray-700">Balance</p>
          <p className="text-2xl font-bold text-green-700 mt-2">
            {balance?.connected && balance.balance != null
              ? `$${Number(balance.balance).toFixed(2)}`
              : "—"}
          </p>
          <p className="text-xs text-gray-600 mt-1">
            {balance?.connected && balance.available_funds != null
              ? `Buying power $${Number(balance.available_funds).toFixed(2)}`
              : "Polymarket US account"}
          </p>
        </div>
        <div className="bg-white rounded-lg shadow p-6">
          <p className="text-sm font-bold text-gray-700">Pending Orders</p>
          <p className="text-2xl font-bold text-gray-900 mt-2">
            {pendingOrders?.count || 0}
          </p>
        </div>
      </div>

      {/* Portfolio Metrics */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-6 mb-8">
        <div className="bg-white rounded-lg shadow p-6">
          <p className="text-sm text-gray-600">Open Positions</p>
          <p className="text-2xl font-bold text-gray-900">
            {portfolio?.open_positions || 0}
          </p>
        </div>
        <div className="bg-white rounded-lg shadow p-6">
          <p className="text-sm text-gray-600">Total P&L</p>
          <p
            className={`text-2xl font-bold ${
              (portfolio?.total_pnl || 0) >= 0 ? "text-green-600" : "text-red-600"
            }`}
          >
            ${(portfolio?.total_pnl || 0).toFixed(2)}
          </p>
          <p className="text-xs text-gray-500 mt-1">
            Realized: ${(portfolio?.realized_pnl || 0).toFixed(2)}
          </p>
        </div>
        <div className="bg-white rounded-lg shadow p-6">
          <p className="text-sm text-gray-600">Exposure</p>
          <p className="text-2xl font-bold text-gray-900">
            ${(exposure?.total_exposure || 0).toFixed(2)}
          </p>
          <p className="text-xs text-gray-500 mt-1">
            of ${(settings?.max_open_exposure_usd || 15).toFixed(2)} max
          </p>
        </div>
        <div className="bg-white rounded-lg shadow p-6">
          <p className="text-sm text-gray-600">Trades Executed</p>
          <p className="text-2xl font-bold text-gray-900">
            {portfolio?.total_trades_executed || 0}
          </p>
        </div>
      </div>

      {/* Control Buttons */}
      <div className="bg-white rounded-lg shadow p-6 mb-8">
        <h2 className="text-lg font-bold text-gray-900 mb-2">Controls</h2>
        <p className="text-sm text-gray-600 mb-4">
          {isAutomationPaused
            ? "Monitoring is stopped. New trades are not being watched."
            : "Monitoring is on. The worker is watching for new trades."}
        </p>
        <div className="flex gap-3 flex-wrap">
          {!isAutomationPaused ? (
            <button
              onClick={handlePauseAutomation}
              className="px-4 py-2 bg-yellow-600 text-white rounded-md hover:bg-yellow-700"
            >
              Stop monitoring
            </button>
          ) : (
            <button
              onClick={handleResumeAutomation}
              className="px-4 py-2 bg-green-600 text-white rounded-md hover:bg-green-700"
            >
              Resume monitoring
            </button>
          )}

          {!closeAllConfirm ? (
            <button
              onClick={() => setCloseAllConfirm(true)}
              className="px-4 py-2 bg-blue-600 text-white rounded-md hover:bg-blue-700"
            >
              ⏹ Close All Positions
            </button>
          ) : (
            <div className="flex gap-2">
              <button
                onClick={handleCloseAll}
                className="px-4 py-2 bg-red-600 text-white rounded-md hover:bg-red-700 font-semibold"
              >
                Confirm Close All
              </button>
              <button
                onClick={() => setCloseAllConfirm(false)}
                className="px-4 py-2 bg-gray-600 text-white rounded-md hover:bg-gray-700"
              >
                Cancel
              </button>
            </div>
          )}

          {!emergencyConfirm ? (
            <button
              onClick={() => setEmergencyConfirm(true)}
              className="px-4 py-2 bg-red-600 text-white rounded-md hover:bg-red-700 font-bold"
            >
              🚨 Emergency Stop
            </button>
          ) : (
            <div className="flex gap-2">
              <button
                onClick={handleEmergencyStop}
                className="px-4 py-2 bg-red-700 text-white rounded-md hover:bg-red-800 font-bold animate-pulse"
              >
                CONFIRM STOP
              </button>
              <button
                onClick={() => setEmergencyConfirm(false)}
                className="px-4 py-2 bg-gray-600 text-white rounded-md hover:bg-gray-700"
              >
                Cancel
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Open Positions */}
      <div className="bg-white rounded-lg shadow p-6 mb-8">
        <h2 className="text-xl font-bold text-gray-900 mb-4">Open Positions</h2>

        {positions.length === 0 ? (
          <p className="text-gray-600">No open positions.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-200">
                  <th className="text-left py-2 px-4 font-semibold text-gray-700">
                    Market
                  </th>
                  <th className="text-left py-2 px-4 font-semibold text-gray-700">
                    Side
                  </th>
                  <th className="text-right py-2 px-4 font-semibold text-gray-700">
                    Qty
                  </th>
                  <th className="text-right py-2 px-4 font-semibold text-gray-700">
                    Entry
                  </th>
                  <th className="text-right py-2 px-4 font-semibold text-gray-700">
                    Current
                  </th>
                  <th className="text-right py-2 px-4 font-semibold text-gray-700">
                    P&L
                  </th>
                </tr>
              </thead>
              <tbody>
                {positions.map((pos) => (
                  <tr
                    key={pos.id}
                    className="border-b border-gray-100 hover:bg-gray-50"
                  >
                    <td className="py-3 px-4">
                      <div>
                        <p className="font-medium text-gray-900">{pos.market}</p>
                        <p className="text-xs text-gray-500">{pos.outcome}</p>
                      </div>
                    </td>
                    <td className="py-3 px-4">
                      <span
                        className={`px-2 py-1 rounded text-xs font-medium ${
                          pos.side === "BUY"
                            ? "bg-green-100 text-green-900"
                            : "bg-red-100 text-red-900"
                        }`}
                      >
                        {pos.side}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-right">
                      {pos.quantity.toFixed(2)}
                    </td>
                    <td className="py-3 px-4 text-right">
                      ${pos.entry_price.toFixed(4)}
                    </td>
                    <td className="py-3 px-4 text-right">
                      ${pos.current_price?.toFixed(4) || "—"}
                    </td>
                    <td
                      className={`py-3 px-4 text-right font-semibold ${
                        pos.unrealized_pnl >= 0
                          ? "text-green-600"
                          : "text-red-600"
                      }`}
                    >
                      ${pos.unrealized_pnl.toFixed(2)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Trade History Placeholder */}
      <div className="bg-white rounded-lg shadow p-6">
        <h2 className="text-xl font-bold text-gray-900 mb-4">Trade History</h2>
        <p className="text-gray-600 text-sm">
          View closed positions under the "History" view or check individual position details for past trades.
        </p>
      </div>
    </div>
  );
}
