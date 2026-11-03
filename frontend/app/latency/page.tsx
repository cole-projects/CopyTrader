"use client";

import { useEffect, useState } from "react";
import {
  getLiveLatencyStats,
  getRiskDecisions,
  getSkippedSignals,
  type LiveLatencyStats,
} from "@/lib/api";
import { Button, Card, Empty, Page, Stat } from "../components/ui";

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
  return `${Math.round(value)} ms`;
}

function statusLabel(status: string) {
  if (status === "SKIPPED") return "Skipped";
  if (status === "FILLED") return "Simulated fill";
  if (status === "READY_TO_SUBMIT") return "Ready";
  return status;
}

const reasonDescriptions: Record<string, string> = {
  SIGNAL_EXPIRED: "Source trade older than max age",
  PRICE_TOLERANCE: "US price moved more than the allowed difference",
  ORDER_MINIMUM_NOT_MET: "Stake too small for the market minimum",
  EXPOSURE_LIMIT: "Would go over the open exposure cap",
  POSITION_ALREADY_OPEN: "Already holding this market",
  NO_MARKET_MATCH: "No matching US market",
};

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
      <Page title="Latency Lab">
        <p className="text-sm text-gray-500">Loading…</p>
      </Page>
    );
  }

  const fullFill = stats?.live_full_fill;
  const liveSamples = fullFill?.sample_count ?? 0;
  const simulatedFills = decisions.filter((d) => d.status === "FILLED").length;
  const skippedCount = skipped?.total_skipped ?? decisions.filter((d) => d.status === "SKIPPED").length;
  const filteredDecisions = filterReason
    ? decisions.filter((d) => d.reason_code === filterReason)
    : decisions;

  return (
    <Page title="Latency Lab" subtitle="Live fill times and why copies were skipped">
      <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Median fill" value={formatMs(fullFill?.median_ms)} hint="Detection to confirmed fill" />
        <Stat label="Mean fill" value={formatMs(fullFill?.mean_ms)} />
        <Stat label="P95 fill" value={formatMs(fullFill?.p95_ms)} />
        <Stat label="Live fills" value={liveSamples} />
      </div>

      {liveSamples === 0 && (
        <Card>
          <Empty>No live fills yet. These times stay blank until a real order confirms.</Empty>
        </Card>
      )}

      <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Stat
          label="Avg source-to-fill gap"
          value={
            stats?.avg_source_to_fill_cents == null
              ? "—"
              : `${stats.avg_source_to_fill_cents.toFixed(2)}¢`
          }
          hint="Live fills only"
        />
        <Stat
          label="Stored checks"
          value={decisions.length}
          hint={`${simulatedFills} simulated, ${skippedCount} skipped`}
        />
      </div>

      {skipped && skipped.total_skipped > 0 && (
        <Card title="Skipped copies">
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {Object.entries(skipped.by_reason).map(([reason, count]) => (
              <button
                key={reason}
                type="button"
                onClick={() => setFilterReason(filterReason === reason ? null : reason)}
                className={`rounded-lg border px-4 py-3 text-left ${
                  filterReason === reason ? "border-gray-900 bg-gray-50" : "border-gray-200 hover:bg-gray-50"
                }`}
              >
                <p className="text-sm font-medium text-gray-900">{reason}</p>
                <p className="mt-1 text-lg font-semibold">{count}</p>
                <p className="mt-1 text-xs text-gray-500">{reasonDescriptions[reason] || "Unknown reason"}</p>
              </button>
            ))}
          </div>
        </Card>
      )}

      <Card
        title={filterReason ? `Checks: ${filterReason}` : "Stored checks"}
        description="Paper and skip records. They are not live fill times."
      >
        {filterReason && (
          <div className="mb-4">
            <Button variant="ghost" onClick={() => setFilterReason(null)}>
              Clear filter
            </Button>
          </div>
        )}
        {filteredDecisions.length === 0 ? (
          <Empty>No signals to display.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-100 text-left text-gray-500">
                  <th className="pb-3 pr-4 font-medium">Status</th>
                  <th className="pb-3 pr-4 font-medium">Reason</th>
                  <th className="pb-3 pr-4 font-medium">Outcome</th>
                  <th className="pb-3 pr-4 text-right font-medium">Source</th>
                  <th className="pb-3 font-medium">Checked</th>
                </tr>
              </thead>
              <tbody>
                {filteredDecisions.map((decision) => (
                  <tr key={decision.id} className="border-b border-gray-100 last:border-0">
                    <td className="py-3 pr-4 text-gray-900">{statusLabel(decision.status)}</td>
                    <td className="py-3 pr-4 text-gray-600">{decision.reason_code || "—"}</td>
                    <td className="py-3 pr-4 text-gray-900">{decision.outcome}</td>
                    <td className="py-3 pr-4 text-right tabular-nums">${decision.source_price.toFixed(4)}</td>
                    <td className="py-3 text-xs text-gray-500">
                      {decision.checked_at ? new Date(decision.checked_at).toLocaleString() : "—"}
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
