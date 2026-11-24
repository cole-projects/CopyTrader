"use client";

import { useEffect, useState } from "react";
import { getPerformance, runReconcile, type Performance, type PerfTotals } from "../lib/api";
import { Button, Card, Empty, Page, Stat, money, pnlClass, signedMoney, when } from "../components/ui";

const ISSUE_TEXT: Record<string, string> = {
  ZERO_SHARES: "Lot was zeroed after a sale; its loss was dropped",
  WIN_AT_ENTRY_PRICE: "Win was recorded at the entry price",
  LOSS_ABOVE_ZERO: "Loss was recorded above $0",
  MISSING_BUY_FEE: "Buy fee was left out",
  EXIT_PRICE_MISMATCH: "Exit price differs from Polymarket",
  PNL_MISMATCH: "Small difference (fee rounding)",
};

function pct(v: number | null | undefined) {
  return v == null ? "—" : `${v > 0 ? "+" : ""}${v}%`;
}

function Row({ label, a, b }: { label: string; a: PerfTotals; b: PerfTotals }) {
  return (
    <tr>
      <td className="py-2.5 pr-4 text-gray-900">{label}</td>
      <td className="py-2.5 pr-4 tabular-nums">{b.bets ? `${b.wins} of ${b.bets}` : "—"}</td>
      <td className={`py-2.5 pr-4 tabular-nums ${b.bets ? pnlClass(b.pnl) : "text-gray-500"}`}>{b.bets ? signedMoney(b.pnl) : "—"}</td>
      <td className="py-2.5 pr-4 tabular-nums">{b.bets ? pct(b.roi_pct) : "—"}</td>
      <td className="py-2.5 pr-4 tabular-nums text-gray-600">{b.bets ? money(b.fees) : "—"}</td>
      <td className={`py-2.5 tabular-nums text-gray-500`}>{a.bets ? signedMoney(a.pnl) : "—"}</td>
    </tr>
  );
}

