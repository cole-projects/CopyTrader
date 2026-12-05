"use client";

import { useEffect, useState } from "react";
import {
  getPreviousStrategies,
  getTraderComparison,
  getTraderReport,
  refreshTraderReport,
  type ComparedTrader,
  type PreviousStrategy,
  type TraderReportResponse,
} from "../lib/api";
import { EdgeCard, LIVE_TRIAL_BETS } from "./edge-score";
import { PreviousResults, shortDay as day } from "./previous-results";
import { Button, Card, Empty, Stat, money, pnlClass, signedMoney } from "./ui";

function cents(value: number | null | undefined) {
  if (value == null) return "—";
  return `${value > 0 ? "+" : ""}${value.toFixed(2)}¢`;
}

function shortWallet(wallet: string) {
  return `${wallet.slice(0, 6)}…${wallet.slice(-4)}`;
}

export function TraderReportCards() {
  const [data, setData] = useState<TraderReportResponse | null>(null);
  const [failed, setFailed] = useState(false);
  const [showBets, setShowBets] = useState(false);

  const [poll, setPoll] = useState(0); // bump to (re)start polling after "Update"
  const [paper, setPaper] = useState<{ traders: ComparedTrader[]; archived: ComparedTrader[] } | null>(null);
  const [previous, setPrevious] = useState<PreviousStrategy[]>([]);

  useEffect(() => {
    getTraderComparison()
      .then((r) => setPaper({ traders: r.traders ?? [], archived: r.archived ?? [] }))
      .catch(() => setPaper({ traders: [], archived: [] }));
    getPreviousStrategies()
      .then(setPrevious)
      .catch(() => setPrevious([]));
  }, []);

  // Load now; while the server is building the report, check back every 5 seconds.
  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      try {
        const next = await getTraderReport();
        if (cancelled) return;
        setData(next);
        setFailed(false);
        if (next.refreshing) timer = setTimeout(tick, 5000);
      } catch {
        if (!cancelled) setFailed(true);
      }
    };
    tick();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [poll]);

  const update = async () => {
    try {
      setData(await refreshTraderReport());
      setPoll((n) => n + 1);
    } catch {
      setFailed(true);
    }
  };

  const report = data?.report;
  const refresh = (
    <Button variant="secondary" onClick={update} disabled={data?.refreshing}>
      {data?.refreshing ? "Updating…" : "Update"}
    </Button>
  );

  // The comparison shortens wallets for display, so stopped traders are matched by name.
  const archivedNames = new Set((paper?.archived ?? []).map((t) => t.name.toLowerCase()));
  const isPrevious = (t: { nickname: string | null }) => !!t.nickname && archivedNames.has(t.nickname.toLowerCase());
  const liveTraders = (report?.traders ?? []).filter((t) => !isPrevious(t));
  const previousLive = (report?.traders ?? []).filter(isPrevious);
  type Scored = { after_fee_cents?: number | null; bets?: number };
  const byOwnEdge = (a: Scored, b: Scored) =>
    (b.after_fee_cents ?? -Infinity) - (a.after_fee_cents ?? -Infinity) || (b.bets ?? 0) - (a.bets ?? 0);
  const candidates = [...(report?.candidates ?? [])].sort(byOwnEdge);
  // The comparison shortens wallets, so a candidate's paper result is matched by name.
  const paperFor = (name: string | null) => (paper?.traders ?? []).find((t) => name && t.name.toLowerCase() === name.toLowerCase());
  const paperLine = (name: string | null) => {
    const t = paperFor(name);
    if (!t) return undefined;
    const e = t.edge;
    if (!e || !e.bets || e.after_fee_cents == null) return "Paper at Polymarket US prices: no finished bets yet";
    return `Paper at Polymarket US prices: ${cents(e.after_fee_cents)} after fee · ${e.bets} ${e.bets === 1 ? "bet" : "bets"}`;
  };
  const previousNames = [
    ...previous.map((p) => p.name),
    ...(paper?.archived ?? []).map((t) => t.name),
    ...previousLive.map((t) => t.nickname || shortWallet(t.wallet)),
  ].filter((n, i, all) => all.indexOf(n) === i);
  const previousEdge = (name: string) => report?.previous?.find((p) => p.name === name)?.us;

  const scoreCard = (
    <Card
      title="Trader score"
      description={`Cents per share gained against the final price before the game, after Polymarket's fee. Above 0 means copying beats the fee. A trader is ready for a live trial at ${LIVE_TRIAL_BETS}+ bets with the whole 90% range above 0.`}
      action={refresh}
    >
      <p className="mb-2 text-xs font-medium uppercase tracking-wide text-gray-500">Live</p>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        {liveTraders.map((t) => (
          <EdgeCard
            key={t.wallet}
            title={t.nickname || shortWallet(t.wallet)}
            subtitle={`His own bets, last ${t.window_days ?? 14} days`}
            edge={t}
            error={t.error}
          />
        ))}
        {report ? (
          <EdgeCard
            title="Your live copies"
            ribbon="Live"
            subtitle={`Real-money bets since ${report.since ? day(report.since) : "the current trader went live"}`}
            edge={report.us}
            error={report.us.error}
          />
        ) : (
          <div className="rounded-xl border border-dashed border-gray-200 p-5 text-sm text-gray-500">
            {failed
              ? "Could not load your live copies."
              : data?.error || "Scoring your live copies. This takes about a minute the first time."}
          </div>
        )}
      </div>
      {candidates.length > 0 && (
        <>
          <p className="mb-2 mt-6 text-xs font-medium uppercase tracking-wide text-gray-500">
            Candidates · every NBA/NFL bet they place, at their own prices
          </p>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            {candidates.map((t) => (
              <EdgeCard
                key={t.wallet}
                title={t.nickname || shortWallet(t.wallet)}
                subtitle={`His own bets, last ${t.window_days ?? 14} days`}
                edge={t}
                error={t.error}
                footnote={paperLine(t.nickname)}
              />
            ))}
          </div>
        </>
      )}
      {previousNames.length > 0 && (
        <details className="mt-4 rounded-xl border border-gray-200 p-4">
          <summary className="cursor-pointer text-sm font-medium text-gray-700">
            Previous traders ({previousNames.join(", ")})
          </summary>
          <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
            {previous.map((p) => (
              <PreviousResults key={`live-${p.name}`} s={p} kind="live" />
            ))}
            {previous.map((p) => {
              const edge = previousEdge(p.name);
              return edge ? (
                <EdgeCard
                  key={`edge-${p.name}`}
                  title={`${p.name} · your live copies`}
                  subtitle={`Real-money bets, ${day(p.start)} – ${day(p.end)}`}
                  edge={edge}
                  error={edge.error}
                />
              ) : null;
            })}
            {(paper?.archived ?? []).map((t) => (
              <EdgeCard key={`paper-${t.wallet}`} title={t.name} subtitle="Paper bets (stopped)" edge={t.edge} />
            ))}
            {previousLive.map((t) => (
              <EdgeCard
                key={`own-${t.wallet}`}
                title={t.nickname || shortWallet(t.wallet)}
                subtitle={`His own bets, last ${t.window_days ?? 14} days`}
                edge={t}
                error={t.error}
              />
            ))}
          </div>
        </details>
      )}
      <p className="mt-4 text-xs text-gray-500">
        Fee: Polymarket US taker fee, 0.0695 × price × (1 − price) per share (about 1.7¢ at 50¢). Pre-game NBA/NFL bets
        only. The 90% range resamples whole games.
        {report ? ` Updated ${new Date(report.generated_at).toLocaleString()}.` : ""}
      </p>
    </Card>
  );

  if (!report) return scoreCard;

  const slip = report.slippage;
  return (
    <>
      {scoreCard}

      <Card
        title="His P&L vs yours on the same bets"
        description="Your closed copies, and what the same stake would have made at the price he paid. The gap is what the delay cost. Your P&L is Polymarket's own figure once the hourly check confirms a lot, fees included on both sides."
      >
        {slip.bets === 0 ? (
          <Empty>No closed copied trades yet.</Empty>
        ) : (
          <>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Stat
                label="Your P&L"
                value={<span className={pnlClass(slip.our_pnl)}>{signedMoney(slip.our_pnl)}</span>}
                hint={`${slip.our_roi_pct ?? 0}% on ${money(slip.staked)} staked`}
              />
              <Stat
                label="At his prices"
                value={<span className={pnlClass(slip.pnl_at_his_price)}>{signedMoney(slip.pnl_at_his_price)}</span>}
                hint={`${slip.his_roi_pct ?? 0}% on the same stakes`}
              />
              <Stat
                label="Delay cost"
                value={<span className={slip.delay_cost > 0 ? "text-red-600" : "text-gray-900"}>{money(slip.delay_cost)}</span>}
                hint={`${slip.bets} bets`}
              />
              <Stat
                label="Price gap"
                value={cents(slip.avg_cents_worse)}
                hint={`You paid more on ${slip.worse_price_pct ?? 0}% of bets`}
              />
            </div>
            <button
              type="button"
              onClick={() => setShowBets((open) => !open)}
              className="mt-4 text-sm text-gray-600 underline"
            >
              {showBets ? "Hide bets" : `Show the last ${slip.recent.length} bets`}
            </button>
            {showBets && (
              <div className="mt-3 overflow-x-auto">
                <table className="w-full min-w-[560px] text-left text-sm">
                  <thead className="text-xs text-gray-500">
                    <tr>
                      <th className="py-2 pr-3 font-medium">Market</th>
                      <th className="py-2 pr-3 font-medium">You</th>
                      <th className="py-2 pr-3 font-medium">Him</th>
                      <th className="py-2 pr-3 font-medium">Your P&L</th>
                      <th className="py-2 font-medium">At his price</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {slip.recent.map((bet) => (
                      <tr key={`${bet.market}-${bet.opened_at}`}>
                        <td className="py-2 pr-3 text-gray-900">{bet.market}</td>
                        <td className="py-2 pr-3 tabular-nums">{(bet.our_price * 100).toFixed(1)}¢</td>
                        <td className="py-2 pr-3 tabular-nums">{(bet.his_price * 100).toFixed(1)}¢</td>
                        <td className={`py-2 pr-3 tabular-nums ${pnlClass(bet.our_pnl)}`}>{signedMoney(bet.our_pnl)}</td>
                        <td className={`py-2 tabular-nums ${pnlClass(bet.pnl_at_his_price)}`}>
                          {signedMoney(bet.pnl_at_his_price)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </Card>
    </>
  );
}
