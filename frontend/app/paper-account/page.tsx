"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  getPaperPositions,
  getPaperPortfolioSummary,
  getPaperBalance,
  setupPaperAccount,
  closePaperPosition,
  closeAllPaperPositions,
  resetPaperAccount,
  getStrategySettings,
  Position,
  PortfolioSummary,
  StrategySettings,
} from "@/lib/api";

interface PaperBalance {
  current_balance: number;
  initial_balance: number;
  available_funds: number;
  test_wallet: string;
  mode: string;
}

export default function PaperTradingPage() {
  const [positions, setPositions] = useState<Position[]>([]);
  const [portfolio, setPortfolio] = useState<PortfolioSummary | null>(null);
  const [balance, setBalance] = useState<PaperBalance | null>(null);
  const [settings, setSettings] = useState<StrategySettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [testWallet, setTestWallet] = useState("");
  const [initialBalance, setInitialBalance] = useState("10000");
  const [setupMode, setSetupMode] = useState(false);
  const [balanceEditMode, setBalanceEditMode] = useState(false);
  const [newBalance, setNewBalance] = useState("10000");



  const fetchData = async () => {
    try {
      const [pos, port, bal, sett] = await Promise.all([
        getPaperPositions().catch(() => []),
        getPaperPortfolioSummary().catch(() => null),
        getPaperBalance().catch(() => null),
        getStrategySettings().catch(() => null),
      ]);

      setPositions(pos);
      setPortfolio(port);
      setBalance(bal);
      if (sett) {
        setSettings(sett);
        setNewBalance(String(bal?.available_funds || 10000));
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

    // Refetch when page becomes visible (user returns from Settings)
    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        fetchData();
      }
    };
    document.addEventListener("visibilitychange", handleVisibilityChange);

    return () => {
      clearInterval(interval);
      document.removeEventListener("visibilitychange", handleVisibilityChange);
    };
  }, []);

  const handleSetupAccount = async () => {
    if (!testWallet) {
      setError("Please enter a test wallet address");
      return;
    }

    try {
      await setupPaperAccount(testWallet, parseFloat(initialBalance));
      setSetupMode(false);
      setSuccess("Paper account setup complete");
      setTimeout(() => setSuccess(null), 3000);
      await fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to setup account");
    }
  };

  const handleClosePosition = async (positionId: string, currentPrice: number) => {
    try {
      await closePaperPosition(positionId, currentPrice);
      setSuccess("Position closed");
      setTimeout(() => setSuccess(null), 3000);
      await fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to close position");
    }
  };

  const handleCloseAll = async () => {
    try {
      await closeAllPaperPositions();
      setSuccess("All positions closed");
      setTimeout(() => setSuccess(null), 3000);
      await fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to close all positions");
    }
  };

  const handleReset = async () => {
    if (
      !confirm(
        "Are you sure you want to reset the paper account? This will clear all positions and reset P&L."
      )
    ) {
      return;
    }

    try {
      await resetPaperAccount();
      setSuccess("Paper account reset");
      setTimeout(() => setSuccess(null), 3000);
      await fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reset account");
    }
  };

  const handleUpdateBalance = async () => {
    try {
      await setupPaperAccount(balance?.test_wallet || "test-trader", parseFloat(newBalance));
      setBalanceEditMode(false);
      setSuccess("Balance updated");
      setTimeout(() => setSuccess(null), 3000);
      await fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update balance");
    }
  };


  if (loading) {
    return (
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <p className="text-gray-500">Loading...</p>
      </div>
    );
  }

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      <div className="flex justify-between items-center mb-6">
        <h1 className="text-3xl font-bold text-gray-900">🎓 Paper Trading Sandbox</h1>
        <div className="px-4 py-2 rounded-full text-sm font-bold bg-yellow-100 text-yellow-900">
          PRACTICE ENVIRONMENT
        </div>
      </div>

      {error && (
        <div className="mb-6 bg-red-50 p-4 rounded-lg border border-red-200">
          <p className="text-red-800 font-medium">{error}</p>
        </div>
      )}

      {success && (
        <div className="mb-6 bg-green-50 p-4 rounded-lg border border-green-200">
          <p className="text-green-800 font-medium">{success}</p>
        </div>
      )}

      {/* Setup Section */}
      {!setupMode && balance?.test_wallet === "Not set" ? (
        <div className="bg-yellow-50 rounded-lg shadow p-6 mb-8 border-2 border-yellow-200">
          <h2 className="text-xl font-bold text-yellow-900 mb-4">Setup Paper Trading Account</h2>
          <p className="text-yellow-800 mb-4">
            Enter a test wallet address and initial balance to start paper trading.
          </p>
          <button
            onClick={() => setSetupMode(true)}
            className="px-6 py-2 bg-yellow-600 text-white font-semibold rounded-md hover:bg-yellow-700"
          >
            Setup Account
          </button>
        </div>
      ) : setupMode ? (
        <div className="bg-white rounded-lg shadow p-6 mb-8 border-2 border-yellow-200">
          <h2 className="text-xl font-bold text-gray-900 mb-4">Setup Paper Account</h2>
          <div className="space-y-4">
            <div>
              <label className="block text-sm font-bold text-gray-900 mb-2">
                Test Wallet Address (Optional)
              </label>
              <input
                type="text"
                placeholder="0x... or any identifier"
                value={testWallet}
                onChange={(e) => setTestWallet(e.target.value)}
                className="w-full px-3 py-2 border border-gray-300 rounded-md text-gray-900"
              />
              <p className="text-xs text-gray-600 mt-1">For reference only - doesn't need to be real</p>
            </div>
            <div>
              <label className="block text-sm font-bold text-gray-900 mb-2">
                Initial Balance (USD)
              </label>
              <input
                type="number"
                min="100"
                max="100000"
                value={initialBalance}
                onChange={(e) => setInitialBalance(e.target.value)}
                className="w-full px-3 py-2 border border-gray-300 rounded-md text-gray-900"
              />
            </div>
            <div className="flex gap-2">
              <button
                onClick={handleSetupAccount}
                className="px-6 py-2 bg-green-600 text-white font-semibold rounded-md hover:bg-green-700"
              >
                Confirm Setup
              </button>
              <button
                onClick={() => setSetupMode(false)}
                className="px-6 py-2 bg-gray-400 text-white rounded-md hover:bg-gray-500"
              >
                Cancel
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {balance && balance.test_wallet !== "Not set" && (
        <>
          {/* Test Account & Balance */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mb-8">
            <div className="bg-yellow-50 rounded-lg shadow p-6 border-2 border-yellow-200">
              <p className="text-sm font-bold text-gray-700">Test Wallet</p>
              <p className="text-2xl font-bold text-yellow-900 mt-2">{balance.test_wallet}</p>
              <p className="text-xs text-gray-600 mt-1">Sandbox environment</p>
            </div>
            <div className="bg-blue-50 rounded-lg shadow p-6 border-2 border-blue-200">
              <p className="text-sm font-bold text-gray-700">Available Funds</p>
              <p className="text-2xl font-bold text-blue-900 mt-2">
                ${balance.available_funds.toFixed(2)}
              </p>
              <p className="text-xs text-gray-600 mt-1">
                {!balanceEditMode ? (
                  <button
                    onClick={() => setBalanceEditMode(true)}
                    className="text-blue-600 hover:text-blue-800 font-semibold"
                  >
                    Change Balance
                  </button>
                ) : (
                  "Edit mode"
                )}
              </p>
            </div>
            {balanceEditMode ? (
              <div className="bg-white rounded-lg shadow p-6 border-2 border-blue-200">
                <label className="block text-sm font-bold text-gray-900 mb-2">New Balance</label>
                <input
                  type="number"
                  min="100"
                  max="1000000"
                  value={newBalance}
                  onChange={(e) => setNewBalance(e.target.value)}
                  className="w-full px-3 py-2 border border-gray-300 rounded-md text-gray-900 mb-2"
                />
                <div className="flex gap-2">
                  <button
                    onClick={handleUpdateBalance}
                    className="flex-1 px-3 py-2 bg-green-600 text-white font-semibold rounded-md hover:bg-green-700 text-sm"
                  >
                    Confirm
                  </button>
                  <button
                    onClick={() => setBalanceEditMode(false)}
                    className="flex-1 px-3 py-2 bg-gray-400 text-white rounded-md hover:bg-gray-500 text-sm"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            ) : null}
          </div>

          {/* Portfolio Metrics */}
          <div className="grid grid-cols-1 md:grid-cols-4 gap-6 mb-8">
            <div className="bg-white rounded-lg shadow p-6">
              <p className="text-sm font-bold text-gray-700">Open Positions</p>
              <p className="text-2xl font-bold text-gray-900 mt-2">
                {portfolio?.open_positions || 0}
              </p>
            </div>
            <div className="bg-white rounded-lg shadow p-6">
              <p className="text-sm font-bold text-gray-700">Total P&L</p>
              <p
                className={`text-2xl font-bold mt-2 ${
                  (portfolio?.total_pnl || 0) >= 0 ? "text-green-600" : "text-red-600"
                }`}
              >
                ${(portfolio?.total_pnl || 0).toFixed(2)}
              </p>
              {portfolio?.realized_pnl !== undefined && (
                <p className="text-xs text-gray-600 mt-1">Realized: ${portfolio.realized_pnl.toFixed(2)}</p>
              )}
            </div>
            <div className="bg-white rounded-lg shadow p-6">
              <p className="text-sm font-bold text-gray-700">Trades Executed</p>
              <p className="text-2xl font-bold text-gray-900 mt-2">
                {portfolio?.total_trades_executed || 0}
              </p>
            </div>
            <div className="bg-white rounded-lg shadow p-6">
              <p className="text-sm font-bold text-gray-700">Closed Positions</p>
              <p className="text-2xl font-bold text-gray-900 mt-2">
                {portfolio?.closed_positions || 0}
              </p>
            </div>
          </div>

          {/* Controls */}
          <div className="bg-white rounded-lg shadow p-6 mb-8">
            <h2 className="text-lg font-bold text-gray-900 mb-4">Controls</h2>
            <div className="flex gap-3 flex-wrap">
              <button
                onClick={handleCloseAll}
                className="px-6 py-2 bg-blue-600 text-white font-semibold rounded-md hover:bg-blue-700"
              >
                ■ Close All Positions
              </button>
              <button
                onClick={handleReset}
                className="px-6 py-2 bg-gray-600 text-white font-semibold rounded-md hover:bg-gray-700"
              >
                ↻ Reset Account
              </button>
            </div>
          </div>

          {/* Positions Table */}
          <div className="bg-white rounded-lg shadow p-6 mb-8">
            <h2 className="text-lg font-bold text-gray-900 mb-4">Automated Positions</h2>
            {positions.length === 0 ? (
              <p className="text-gray-600">No open positions.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b-2 border-gray-300 bg-gray-50">
                      <th className="text-left py-3 px-4 font-bold text-gray-900">Market</th>
                      <th className="text-left py-3 px-4 font-bold text-gray-900">Side</th>
                      <th className="text-right py-3 px-4 font-bold text-gray-900">Qty</th>
                      <th className="text-right py-3 px-4 font-bold text-gray-900">Entry</th>
                      <th className="text-right py-3 px-4 font-bold text-gray-900">Current</th>
                      <th className="text-right py-3 px-4 font-bold text-gray-900">P&L</th>
                      <th className="text-left py-3 px-4 font-bold text-gray-900">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {positions.map((pos) => (
                      <tr key={pos.id} className="border-b border-gray-100 hover:bg-gray-50">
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
                        <td className="py-3 px-4 text-right">{pos.quantity.toFixed(2)}</td>
                        <td className="py-3 px-4 text-right">${pos.entry_price.toFixed(4)}</td>
                        <td className="py-3 px-4 text-right">
                          ${(pos.current_price || pos.entry_price).toFixed(4)}
                        </td>
                        <td
                          className={`py-3 px-4 text-right font-semibold ${
                            pos.unrealized_pnl >= 0 ? "text-green-600" : "text-red-600"
                          }`}
                        >
                          ${pos.unrealized_pnl.toFixed(2)}
                        </td>
                        <td className="py-3 px-4">
                          <input
                            type="number"
                            min="0.01"
                            step="0.01"
                            max="1"
                            defaultValue={pos.current_price?.toFixed(4)}
                            placeholder="Exit price"
                            onBlur={(e) => {
                              if (e.target.value) {
                                handleClosePosition(pos.id, parseFloat(e.target.value));
                              }
                            }}
                            className="w-20 px-2 py-1 border border-gray-300 rounded text-xs text-gray-900"
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Controls */}
          <div className="bg-white rounded-lg shadow p-6 mb-8">
            <h2 className="text-lg font-bold text-gray-900 mb-4">Controls</h2>
            <div className="flex gap-3 flex-wrap">
              <button
                onClick={handleCloseAll}
                className="px-6 py-2 bg-blue-600 text-white font-semibold rounded-md hover:bg-blue-700"
              >
                ■ Close All Positions
              </button>
              <button
                onClick={handleReset}
                className="px-6 py-2 bg-gray-600 text-white font-semibold rounded-md hover:bg-gray-700"
              >
                ↻ Reset Account
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
