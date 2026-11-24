"use client";

import { useEffect, useState } from "react";
import { getSportsReport, type Sport, type SportScore, type SportTotals, type SportsReport } from "../lib/api";
import { CumulativePnlChart, SPORT_COLORS, SPORT_LABEL } from "../components/cumulative-pnl-chart";
import { Card, Empty, Page, money, pnlClass, signedMoney, when } from "../components/ui";

const SPORTS: Sport[] = ["nba", "nfl"];
const BAND_TEXT: Record<string, string> = {
  Bad: "text-red-600",
  Fair: "text-amber-600",
  Good: "text-green-600",
  Great: "text-emerald-700",
};

function pct(value: number | null | undefined) {
  return value == null ? "—" : `${value > 0 ? "+" : ""}${value}%`;
}

function SportName({ sport }: { sport: Sport }) {
  return (
    <span className="inline-flex items-center gap-2">
      <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: SPORT_COLORS[sport] }} />
      {SPORT_LABEL[sport]}
    </span>
  );
}

function Score({ score }: { score: SportScore | undefined | null }) {
  if (!score || score.score == null) return <span className="text-gray-500">—</span>;
  return (
    <span className="tabular-nums">
      <span className="font-medium text-gray-900">{score.score}</span>{" "}
      <span className={`font-medium ${BAND_TEXT[score.band ?? ""] ?? "text-gray-500"}`}>{score.band}</span>
      <span className="text-gray-500"> · {score.bets} bets{score.confident ? "" : ", early"}</span>
    </span>
  );
}

function ResultCells({ row }: { row: SportTotals }) {
  return (
    <>
      <td className="py-2.5 pr-4 tabular-nums">{row.bets}</td>
      <td className="py-2.5 pr-4 tabular-nums">{row.bets ? `${row.win_rate_pct}%` : "—"}</td>
      <td className={`py-2.5 pr-4 tabular-nums ${row.bets ? pnlClass(row.pnl) : "text-gray-500"}`}>
        {row.bets ? signedMoney(row.pnl) : "—"}
      </td>
      <td className="py-2.5 tabular-nums">{row.bets ? pct(row.roi_pct) : "—"}</td>
    </>
  );
}

/** "Per Polymarket (checked …)" or "Bot record", for the line under the page title. */
function sourceLine(data: SportsReport) {
  const src = data.pnl_source;
  if (!src || src.realized_source === "bot") return "P&L is the bot's own record (not checked against Polymarket yet).";
  const checked = src.reconciled_at ? ` (checked ${when(src.reconciled_at)})` : "";
  const scope = src.realized_source === "polymarket" ? `all ${src.closed_lots} lots` : `${src.confirmed_lots} of ${src.closed_lots} lots`;
  return `P&L is Polymarket's own record${checked}, fees included: ${scope} confirmed. The same figures as Account and Performance.`;
}

function differs(a: number | undefined, b: number) {
  return a != null && Math.abs(a - b) >= 0.005;
}

function ResultHead({ first }: { first: string }) {
  return (
    <thead className="text-xs text-gray-500">
      <tr>
        <th className="py-2 pr-4 font-medium">{first}</th>
        <th className="py-2 pr-4 font-medium">Bets</th>
        <th className="py-2 pr-4 font-medium">Won</th>
        <th className="py-2 pr-4 font-medium">P&L</th>
        <th className="py-2 font-medium">Return</th>
      </tr>
    </thead>
  );
}

