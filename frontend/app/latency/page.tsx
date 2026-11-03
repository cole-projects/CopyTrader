"use client";

import { useEffect, useState } from "react";
import {
  getLiveLatencyStats,
  getRiskDecisions,
  getSkippedSignals,
  type LiveLatencyStats,
} from "@/lib/api";

interface SkippedSignalsData {
  total_skipped: number;
  by_reason: Record<string, number>;
}

interface RiskDecision {
  id: string;
  status: string;
  reason_code: string | null;
  outcome: string;
  source_price: number;
  max_executable_price: number | null;
  checked_at: string | null;
  diagnostic_log: string | null;
}

function formatMs(value: number | null | undefined) {
  if (value == null) return "—";
  return `${Math.round(value)}ms`;
}

function statusPresentation(status: string) {
  if (status === "SKIPPED") {
    return { label: "Skipped", className: "bg-red-100 text-red-900" };
  }
  if (status === "FILLED") {
    return { label: "Simulated fill", className: "bg-gray-100 text-gray-800" };
  }
  if (status === "READY_TO_SUBMIT") {
    return { label: "Ready", className: "bg-green-100 text-green-900" };
  }
  return { label: status, className: "bg-gray-100 text-gray-800" };
}

export default function LatencyPage() {
  const [stats, setStats] = useState<LiveLatencyStats | null>(null);
  const [skipped, setSkipped] = useState<SkippedSignalsData | null>(null);
  const [decisions, setDecisions] = useState<RiskDecision[]>([]);
  const [loading, setLoading] = useState(true);
  const [filterReason, setFilterReason] = useState<string | null>(null);

  useEffect(() => {
    const fetchData = async () => {
      try {
        const [statsData, skippedData, decisionsData] = await Promise.all([
          getLiveLatencyStats().catch(() => null),
          getSkippedSignals().catch(() => null),
          getRiskDecisions().catch(() => null),
        ]);

        if (statsData) setStats(statsData);
        if (skippedData) setSkipped(skippedData);
        if (decisionsData) setDecisions(decisionsData);
      } catch (err) {
        console.error("Failed to load data:", err);
      } finally {
        setLoading(false);
      }
    };

    fetchData();
    const interval = setInterval(fetchData, 10000);
    return () => clearInterval(interval);
  }, []);

  if (loading) {
    return (
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <p className="text-gray-500">Loading...</p>
      </div>
    );
  }

  const reasonColors: Record<string, string> = {
    SIGNAL_EXPIRED: "bg-orange-100 text-orange-900",
    PRICE_TOLERANCE: "bg-yellow-100 text-yellow-900",
    ORDER_MINIMUM_NOT_MET: "bg-red-100 text-red-900",
    EXPOSURE_LIMIT: "bg-purple-100 text-purple-900",
    POSITION_ALREADY_OPEN: "bg-pink-100 text-pink-900",
    NO_MARKET_MATCH: "bg-gray-100 text-gray-900",
  };

  const reasonDescriptions: Record<string, string> = {
    SIGNAL_EXPIRED: "Source trade older than max age (default 120s)",
    PRICE_TOLERANCE: "US price divergence exceeded max tolerance (default 2¢)",
    ORDER_MINIMUM_NOT_MET: "Trade stake too small for market minimum",
    EXPOSURE_LIMIT: "Would exceed global exposure cap (default $15)",
    POSITION_ALREADY_OPEN: "Duplicate position already exists",
    NO_MARKET_MATCH: "No verified US market equivalent found",
  };

  const fullFill = stats?.live_full_fill;
  const liveSamples = fullFill?.sample_count ?? 0;
  const simulatedFills = decisions.filter((d) => d.status === "FILLED").length;
  const skippedCount = skipped?.total_skipped ?? decisions.filter((d) => d.status === "SKIPPED").length;

  const filteredDecisions = filterReason
    ? decisions.filter((d) => d.reason_code === filterReason)
    : decisions;

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      <div className="flex justify-between items-center mb-6">
        <h1 className="text-3xl font-bold text-gray-900">Latency Lab</h1>
      </div>

      <div className="bg-white rounded-lg shadow p-6 mb-8">
        <h2 className="text-xl font-bold text-gray-900 mb-2">Live execution latency</h2>
        <p className="text-sm text-gray-600 mb-6">
          Detection to confirmed fill, for real-money orders only. Paper checks and skipped signals stay out of these numbers.
        </p>
        {liveSamples === 0 ? (
          <div className="rounded-lg border border-dashed border-gray-300 bg-gray-50 p-6">
            <p className="text-lg font-semibold text-gray-900">No confirmed live fills</p>
            <p className="text-sm text-gray-600 mt-2 max-w-3xl">
              Polymarket US is not connected, and live trading is off. There is nothing here to time yet.
              Tracking a public wallet does not produce a live latency sample, and a simulated fill is not treated as one.
            </p>
          </div>
        ) : null}
        <div className="grid grid-cols-1 md:grid-cols-4 gap-6 mt-6">
          <div className="bg-gradient-to-br from-blue-50 to-blue-100 rounded-lg p-6">
            <p className="text-sm text-blue-700">Median latency</p>
            <p className="text-2xl font-bold text-blue-900 mt-2">{formatMs(fullFill?.median_ms)}</p>
            <p className="text-xs text-blue-600 mt-1">Full fill</p>
          </div>
          <div className="bg-gradient-to-br from-green-50 to-green-100 rounded-lg p-6">
            <p className="text-sm text-green-700">Mean latency</p>
            <p className="text-2xl font-bold text-green-900 mt-2">{formatMs(fullFill?.mean_ms)}</p>
            <p className="text-xs text-green-600 mt-1">Full fill</p>
          </div>
          <div className="bg-gradient-to-br from-purple-50 to-purple-100 rounded-lg p-6">
            <p className="text-sm text-purple-700">P95 latency</p>
            <p className="text-2xl font-bold text-purple-900 mt-2">{formatMs(fullFill?.p95_ms)}</p>
            <p className="text-xs text-purple-600 mt-1">Full fill</p>
          </div>
          <div className="bg-gradient-to-br from-orange-50 to-orange-100 rounded-lg p-6">
            <p className="text-sm text-orange-700">Live fills</p>
            <p className="text-2xl font-bold text-orange-900 mt-2">{liveSamples}</p>
            <p className="text-xs text-orange-600 mt-1">Confirmed real-money fills</p>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mb-8">
        <div className="bg-white rounded-lg shadow p-6">
          <p className="text-sm text-gray-600">Live copy success</p>
          <p className="text-3xl font-bold text-gray-900 mt-2">—</p>
          <p className="text-xs text-gray-500 mt-1">No live orders have been sent</p>
        </div>
        <div className="bg-white rounded-lg shadow p-6">
          <p className="text-sm text-gray-600">Avg source-to-fill difference</p>
          <p className="text-2xl font-bold text-gray-900 mt-2">
            {stats?.avg_source_to_fill_cents == null
              ? "—"
              : `${stats.avg_source_to_fill_cents.toFixed(2)}¢`}
          </p>
          <p className="text-xs text-gray-500 mt-1">Live fills only</p>
        </div>
        <div className="bg-white rounded-lg shadow p-6">
          <p className="text-sm text-gray-600">Stored signal records</p>
          <p className="text-2xl font-bold text-gray-900 mt-2">{decisions.length}</p>
          <p className="text-xs text-gray-500 mt-1">
            {simulatedFills} simulated, {skippedCount} skipped
          </p>
        </div>
      </div>

      {skipped && skipped.total_skipped > 0 && (
        <div className="bg-white rounded-lg shadow p-6 mb-8">
          <h2 className="text-xl font-bold text-gray-900 mb-4">Missed trades by reason</h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {Object.entries(skipped.by_reason).map(([reason, count]) => (
              <div
                key={reason}
                className={`p-4 rounded-lg cursor-pointer transition-all ${
                  filterReason === reason
                    ? reasonColors[reason] + " ring-2 ring-offset-2"
                    : reasonColors[reason] || "bg-gray-100 text-gray-900"
                }`}
                onClick={() => setFilterReason(filterReason === reason ? null : reason)}
              >
                <p className="font-semibold">{reason}</p>
                <p className="text-lg font-bold mt-1">{count} missed</p>
                <p className="text-xs opacity-75 mt-2">
                  {reasonDescriptions[reason] || "Unknown reason"}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="bg-white rounded-lg shadow p-6 mb-8">
        <div className="flex justify-between items-center mb-2">
          <h2 className="text-xl font-bold text-gray-900">
            {filterReason ? `Signals: ${filterReason}` : "Stored checks"}
          </h2>
          {filterReason && (
            <button
              onClick={() => setFilterReason(null)}
              className="text-sm text-blue-600 hover:text-blue-700"
            >
              Clear filter
            </button>
          )}
        </div>
        <p className="text-sm text-gray-600 mb-4">
          These rows are monitoring and paper-trading records. They are not live execution times, and they are not a forecast of how fast a real order would fill.
        </p>

        {filteredDecisions.length === 0 ? (
          <p className="text-gray-600">No signals to display.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-200">
                  <th className="text-left py-2 px-4 font-semibold text-gray-700">Status</th>
                  <th className="text-left py-2 px-4 font-semibold text-gray-700">Reason</th>
                  <th className="text-left py-2 px-4 font-semibold text-gray-700">Outcome</th>
                  <th className="text-right py-2 px-4 font-semibold text-gray-700">Source price</th>
                  <th className="text-left py-2 px-4 font-semibold text-gray-700">Checked at</th>
                </tr>
              </thead>
              <tbody>
                {filteredDecisions.map((decision) => {
                  const status = statusPresentation(decision.status);
                  return (
                    <tr key={decision.id} className="border-b border-gray-100 hover:bg-gray-50">
                      <td className="py-3 px-4">
                        <span className={`px-2 py-1 rounded text-xs font-medium ${status.className}`}>
                          {status.label}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-gray-700">{decision.reason_code || "—"}</td>
                      <td className="py-3 px-4 text-gray-900">{decision.outcome}</td>
                      <td className="py-3 px-4 text-right">${decision.source_price.toFixed(4)}</td>
                      <td className="py-3 px-4 text-xs text-gray-500">
                        {decision.checked_at
                          ? new Date(decision.checked_at).toLocaleString()
                          : "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="bg-blue-50 rounded-lg shadow p-6">
        <h2 className="text-lg font-bold text-blue-900 mb-2">What this page measures</h2>
        <ul className="text-sm text-blue-800 space-y-3">
          <li>
            <strong>Live latency:</strong> Time from when the worker first detects a source trade until the exchange confirms the fill. Acknowledgement alone does not count.
          </li>
          <li>
            <strong>Empty until a real fill:</strong> With no Polymarket US account, these stats stay blank on purpose.
          </li>
          <li>
            <strong>Stored checks:</strong> Skipped signals and simulated fills are listed separately so they can explain misses. They never enter the live latency averages.
          </li>
        </ul>
      </div>
    </div>
  );
}
