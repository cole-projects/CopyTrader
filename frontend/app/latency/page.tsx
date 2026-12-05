"use client";

import { useEffect, useState } from "react";
import { getLiveLatencyStats, type LiveLatencyStats } from "@/lib/api";
import { Card, Empty, Page, Stat, when } from "../components/ui";

/** 1,480 ms -> "1.48 s"; under a second stays in ms. */
function secs(ms: number | null | undefined) {
  if (ms == null) return "—";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(ms < 10000 ? 2 : 1)} s`;
}

function price(p: number | null | undefined) {
  return p == null ? "—" : `${(p * 100).toFixed(1)}¢`;
}

function gap(c: number | null | undefined) {
  if (c == null) return "—";
  return `${c > 0 ? "+" : ""}${c.toFixed(1)}¢`;
}

export default function LatencyPage() {
  const [stats, setStats] = useState<LiveLatencyStats | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const load = () =>
      getLiveLatencyStats()
        .then(setStats)
        .catch(() => null)
        .finally(() => setLoading(false));
    load();
    const interval = setInterval(load, 10000);
    return () => clearInterval(interval);
  }, []);

  if (loading) {
    return (
      <Page title="Latency Lab">
        <p className="text-sm text-gray-500">Loading…</p>
      </Page>
    );
  }

  const ct = stats?.copy_times;
  const total = ct?.his_trade_to_fill;
  const fills = total?.sample_count ?? 0;
  const before = ct?.previous?.find((p) => p.sample_count > 0);

  return (
    <Page
      title="Latency Lab"
      subtitle="How long from the moment the trader you copy places a trade to the moment your live copy fills. Live fills since the current trader went live."
    >
      <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat
          label="His trade → your fill"
          value={secs(total?.median_ms)}
          hint={before ? `Median · before: ${secs(before.median_ms)} (${before.name})` : "Median"}
        />
        <Stat label="Average" value={secs(total?.mean_ms)} />
        <Stat label="Slowest 5%" value={secs(total?.p95_ms)} hint="95th percentile" />
        <Stat label="Live fills" value={fills} />
      </div>

      <Card
        title="Where the time goes"
        description="Each copy in three steps. Polymarket stamps his trade to the whole second, so the first step can read up to 1 s off."
      >
        {fills === 0 ? (
          <Empty>No live fills yet. These fill in after his next trade is copied.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-100 text-left text-gray-500">
                  <th className="pb-3 pr-4 font-medium">Step</th>
                  <th className="pb-3 pr-4 text-right font-medium">Median</th>
                  <th className="pb-3 text-right font-medium">Slowest 5%</th>
                </tr>
              </thead>
              <tbody>
                {(ct?.stages ?? []).map((s) => (
                  <tr key={s.key} className="border-b border-gray-100 last:border-0">
                    <td className="py-3 pr-4 text-gray-900">{s.label}</td>
                    <td className="py-3 pr-4 text-right tabular-nums">{secs(s.median_ms)}</td>
                    <td className="py-3 text-right tabular-nums">{secs(s.p95_ms)}</td>
                  </tr>
                ))}
                <tr className="font-medium">
                  <td className="py-3 pr-4 text-gray-900">Total: his trade → your fill</td>
                  <td className="py-3 pr-4 text-right tabular-nums">{secs(total?.median_ms)}</td>
                  <td className="py-3 text-right tabular-nums">{secs(total?.p95_ms)}</td>
                </tr>
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card title="Each live copy" description="Newest first. Gap is how much more you paid per share than he did (+ is worse).">
        {!ct?.recent?.length ? (
          <Empty>No live copies yet.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-100 text-left text-gray-500">
                  <th className="pb-3 pr-4 font-medium">His trade</th>
                  <th className="pb-3 pr-4 font-medium">Market</th>
                  <th className="pb-3 pr-4 text-right font-medium">Seen</th>
                  <th className="pb-3 pr-4 text-right font-medium">Order</th>
                  <th className="pb-3 pr-4 text-right font-medium">Fill</th>
                  <th className="pb-3 pr-4 text-right font-medium">Total</th>
                  <th className="pb-3 pr-4 text-right font-medium">His price</th>
                  <th className="pb-3 pr-4 text-right font-medium">Yours</th>
                  <th className="pb-3 text-right font-medium">Gap</th>
                </tr>
              </thead>
              <tbody>
                {ct.recent.map((r) => (
                  <tr key={r.id} className="border-b border-gray-100 last:border-0">
                    <td className="whitespace-nowrap py-3 pr-4 text-xs text-gray-500">{when(r.his_trade_at)}</td>
                    <td className="py-3 pr-4 text-gray-900">
                      {r.market ?? "—"}
                      {r.outcome ? <span className="text-gray-500"> · {r.outcome}</span> : null}
                    </td>
                    <td className="py-3 pr-4 text-right tabular-nums">{secs(r.seen_ms)}</td>
                    <td className="py-3 pr-4 text-right tabular-nums">{secs(r.order_ms)}</td>
                    <td className="py-3 pr-4 text-right tabular-nums">{secs(r.fill_ms)}</td>
                    <td className="py-3 pr-4 text-right font-medium tabular-nums">{secs(r.total_ms)}</td>
                    <td className="py-3 pr-4 text-right tabular-nums">{price(r.his_price)}</td>
                    <td className="py-3 pr-4 text-right tabular-nums">{price(r.your_price)}</td>
                    <td className="py-3 text-right tabular-nums">{gap(r.cents_worse)}</td>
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