export default function SportsPage() {
  const [data, setData] = useState<SportsReport | null>(null);
  const [failed, setFailed] = useState(false);
  const [showDays, setShowDays] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const load = () =>
      getSportsReport()
        .then((next) => !cancelled && (setData(next), setFailed(false)))
        .catch(() => !cancelled && setFailed(true));
    load();
    const timer = setInterval(load, 30000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);

  if (!data) {
    return (
      <Page title="NBA vs NFL" subtitle="Live copies since Nov 8, split by sport.">
        <Empty>{failed ? "Could not load the sports report." : "Loading…"}</Empty>
      </Page>
    );
  }

  const him = data.his_score[0]?.by_sport ?? null;
  return (
    <Page title="NBA vs NFL" subtitle={`Live copies since Nov 8, split by sport. Closed trades only; refreshes every 30 seconds. ${sourceLine(data)}`}>
      <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-2">
        {SPORTS.map((sport) => {
          const s = data.sports[sport];
          return (
            <section key={sport} className="rounded-xl border border-gray-200 bg-white p-5 sm:p-6">
              <h2 className="text-base font-semibold text-gray-900">
                <SportName sport={sport} />
              </h2>
              <p className={`mt-3 text-3xl font-semibold tracking-tight tabular-nums ${pnlClass(s.pnl)}`}>
                {signedMoney(s.pnl)}
              </p>
              <p className="mt-1 text-sm text-gray-500">
                {pct(s.roi_pct)} return on {money(s.staked)} staked
                {s.fees ? ` · ${money(s.fees)} fees included` : ""}
              </p>
              {differs(s.recorded_pnl, s.pnl) && (
                <p className="mt-1 text-xs text-gray-500">Bot recorded {signedMoney(s.recorded_pnl)} before correction</p>
              )}
              <dl className="mt-4 grid grid-cols-3 gap-2 text-xs">
                <div>
                  <dt className="text-gray-500">Won</dt>
                  <dd className="mt-0.5 text-sm font-medium tabular-nums text-gray-900">
                    {s.bets ? `${s.wins} of ${s.bets}` : "—"}
                  </dd>
                </div>
                <div>
                  <dt className="text-gray-500">Avg price</dt>
                  <dd className="mt-0.5 text-sm font-medium tabular-nums text-gray-900">
                    {s.avg_entry_cents == null ? "—" : `${s.avg_entry_cents}¢`}
                  </dd>
                </div>
                <div>
                  <dt className="text-gray-500">Open now</dt>
                  <dd className="mt-0.5 text-sm font-medium tabular-nums text-gray-900">
                    {s.open_positions ? `${s.open_positions} (${money(s.open_cost)})` : "0"}
                  </dd>
                </div>
              </dl>
            </section>
          );
        })}
      </div>

      <Card title="P&L over time" description="Running total of closed trades by sport. Hover for each day.">
        <CumulativePnlChart daily={data.daily} />
        <button type="button" onClick={() => setShowDays((open) => !open)} className="mt-3 text-sm text-gray-600 underline">
          {showDays ? "Hide daily table" : "Show as a table"}
        </button>
        {showDays && (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full min-w-[360px] text-left text-sm">
              <thead className="text-xs text-gray-500">
                <tr>
                  <th className="py-2 pr-4 font-medium">Day</th>
                  <th className="py-2 pr-4 font-medium">NBA</th>
                  <th className="py-2 font-medium">NFL</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {[...data.daily].reverse().map((day) => (
                  <tr key={day.date}>
                    <td className="py-2 pr-4 text-gray-900">{day.date}</td>
                    <td className={`py-2 pr-4 tabular-nums ${pnlClass(day.nba)}`}>{signedMoney(day.nba)}</td>
                    <td className={`py-2 tabular-nums ${pnlClass(day.nfl)}`}>{signedMoney(day.nfl)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card title="Moneyline vs spread" description="Moneyline = pick the winner. Spread = win by more (or lose by less) than the line.">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[440px] text-left text-sm">
            <ResultHead first="Bet type" />
            <tbody className="divide-y divide-gray-100">
              {SPORTS.flatMap((sport) =>
                (["moneyline", "spread"] as const).map((kind) => (
                  <tr key={`${sport}-${kind}`}>
                    <td className="py-2.5 pr-4 text-gray-900">
                      <SportName sport={sport} /> <span className="text-gray-500">{kind}</span>
                    </td>
                    <ResultCells row={data.sports[sport].by_type[kind]} />
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="By price paid" description="How each price range has done. Under 30¢ is now skipped by the live floor (from Nov 21).">
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          {SPORTS.map((sport) => (
            <div key={sport} className="overflow-x-auto">
              <p className="mb-1 text-sm font-medium text-gray-900">
                <SportName sport={sport} />
              </p>
              <table className="w-full min-w-[360px] text-left text-sm">
                <ResultHead first="Price" />
                <tbody className="divide-y divide-gray-100">
                  {data.sports[sport].by_price.map((band) => (
                    <tr key={band.label}>
                      <td className="py-2.5 pr-4 text-gray-900">{band.label}</td>
                      <ResultCells row={band} />
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}
        </div>
      </Card>

      <Card
        title="Scores and delay cost by sport"
        description="Trader score (300–850): price paid vs the price at tip-off. Delay cost: what your copies lost by paying more than he did."
      >
        <div className="overflow-x-auto">
          <table className="w-full min-w-[520px] text-left text-sm">
            <thead className="text-xs text-gray-500">
              <tr>
                <th className="py-2 pr-4 font-medium">Sport</th>
                <th className="py-2 pr-4 font-medium">His score (14 days)</th>
                <th className="py-2 pr-4 font-medium">Your score</th>
                <th className="py-2 font-medium">Delay cost</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {SPORTS.map((sport) => {
                const delay = data.delay?.[sport];
                return (
                  <tr key={sport}>
                    <td className="py-2.5 pr-4 text-gray-900">
                      <SportName sport={sport} />
                    </td>
                    <td className="py-2.5 pr-4">
                      <Score score={him?.[sport]} />
                    </td>
                    <td className="py-2.5 pr-4">
                      <Score score={data.your_score?.[sport]} />
                    </td>
                    <td className="py-2.5 tabular-nums">
                      {delay && delay.bets ? `${money(delay.delay_cost)} over ${delay.bets} bets` : "—"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-xs text-gray-500">
          {data.refreshing && !data.scores_updated_at
            ? "Scores are being built. This takes about a minute the first time."
            : data.scores_updated_at
              ? `Scores updated ${new Date(data.scores_updated_at).toLocaleString()}.`
              : ""}
        </p>
      </Card>
    </Page>
  );
}
