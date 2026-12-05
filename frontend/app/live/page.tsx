"use client";

import { useEffect, useState } from "react";
import { getExecutionAnalytics, getLiveOverview, type ExecutionAnalytics, type LiveOverview } from "../lib/api";
import { Card, Empty, Page, Stat, money, pnlClass, signedMoney, when } from "../components/ui";

const REASON_TEXT: Record<string, string> = {
  POSITION_ALREADY_OPEN: "Already holding this bet",
  PRICE_TOLERANCE: "US price more than the limit above his",
  PRICE_TIMEOUT: "Price never came back in time",
  SIGNAL_EXPIRED: "Seen too late",
  BELOW_MIN_PRICE: "His price under the floor",
  EXPOSURE_LIMIT: "Max open exposure reached",
  NO_MARKET_MATCH: "No identical US market",
  NOT_NBA_NFL: "Not NBA or NFL",
  UNSUPPORTED_MARKET_TYPE: "Totals and props are not copied",
  INSUFFICIENT_LIQUIDITY: "No US price to buy at",
  ORDER_MINIMUM_NOT_MET: "Below Polymarket's minimum order",
  OUTCOME_NOT_SUPPORTED: "Outcome can't be mapped",
  KELLY_NO_EDGE: "Kelly: no edge (old sizing)",
};

function reason(code: string | null | undefined) {
  if (!code) return "—";
  if (code.startsWith("NOT_FILLED")) return "Order sent, not filled";
  if (code.startsWith("EXCHANGE_REJECTED")) return `Polymarket rejected (${code.split("_").pop()})`;
  return REASON_TEXT[code] ?? code.replaceAll("_", " ").toLowerCase();
}

function secs(v: number | null | undefined) {
  if (v == null) return "—";
  return v < 1 ? `${Math.round(v * 1000)} ms` : `${v.toFixed(v < 10 ? 1 : 0)} s`;
}

