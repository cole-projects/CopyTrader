"use client";

import { useEffect, useState } from "react";
import { getTraderComparison, type ComparedTrader } from "../lib/api";
import { VerdictPill } from "../components/edge-score";
import { Banner, Card, Empty, Page, money, pnlClass, signedMoney, when } from "../components/ui";

function pct(v: number | null | undefined) {
  return v == null ? "—" : `${v > 0 ? "+" : ""}${v}%`;
}

const REASONS: Record<string, string> = {
  PRICE_TOLERANCE: "price too far above his",
  PRICE_TIMEOUT: "price never came back",
  SIGNAL_EXPIRED: "seen too late",
  BELOW_MIN_PRICE: "under 30¢",
  EXPOSURE_LIMIT: "$70 cap full",
  NO_US_MARKET: "not on Polymarket US",
  UNSUPPORTED_MARKET_TYPE: "total or prop",
  INSUFFICIENT_LIQUIDITY: "no US price",
};

function settledCount(t: ComparedTrader) {
  return t.exits.SETTLED ?? 0;
}

/** Lots where he sold before the game ended. We keep holding; following him is recorded separately. */
function soldCount(t: ComparedTrader) {
  return t.sold_first ?? (t.exits.SOURCE_SELL ?? 0) + (t.exits.SOURCE_SELL_NO_QUOTE ?? 0);
}

