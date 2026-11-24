"use client";

import { useEffect, useState } from "react";
import {
  getTraderReport,
  refreshTraderReport,
  type ClvMeter,
  type TraderReportResponse,
} from "../lib/api";
import { Button, Card, Empty, Stat, money, pnlClass, signedMoney } from "./ui";

/** Score bands, same as backend/app/services/trader_report.py. */
const MIN = 300;
const MAX = 850;
const BANDS = [
  { from: 300, to: 550, label: "Bad", color: "#ef4444" },
  { from: 550, to: 650, label: "Fair", color: "#f59e0b" },
  { from: 650, to: 750, label: "Good", color: "#22c55e" },
  { from: 750, to: 850, label: "Great", color: "#059669" },
];
const BAND_TEXT: Record<string, string> = {
  Bad: "text-red-600",
  Fair: "text-amber-600",
  Good: "text-green-600",
  Great: "text-emerald-700",
};

function point(score: number, radius: number) {
  const angle = Math.PI * (1 - (score - MIN) / (MAX - MIN)); // 300 = left, 850 = right
  return { x: 100 + radius * Math.cos(angle), y: 100 - radius * Math.sin(angle) };
}

function arc(from: number, to: number, radius: number) {
  const a = point(from, radius);
  const b = point(to, radius);
  return `M ${a.x} ${a.y} A ${radius} ${radius} 0 0 1 ${b.x} ${b.y}`;
}

function Gauge({ score }: { score: number | null }) {
  const needle = score == null ? null : point(Math.min(MAX, Math.max(MIN, score)), 62);
  return (
    <svg viewBox="0 0 200 112" className="w-full max-w-[240px]" role="img" aria-label={`Score ${score ?? "not available"}`}>
      {BANDS.map((band) => (
        <path key={band.label} d={arc(band.from, band.to, 80)} stroke={band.color} strokeWidth="16" fill="none" />
      ))}
      {needle && (
        <>
          <line x1="100" y1="100" x2={needle.x} y2={needle.y} stroke="#111827" strokeWidth="4" strokeLinecap="round" />
          <circle cx="100" cy="100" r="6" fill="#111827" />
        </>
      )}
      <text x="18" y="111" fontSize="9" fill="#6b7280" textAnchor="middle">300</text>
      <text x="182" y="111" fontSize="9" fill="#6b7280" textAnchor="middle">850</text>
    </svg>
  );
}

function cents(value: number | null | undefined) {
  if (value == null) return "—";
  return `${value > 0 ? "+" : ""}${value.toFixed(2)}¢`;
}

function Meter({ title, meter }: { title: string; meter: ClvMeter }) {
  if (meter.error) {
    return (
      <div className="rounded-xl border border-gray-200 p-5">
        <p className="text-sm font-medium text-gray-900">{title}</p>
        <p className="mt-2 text-sm text-red-600">{meter.error}</p>
      </div>
    );
  }
  const skippedInGame = meter.skipped?.in_game ?? 0;
  return (
    <div className="flex flex-col items-center rounded-xl border border-gray-200 p-5 text-center">
      <p className="text-sm font-medium text-gray-900">{title}</p>
      <Gauge score={meter.score} />
      <p className="text-3xl font-semibold tabular-nums text-gray-900">{meter.score ?? "—"}</p>
      <p className={`text-sm font-semibold ${meter.band ? BAND_TEXT[meter.band] : "text-gray-500"}`}>
        {meter.band ?? "Not enough bets yet"}
        {meter.band && !meter.confident && <span className="font-normal text-gray-500"> · early read</span>}
      </p>
      <dl className="mt-4 grid w-full grid-cols-3 gap-2 text-left text-xs">
        <div>
          <dt className="text-gray-500">vs close</dt>
          <dd className="mt-0.5 text-sm font-medium tabular-nums text-gray-900">{cents(meter.avg_clv_cents)}</dd>
        </div>
        <div>
          <dt className="text-gray-500">Beat close</dt>
          <dd className="mt-0.5 text-sm font-medium tabular-nums text-gray-900">
            {meter.beat_close_pct == null ? "—" : `${meter.beat_close_pct}%`}
          </dd>
        </div>
        <div>
          <dt className="text-gray-500">Bets</dt>
          <dd className="mt-0.5 text-sm font-medium tabular-nums text-gray-900">{meter.bets}</dd>
        </div>
      </dl>
      <p className="mt-3 text-xs text-gray-500">
        {meter.window_days ? `Last ${meter.window_days} days, ` : "Since Nov 8, "}
        pre-game NBA/NFL bets only
        {skippedInGame ? ` (${skippedInGame} in-game left out)` : ""}.
      </p>
    </div>
  );
}

function shortWallet(wallet: string) {
  return `${wallet.slice(0, 6)}…${wallet.slice(-4)}`;
}

export function TraderReportCards() {
  const [data, setData] = useState<TraderReportResponse | null>(null);
  const [failed, setFailed] = useState(false);
  const [showBets, setShowBets] = useState(false);

  const [poll, setPoll] = useState(0); // bump to (re)start polling after "Update"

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

  if (!report) {
    return (
      <Card title="Trader score" description="Closing line value: did the price beat the price at tip-off?" action={refresh}>
        <Empty>
          {failed
            ? "Could not load the report."
            : data?.error || "Building the report from his recent bets. This takes about a minute the first time."}
        </Empty>
      </Card>
    );
  }

  const slip = report.slippage;
  return (
    <>
      <Card
        title="Trader score"
        description="Closing line value, scored 300–850 like a credit score. It compares the price paid with the price right at tip-off. Beating the close again and again is skill; win/loss on a few dozen bets is mostly luck."
        action={refresh}
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          {report.traders.map((trader) => (
            <Meter key={trader.wallet} title={`Him · ${trader.nickname || shortWallet(trader.wallet)}`} meter={trader} />
          ))}
          <Meter title="Your copies" meter={report.us} />
        </div>
        <p className="mt-4 text-xs text-gray-500">
          Great 750+ (beats the close by 1.5¢+) · Good 650–749 · Fair 550–649 (about even with the close) · Bad under 550.
          Updated {new Date(report.generated_at).toLocaleString()}.
        </p>
      </Card>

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