export default function PerformancePage() {
  const [data, setData] = useState<Performance | null>(null);
  const [failed, setFailed] = useState(false);
  const [checking, setChecking] = useState(false);

  const load = () =>
    getPerformance()
      .then((next) => (setData(next), setFailed(false)))
      .catch(() => setFailed(true));

  useEffect(() => {
    load();
    const timer = setInterval(load, 30000);
    return () => clearInterval(timer);
  }, []);

  if (!data) {
    return (
      <Page title="Performance" subtitle="Live P&L checked against Polymarket's own records.">
        <Empty>{failed ? "Could not load performance." : "Loading…"}</Empty>
      </Page>
    );
  }

  const c = data.corrected;
  const r = data.recorded;
  const check = async () => {
    setChecking(true);
    try {
      await runReconcile();
      setTimeout(load, 8000);
    } finally {
      setTimeout(() => setChecking(false), 8000);
    }
  };

  return (
    <Page
      title="Performance"
      subtitle={`Live copies since ${when(data.since)}. Polymarket's records win when they disagree with the bot's.`}
      action={<Button onClick={check} disabled={checking || data.reconcile?.running}>{checking || data.reconcile?.running ? "Checking…" : "Check against Polymarket"}</Button>}
    >
      <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-3">
        <Stat label="Realized P&L (Polymarket)" value={<span className={pnlClass(data.realized_pnl)}>{signedMoney(data.realized_pnl)}</span>}
          hint={`${pct(c.all.roi_pct)} on ${money(c.all.staked)} · ${data.confirmed_lots} of ${data.closed_lots} lots confirmed`} />
        <Stat label="Fees paid" value={money(c.all.fees)} hint="Polymarket buy and sell commissions, already in the P&L" />
        <Stat label="Open (unrealized)" value={<span className={pnlClass(data.unrealized_pnl)}>{signedMoney(data.unrealized_pnl)}</span>}
          hint={`${data.open_lots} open · ${money(data.open_cost)} spent · not in realized`} />
      </div>

      <Card
        title="Results"
        description={data.reconciled_at ? `Checked against Polymarket ${when(data.reconciled_at)}. Last column: what the bot recorded before correction.` : "Not checked against Polymarket yet; showing what the bot recorded."}
      >
        <div className="overflow-x-auto">
          <table className="w-full min-w-[620px] text-left text-sm">
            <thead className="text-xs text-gray-500">
              <tr>
                <th className="py-2 pr-4 font-medium">Group</th>
                <th className="py-2 pr-4 font-medium">Won</th>
                <th className="py-2 pr-4 font-medium">P&L</th>
                <th className="py-2 pr-4 font-medium">Return</th>
                <th className="py-2 pr-4 font-medium">Fees</th>
                <th className="py-2 font-medium">Bot recorded</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              <Row label="All" a={r.all} b={c.all} />
              <Row label="NBA" a={r.by_sport.nba} b={c.by_sport.nba} />
              <Row label="NFL" a={r.by_sport.nfl} b={c.by_sport.nfl} />
              <Row label="NBA moneyline" a={r.by_type.nba_moneyline} b={c.by_type.nba_moneyline} />
              <Row label="NBA spread" a={r.by_type.nba_spread} b={c.by_type.nba_spread} />
              <Row label="NFL moneyline" a={r.by_type.nfl_moneyline} b={c.by_type.nfl_moneyline} />
              <Row label="NFL spread" a={r.by_type.nfl_spread} b={c.by_type.nfl_spread} />
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="Corrections" description="Lots where the bot's number was wrong. The original record is kept; this is shown beside it.">
        {data.corrections.length === 0 ? (
          <Empty>{data.reconciled_at ? "Every checked lot matches Polymarket." : "Run the check to compare."}</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[620px] text-left text-sm">
              <thead className="text-xs text-gray-500">
                <tr>
                  <th className="py-2 pr-4 font-medium">Market</th>
                  <th className="py-2 pr-4 font-medium">What was wrong</th>
                  <th className="py-2 pr-4 font-medium">Bot</th>
                  <th className="py-2 pr-4 font-medium">Polymarket</th>
                  <th className="py-2 font-medium">Difference</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {data.corrections.map((x) => (
                  <tr key={x.market}>
                    <td className="py-2 pr-4 text-gray-900">{x.market.replace(/^a[es]c-/, "")}</td>
                    <td className="py-2 pr-4 text-gray-700">{x.issues.map((i) => ISSUE_TEXT[i] ?? i).join("; ")}</td>
                    <td className="py-2 pr-4 tabular-nums">{signedMoney(x.recorded)}</td>
                    <td className="py-2 pr-4 tabular-nums">{signedMoney(x.exchange)}</td>
                    <td className={`py-2 tabular-nums ${pnlClass(x.difference)}`}>{signedMoney(x.difference)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card title="Actual vs simulated" description="Simulated is the paper forward test of the same trader under the same rules. It is not real money.">
        {!data.simulated ? (
          <Empty>The paper forward test starts when this version is deployed.</Empty>
        ) : (
          <dl className="grid grid-cols-2 gap-4 text-sm sm:grid-cols-4">
            <div><dt className="text-gray-500">Actual (live)</dt><dd className={`mt-0.5 font-medium tabular-nums ${pnlClass(c.all.pnl)}`}>{signedMoney(c.all.pnl)} · {pct(c.all.roi_pct)}</dd></div>
            <div><dt className="text-gray-500">Simulated (paper)</dt><dd className={`mt-0.5 font-medium tabular-nums ${data.simulated.bets ? pnlClass(data.simulated.pnl) : "text-gray-500"}`}>{data.simulated.bets ? `${signedMoney(data.simulated.pnl)} · ${pct(data.simulated.roi_pct)}` : "No closed bets yet"}</dd></div>
            <div><dt className="text-gray-500">Paper bets closed</dt><dd className="mt-0.5 font-medium tabular-nums">{data.simulated.bets}</dd></div>
            <div><dt className="text-gray-500">Paper since</dt><dd className="mt-0.5 font-medium">{when(data.simulated.since)}</dd></div>
          </dl>
        )}
      </Card>
    </Page>
  );
}