function cents(v: number | null | undefined) {
  return v == null ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(2)}¢`;
}

function edgeClass(v: number | null | undefined) {
  return v == null ? "text-gray-500" : v > 0 ? "text-emerald-700" : v < 0 ? "text-red-700" : "text-gray-900";
}

function Edge({ t }: { t: ComparedTrader }) {
  const e = t.edge;
  if (!e || e.bets === 0) return <span className="text-gray-500">—</span>;
  return (
    <>
      <span className={edgeClass(e.after_fee_cents)}>{cents(e.after_fee_cents)}</span>
      <span className="block whitespace-nowrap text-xs text-gray-500">
        {e.low_cents == null ? `${e.bets} ${e.bets === 1 ? "bet" : "bets"}` : `${cents(e.low_cents)} to ${cents(e.high_cents)}`}
      </span>
      <span className="mt-1 block">
        <VerdictPill edge={e} small />
      </span>
    </>
  );
}

function HoldVsFollow({ t }: { t: ComparedTrader }) {
  const f = t.follow_sells;
  if (!f || f.bets === 0) return <span className="text-gray-500">—</span>;
  return (
    <span className="whitespace-nowrap">
      <span className={pnlClass(f.hold_pnl)}>{signedMoney(f.hold_pnl)}</span>
      <span className="text-gray-400"> / </span>
      <span className={pnlClass(f.pnl)}>{signedMoney(f.pnl)}</span>
    </span>
  );
}

function seenIn(t: ComparedTrader) {
  const d = t.detection_seconds;
  return d?.median == null ? "—" : `${d.median}s`;
}

/** How much a return on this many closed bets can be trusted. */
function sample(bets: number) {
  if (bets >= 100) return { label: "meaningful", className: "bg-emerald-50 text-emerald-800" };
  if (bets >= 30) return { label: "early", className: "bg-amber-50 text-amber-900" };
  return { label: "too few", className: "bg-gray-100 text-gray-600" };
}

function SampleTag({ bets }: { bets: number }) {
  const tag = sample(bets);
  return <span className={`ml-2 rounded px-1.5 py-0.5 text-xs ${tag.className}`}>{tag.label}</span>;
}

export default function TradersPage() {
  const [traders, setTraders] = useState<ComparedTrader[] | null>(null);
  const [archived, setArchived] = useState<ComparedTrader[]>([]);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const load = () =>
      getTraderComparison()
        .then((d) => !cancelled && (setTraders(d.traders), setArchived(d.archived ?? []), setFailed(false)))
        .catch(() => !cancelled && setFailed(true));
    load();
    const timer = setInterval(load, 60000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);

  return (
    <Page title="Trader comparison" subtitle="Paper forward test: every trader copied at $3 under your live rules and held to the end of the game.">
      <Banner tone="warn">
        PAPER ONLY. These are simulated copies with no real money and they never change who you copy live.
        Read every return next to its bet count: under 30 closed bets is too few, 30–99 is early, and only 100+ starts to separate skill from luck.
      </Banner>
      <p className="mb-4 text-sm text-gray-600">
        <span className="font-medium text-gray-900">Edge after fee</span> is the price at tip-off minus the Polymarket US price we would have paid, less the fee, in cents per share.
        It shows skill much sooner than wins and losses do. A trader is ready for a live trial when the whole range sits above zero across 100+ bets and the held P&L is positive.
      </p>
      {!traders ? (
        <Empty>{failed ? "Could not load the comparison." : "Loading…"}</Empty>
      ) : traders.length === 0 ? (
        <Empty>The paper forward test starts when this version is deployed.</Empty>
      ) : (
        <>
          <Card title="Side by side" description="Closed paper bets only. The range is a rough 90% band for the return.">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[980px] text-left text-sm">
                <thead className="text-xs text-gray-500">
                  <tr>
                    <th className="py-2 pr-4 font-medium">Trader</th>
                    <th className="py-2 pr-4 font-medium">Closed bets</th>
                    <th className="py-2 pr-4 font-medium">Won</th>
                    <th className="py-2 pr-4 font-medium">P&L</th>
                    <th className="py-2 pr-4 font-medium">Return</th>
                    <th className="py-2 pr-4 font-medium">Range</th>
                    <th className="py-2 pr-4 font-medium">Edge after fee</th>
                    <th className="py-2 pr-4 font-medium" title="P&L holding to the end vs selling when he sold, on the same bets">Hold / follow sells</th>
                    <th className="py-2 pr-4 font-medium">Worst dip</th>
                    <th className="py-2 pr-4 font-medium">Fees</th>
                    <th className="py-2 pr-4 font-medium" title="Median time from his trade to our paper copy seeing it, last 7 days">Seen in</th>
                    <th className="py-2 font-medium">Copied</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {traders.map((t) => (
                    <tr key={t.wallet}>
                      <td className="py-2.5 pr-4">
                        <p className="text-gray-900">{t.name}</p>
                        <p className="text-xs text-gray-500">{t.days} days of paper trading</p>
                      </td>
                      <td className="py-2.5 pr-4 tabular-nums">
                        <p className="whitespace-nowrap text-gray-900">{t.closed.bets}<SampleTag bets={t.closed.bets} /></p>
                        <p className="whitespace-nowrap text-xs text-gray-500">{settledCount(t)} settled · he sold first on {soldCount(t)}</p>
                      </td>
                      <td className="py-2.5 pr-4 tabular-nums">{t.closed.bets ? `${Math.round((100 * t.closed.wins) / t.closed.bets)}%` : "—"}</td>
                      <td className={`py-2.5 pr-4 tabular-nums ${t.closed.bets ? pnlClass(t.closed.pnl) : "text-gray-500"}`}>{t.closed.bets ? signedMoney(t.closed.pnl) : "—"}</td>
                      <td className="py-2.5 pr-4 tabular-nums">
                        {pct(t.closed.roi_pct)}
                        {t.closed.bets > 0 && <span className="block text-xs text-gray-500">on {t.closed.bets} bets</span>}
                      </td>
                      <td className="py-2.5 pr-4 tabular-nums text-gray-600">{t.roi_90_low == null ? "—" : `${t.roi_90_low}% to ${t.roi_90_high}%`}</td>
                      <td className="py-2.5 pr-4 tabular-nums"><Edge t={t} /></td>
                      <td className="py-2.5 pr-4 tabular-nums"><HoldVsFollow t={t} /></td>
                      <td className="py-2.5 pr-4 tabular-nums">{t.closed.bets ? money(t.max_drawdown) : "—"}</td>
                      <td className="py-2.5 pr-4 tabular-nums text-gray-600">{money(t.closed.fees)}</td>
                      <td className="py-2.5 pr-4 tabular-nums text-gray-600">{seenIn(t)}</td>
                      <td className="py-2.5 tabular-nums">{t.copy_rate_pct == null ? "—" : `${t.copy_rate_pct}% of ${t.new_entries}`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {traders.map((t) => (
              <Card
                key={t.wallet}
                title={t.name}
                description={`${t.closed.bets} closed bets · he sold first on ${soldCount(t)} · ${t.open} open (${money(t.open_exposure)}) · since ${when(t.started_at)}`}
              >
                <p className="mb-3 text-sm">
                  <span className={t.closed.bets ? pnlClass(t.closed.pnl) : "text-gray-500"}>
                    {t.closed.bets ? `${signedMoney(t.closed.pnl)} · ${pct(t.closed.roi_pct)}` : "No closed bets yet"}
                  </span>
                  {t.closed.bets > 0 && <span className="text-gray-500"> on {t.closed.bets} bets</span>}
                  <SampleTag bets={t.closed.bets} />
                </p>
                <dl className="grid grid-cols-2 gap-3 text-sm">
                  {(["nba", "nfl"] as const).map((s) => (
                    <div key={s}>
                      <dt className="text-gray-500">{s.toUpperCase()}</dt>
                      <dd className="tabular-nums">{t.by_sport[s].bets ? `${signedMoney(t.by_sport[s].pnl)} · ${pct(t.by_sport[s].roi_pct)} · ${t.by_sport[s].bets} bets` : "—"}</dd>
                    </div>
                  ))}
                  {(["moneyline", "spread"] as const).map((k) => (
                    <div key={k}>
                      <dt className="text-gray-500">{k === "moneyline" ? "Moneyline" : "Spread"}</dt>
                      <dd className="tabular-nums">{t.by_type[k].bets ? `${signedMoney(t.by_type[k].pnl)} · ${pct(t.by_type[k].roi_pct)} · ${t.by_type[k].bets} bets` : "—"}</dd>
                    </div>
                  ))}
                  <div>
                    <dt className="text-gray-500">US price vs his</dt>
                    <dd className="tabular-nums">{t.slippage_cents.median == null ? "—" : `${t.slippage_cents.median > 0 ? "+" : ""}${t.slippage_cents.median}¢ median`}</dd>
                  </div>
                  <div>
                    <dt className="text-gray-500">Edge before / after fee</dt>
                    <dd className="tabular-nums">{t.edge && t.edge.bets ? `${cents(t.edge.before_fee_cents)} / ${cents(t.edge.after_fee_cents)} · ${t.edge.bets} ${t.edge.bets === 1 ? "bet" : "bets"}` : "—"}</dd>
                  </div>
                  <div>
                    <dt className="text-gray-500">Hold vs follow his sells</dt>
                    <dd className="tabular-nums">{t.follow_sells && t.follow_sells.bets ? `${signedMoney(t.follow_sells.hold_pnl)} vs ${signedMoney(t.follow_sells.pnl)}` : "—"}</dd>
                  </div>
                </dl>
                {t.skip_reasons.length > 0 && (
                  <p className="mt-3 text-xs text-gray-500">
                    Not copied: {t.skip_reasons.slice(0, 4).map((r) => `${r.count} ${REASONS[r.reason] ?? r.reason.toLowerCase()}`).join(", ")}
                  </p>
                )}
              </Card>
            ))}
          </div>

          {archived.length > 0 && (
            <details className="mt-4 rounded-lg border border-gray-200 bg-white p-4 text-sm">
              <summary className="cursor-pointer font-medium text-gray-900">Archived: {archived.map((t) => t.name).join(", ")}</summary>
              <p className="mt-2 text-gray-600">No longer tracked. Every paper bet is kept and shown here as it stood.</p>
              <ul className="mt-3 space-y-2">
                {archived.map((t) => (
                  <li key={t.wallet} className="tabular-nums">
                    <span className="text-gray-900">{t.name}</span>
                    <span className="text-gray-600">
                      {" "}· {t.closed.bets} closed bets · <span className={pnlClass(t.closed.pnl)}>{signedMoney(t.closed.pnl)}</span> ({pct(t.closed.roi_pct)})
                      {t.closed.bets ? ` · won ${Math.round((100 * t.closed.wins) / t.closed.bets)}%` : ""}
                      {t.duplicate_lots_ignored ? ` · ${t.duplicate_lots_ignored} duplicate lots not counted` : ""}
                      {t.started_at ? ` · since ${when(t.started_at)}` : ""}
                    </span>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </Page>
  );
}
