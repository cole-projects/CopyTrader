import type { PreviousStrategy } from "../lib/api";
import { money, pnlClass, signedMoney } from "./ui";

export function shortDay(iso: string | undefined) {
  if (!iso) return "";
  const d = new Date(/[zZ]$|[+-]\d{2}:\d{2}$/.test(iso) ? iso : `${iso}Z`);
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

/** An earlier strategy's results, as they stood when the scoreboard moved on to the next trader. */
export function PreviousResults({ s, kind }: { s: PreviousStrategy; kind: "live" | "paper" }) {
  const source =
    kind === "paper" ? "simulated" : s.realized_source && s.realized_source !== "bot" ? "per Polymarket" : "bot record";
  const roi = s.staked ? ` · ${((100 * s.realized_pnl) / s.staked).toFixed(1)}% return` : "";
  return (
    <div className="rounded-xl border border-gray-200 p-5 sm:col-span-2">
      <p className="text-sm font-medium text-gray-900">
        {s.name} · {kind === "live" ? "live copies" : "paper copies"}
      </p>
      <p className="text-xs text-gray-500">
        {shortDay(s.start)} – {shortDay(s.end)} · {kind === "live" ? "real money" : "paper"} · saved when the trader
        changed
      </p>
      <dl className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-4">
        <div>
          <dt className="text-xs text-gray-500">Total P&amp;L</dt>
          <dd className={`mt-1 text-xl font-semibold tabular-nums ${pnlClass(s.realized_pnl)}`}>{signedMoney(s.realized_pnl)}</dd>
          <dd className="text-xs text-gray-500">
            {source}
            {roi}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-gray-500">Win rate</dt>
          <dd className="mt-1 text-xl font-semibold tabular-nums text-gray-900">{s.closed ? `${s.win_rate_pct}%` : "—"}</dd>
          <dd className="text-xs text-gray-500">
            {s.winning_trades} of {s.closed} closed
          </dd>
        </div>
        <div>
          <dt className="text-xs text-gray-500">Trades</dt>
          <dd className="mt-1 text-xl font-semibold tabular-nums text-gray-900">{s.trades}</dd>
          <dd className="text-xs text-gray-500">{money(s.staked)} staked</dd>
        </div>
        <div>
          <dt className="text-xs text-gray-500">Fees</dt>
          <dd className="mt-1 text-xl font-semibold tabular-nums text-gray-900">{s.fees == null ? "—" : money(s.fees)}</dd>
          <dd className="text-xs text-gray-500">{s.fees == null ? "included in P&L" : "Polymarket fees paid"}</dd>
        </div>
      </dl>
    </div>
  );
}