function cents(v: number | null | undefined) {
  return v == null ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(1)}¢`;
}

function short(market: string | null | undefined) {
  return (market ?? "—").replace(/^a[es]c-/, "");
}

export default function LivePage() {
  const [overview, setOverview] = useState<LiveOverview | null>(null);
  const [exec, setExec] = useState<ExecutionAnalytics | null>(null);
  const [days, setDays] = useState(14);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const load = () =>
      Promise.all([getLiveOverview(), getExecutionAnalytics(days)])
        .then(([o, e]) => !cancelled && (setOverview(o), setExec(e), setFailed(false)))
        .catch(() => !cancelled && setFailed(true));
    load();
    const timer = setInterval(load, 15000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [days]);

  if (!overview || !exec) {
    return (
      <Page title="Live trading" subtitle="What the bot is doing with real money.">
        <Empty>{failed ? "Could not load live trading." : "Loading…"}</Empty>
      </Page>
    );
  }

  const o = overview;
  const d = exec.decisions;
  const used = o.max_exposure_usd ? Math.min(100, (100 * o.exposure_usd) / o.max_exposure_usd) : 0;

  return (
    <Page title="Live trading" subtitle="Read from the backend every 15 seconds. Nothing here changes a setting.">
      <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-3">
        <Stat label="Copying" value={o.trader.map((t) => t.name).join(", ") || "Nobody"} hint={o.trader[0]?.wallet} />
        <Stat
          label="Mode"
          value={<span className={o.mode === "live" ? "text-emerald-700" : "text-gray-900"}>{o.paused ? "Paused" : o.mode === "live" ? "Live" : "Paper"}</span>}
          hint={o.mode_label}
        />
        <Stat label="Sizing" value={o.sizing_label} hint="Same setting the worker reads before every trade" />
      </div>

      <Card title="Limits in force">
        <div className="mb-4">
          <div className="flex items-baseline justify-between text-sm">
            <span className="text-gray-700">Open exposure</span>
            <span className="tabular-nums text-gray-900">
              {money(o.exposure_usd)} of {money(o.max_exposure_usd)}
            </span>
          </div>
          <div className="mt-2 h-2 w-full overflow-hidden rounded bg-gray-100" role="img" aria-label={`${Math.round(used)}% of max exposure used`}>
            <div className="h-2 rounded bg-gray-800" style={{ width: `${used}%` }} />
          </div>
        </div>
        <dl className="grid grid-cols-2 gap-4 text-sm sm:grid-cols-4">
          <div><dt className="text-gray-500">Stake</dt><dd className="mt-0.5 font-medium tabular-nums">{money(o.stake_usd)}</dd></div>
          <div><dt className="text-gray-500">Price limit</dt><dd className="mt-0.5 font-medium tabular-nums">{o.price_tolerance_cents ?? "—"}¢ over his</dd></div>
          <div><dt className="text-gray-500">Max signal age</dt><dd className="mt-0.5 font-medium tabular-nums">{o.max_signal_age_seconds ?? "—"} s</dd></div>
          <div><dt className="text-gray-500">Price floor</dt><dd className="mt-0.5 font-medium tabular-nums">{o.min_entry_price_cents ?? "—"}¢</dd></div>
          <div><dt className="text-gray-500">Copy his sells</dt><dd className="mt-0.5 font-medium">{o.copy_source_exits ? "On" : "Off"}</dd></div>
          <div><dt className="text-gray-500">Wait for price</dt><dd className="mt-0.5 font-medium">{o.price_recovery ? "On" : "Off"}</dd></div>
        </dl>
      </Card>

      <Card title="Recent live copies" description="Newest first. Result is Polymarket's figure once checked (✓); spent includes Polymarket's fee where it was reported.">
        {o.recent_executions.length === 0 ? (
          <Empty>No live copies yet.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] text-left text-sm">
              <thead className="text-xs text-gray-500">
                <tr>
                  <th className="py-2 pr-4 font-medium">Opened</th>
                  <th className="py-2 pr-4 font-medium">Market</th>
                  <th className="py-2 pr-4 font-medium">Price</th>
                  <th className="py-2 pr-4 font-medium">Spent</th>
                  <th className="py-2 font-medium">Result</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {o.recent_executions.map((lot) => (
                  <tr key={lot.id}>
                    <td className="py-2 pr-4 text-gray-600">{when(lot.opened_at)}</td>
                    <td className="py-2 pr-4 text-gray-900">{short(lot.market)}</td>
                    <td className="py-2 pr-4 tabular-nums">{lot.entry_price == null ? "—" : `${Math.round(lot.entry_price * 100)}¢`}</td>
                    <td className="py-2 pr-4 tabular-nums">{money(lot.cost)}</td>
                    <td className={`py-2 tabular-nums ${lot.status === "OPEN" ? "text-gray-500" : pnlClass(lot.pnl)}`}>
                      {lot.status === "OPEN" ? "Open" : signedMoney(lot.pnl)}
                      {lot.confirmed && <span className="ml-1 text-gray-400" title={`Polymarket record. Bot recorded ${signedMoney(lot.recorded_pnl)}`}>✓</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {o.recent_failures.length > 0 && (
          <div className="mt-5">
            <p className="mb-1 text-sm font-medium text-gray-900">Orders that did not fill</p>
            <ul className="space-y-1 text-sm text-gray-700">
              {o.recent_failures.map((f, i) => (
                <li key={i}>{when(f.at)} · {short(f.market)} · {reason(f.reason)}</li>
              ))}
            </ul>
          </div>
        )}
      </Card>

      <div className="mb-3 mt-10 flex flex-wrap items-baseline justify-between gap-3">
        <h2 className="text-lg font-semibold text-gray-900">Execution analytics</h2>
        <label className="text-sm text-gray-600">
          Last{" "}
          <select value={days} onChange={(e) => setDays(Number(e.target.value))} className="rounded border border-gray-300 px-2 py-1 text-sm">
            {[1, 3, 7, 14, 30].map((n) => (
              <option key={n} value={n}>{n} {n === 1 ? "day" : "days"}</option>
            ))}
          </select>
        </label>
      </div>

      <Card
        title="How long a copy takes"
        description={`${exec.fills} live fills. Rows that start at "his trade" include the wait to see it, which is the part that moves your price; the rest start once the bot has seen it. Step-by-step times for each copy are on Latency Lab.`}
      >
        <div className="overflow-x-auto">
          <table className="w-full min-w-[560px] text-left text-sm">
            <thead className="text-xs text-gray-500">
              <tr>
                <th className="py-2 pr-4 font-medium">Stage</th>
                <th className="py-2 pr-4 font-medium">Median</th>
                <th className="py-2 pr-4 font-medium">95th pct</th>
                <th className="py-2 font-medium">99th pct</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {exec.latency.map((s) => (
                <tr key={s.key}>
                  <td className="py-2.5 pr-4">
                    <p className="text-gray-900">{s.label}</p>
                    <p className="text-xs text-gray-500">{s.meaning}</p>
                  </td>
                  <td className="py-2.5 pr-4 tabular-nums">{secs(s.seconds.median)}</td>
                  <td className="py-2.5 pr-4 tabular-nums">{secs(s.seconds.p95)}</td>
                  <td className="py-2.5 tabular-nums">{secs(s.seconds.p99)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-3">
        <Stat label="Price vs his (median)" value={cents(exec.slippage_cents.median)}
          hint={`Mean ${cents(exec.slippage_cents.mean)} · same or better ${exec.slippage_cents.same_or_better_pct ?? "—"}%`} />
        <Stat label="Fill rate" value={d.fill_rate_pct == null ? "—" : `${d.fill_rate_pct}%`}
          hint={d.ready ? `${d.orders_sent ?? 0} orders sent` : "Starts with the decision log"} />
        <Stat label="His NBA/NFL buys seen" value={d.nba_nfl_buys ?? "—"}
          hint={d.since ? `Logged since ${when(d.since)}` : "Decision log not started yet"} />
      </div>

      <Card title="Why trades were not copied" description="Every NBA/NFL buy he made, except repeat buys on a bet you already hold.">
        {!d.ready || !d.nba_nfl_skip_reasons?.length ? (
          <Empty>{!d.ready || !d.signals ? "The decision log starts when this version is deployed." : "No skipped trades in this window."}</Empty>
        ) : (
          <ul className="divide-y divide-gray-100 text-sm">
            {d.nba_nfl_skip_reasons.map((r) => (
              <li key={r.reason} className="flex justify-between py-2">
                <span className="text-gray-900">{reason(r.reason)}</span>
                <span className="tabular-nums text-gray-700">{r.count}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>

      {d.ready && (d.recent?.length ?? 0) > 0 && (
        <Card title="Signal log" description="Newest first: his price, the US price we saw, and what happened.">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left text-sm">
              <thead className="text-xs text-gray-500">
                <tr>
                  <th className="py-2 pr-3 font-medium">His trade</th>
                  <th className="py-2 pr-3 font-medium">Market</th>
                  <th className="py-2 pr-3 font-medium">His</th>
                  <th className="py-2 pr-3 font-medium">US</th>
                  <th className="py-2 pr-3 font-medium">Filled</th>
                  <th className="py-2 pr-3 font-medium">Seen after</th>
                  <th className="py-2 font-medium">Outcome</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {d.recent!.map((r, i) => (
                  <tr key={i}>
                    <td className="py-2 pr-3 text-gray-600">{when(r.at)}</td>
                    <td className="py-2 pr-3 text-gray-900">{short(r.market)} <span className="text-gray-500">{r.side?.toLowerCase()}</span></td>
                    <td className="py-2 pr-3 tabular-nums">{r.his_price == null ? "—" : `${Math.round(r.his_price * 100)}¢`}</td>
                    <td className="py-2 pr-3 tabular-nums">{r.us_quote == null ? "—" : `${Math.round(r.us_quote * 100)}¢`}</td>
                    <td className="py-2 pr-3 tabular-nums">{r.fill_price == null ? "—" : `${Math.round(r.fill_price * 100)}¢`}</td>
                    <td className="py-2 pr-3 tabular-nums">{secs(r.detected_after_s)}</td>
                    <td className="py-2 text-gray-700">{r.decision === "EXECUTED" ? "Copied" : r.decision === "SOURCE_EXIT" ? "He sold" : reason(r.reason)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </Page>
  );
}
