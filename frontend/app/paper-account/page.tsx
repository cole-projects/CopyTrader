"use client";

import { useEffect, useState } from "react";
import {
  getPaperPositions,
  getPaperPortfolioSummary,
  getPaperBalance,
  setupPaperAccount,
  closePaperPosition,
  closeAllPaperPositions,
  resetPaperAccount,
  Position,
  PortfolioSummary,
} from "@/lib/api";
import { Banner, Button, Card, Empty, Page, Stat, money, pnlClass } from "../components/ui";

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
      const [pos, port, bal] = await Promise.all([
        getPaperPositions().catch(() => []),
        getPaperPortfolioSummary().catch(() => null),
        getPaperBalance().catch(() => null),
      ]);

      setPositions(pos);
      setPortfolio(port);
      setBalance(bal);
      if (bal) setNewBalance(String(bal.available_funds || 10000));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load data");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
    const interval = setInterval(fetchData, 5000);
    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") fetchData();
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
    if (!confirm("Reset the paper account? This clears positions and P&L.")) return;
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
      <Page title="Paper">
        <p className="text-sm text-gray-500">Loading…</p>
      </Page>
    );
  }

  return (
    <Page title="Paper" subtitle="Simulated copies. This is not live money.">
      {error && <Banner tone="bad">{error}</Banner>}
      {success && <Banner tone="ok">{success}</Banner>}

      {!setupMode && balance?.test_wallet === "Not set" ? (
        <Card title="Set up a paper account" description="Use any label and a starting balance to track simulated fills.">
          <Button onClick={() => setSetupMode(true)}>Set up</Button>
        </Card>
      ) : setupMode ? (
        <Card title="Set up a paper account">
          <div className="space-y-4">
            <label className="block">
              <span className="mb-1.5 block text-sm font-medium text-gray-900">Label</span>
              <input
                type="text"
                placeholder="0x… or any name"
                value={testWallet}
                onChange={(e) => setTestWallet(e.target.value)}
                className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm text-gray-900 outline-none focus:border-gray-900"
              />
            </label>
            <label className="block">
              <span className="mb-1.5 block text-sm font-medium text-gray-900">Starting balance</span>
              <input
                type="number"
                min="100"
                max="100000"
                value={initialBalance}
                onChange={(e) => setInitialBalance(e.target.value)}
                className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm text-gray-900 outline-none focus:border-gray-900"
              />
            </label>
            <div className="flex gap-2">
              <Button onClick={handleSetupAccount}>Confirm</Button>
              <Button variant="ghost" onClick={() => setSetupMode(false)}>
                Cancel
              </Button>
            </div>
          </div>
        </Card>
      ) : null}

      {balance && balance.test_wallet !== "Not set" && (
        <>
          <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Stat label="Paper wallet" value={<span className="break-all text-lg">{balance.test_wallet}</span>} />
            <div className="rounded-xl border border-gray-200 bg-white p-5">
              {balanceEditMode ? (
                <>
                  <p className="text-sm text-gray-500">New balance</p>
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
                  <p className="text-sm text-gray-500">Paper funds</p>
                  <p className="mt-2 text-2xl font-semibold tracking-tight">{money(balance.available_funds)}</p>
                  <button
                    onClick={() => setBalanceEditMode(true)}
                    className="mt-2 text-sm text-gray-600 underline"
                  >
                    Change balance
                  </button>
                </>
              )}
            </div>
          </div>

          <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-3">
            <Stat label="Open positions" value={portfolio?.open_positions || 0} />
            <Stat
              label="Total P&L"
              value={<span className={pnlClass(portfolio?.total_pnl)}>{money(portfolio?.total_pnl)}</span>}
              hint={portfolio?.realized_pnl != null ? `Realized ${money(portfolio.realized_pnl)}` : undefined}
            />
            <Stat
              label="Trades"
              value={portfolio?.total_trades_executed || 0}
              hint={`${portfolio?.closed_positions || 0} closed`}
            />
          </div>

          <Card title="Controls">
            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" onClick={handleCloseAll}>
                Close all positions
              </Button>
              <Button variant="ghost" onClick={handleReset}>
                Reset account
              </Button>
            </div>
          </Card>

          <Card title="Open positions">
            {positions.length === 0 ? (
              <Empty>No open paper positions.</Empty>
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
                      <th className="pb-3 pr-4 text-right font-medium">P&L</th>
                      <th className="pb-3 font-medium">Close at</th>
                    </tr>
                  </thead>
                  <tbody>
                    {positions.map((pos) => (
                      <tr key={pos.id} className="border-b border-gray-100 last:border-0">
                        <td className="py-3 pr-4">
                          <p className="font-medium text-gray-900">{pos.market}</p>
                          <p className="text-xs text-gray-500">{pos.outcome}</p>
                        </td>
                        <td className="py-3 pr-4 text-gray-700">{pos.side}</td>
                        <td className="py-3 pr-4 text-right tabular-nums">{pos.quantity.toFixed(2)}</td>
                        <td className="py-3 pr-4 text-right tabular-nums">{money(pos.entry_price, 4)}</td>
                        <td className="py-3 pr-4 text-right tabular-nums">
                          {money(pos.current_price || pos.entry_price, 4)}
                        </td>
                        <td className={`py-3 pr-4 text-right tabular-nums font-medium ${pnlClass(pos.unrealized_pnl)}`}>
                          {money(pos.unrealized_pnl)}
                        </td>
                        <td className="py-3">
                          <input
                            type="number"
                            min="0.01"
                            step="0.01"
                            max="1"
                            defaultValue={pos.current_price?.toFixed(4)}
                            placeholder="Exit"
                            onBlur={(e) => {
                              if (e.target.value) handleClosePosition(pos.id, parseFloat(e.target.value));
                            }}
                            className="w-20 rounded-md border border-gray-300 px-2 py-1 text-xs outline-none focus:border-gray-900"
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}
    </Page>
  );
}
