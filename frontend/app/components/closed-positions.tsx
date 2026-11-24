"use client";

import { Fragment, useState, type ReactNode } from "react";
import type { ClosedPosition } from "@/lib/api";
import { CollapsibleCard } from "./collapsible-card";
import { money, signedMoney, pnlClass, when } from "./ui";

/** Polymarket's figure differs from what the bot recorded for this lot. */
function corrected(trade: ClosedPosition) {
  return trade.pnl_source === "polymarket" && trade.recorded_pnl != null && Math.abs(trade.pnl - trade.recorded_pnl) >= 0.005;
}

export function ClosedPositionsCard({
  trades,
  description = "Tap a trade for the market, contracts, and what you spent. Spent is the fill cost from your stake at the time.",
  empty = "No closed trades yet.",
}: {
  trades: ClosedPosition[];
  description?: string;
  empty?: string;
}) {
  const [openTradeId, setOpenTradeId] = useState<string | null>(null);

  return (
    <CollapsibleCard
      title="Closed positions"
      description={description}
      count={trades.length}
    >
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-gray-100 text-left text-gray-500">
              <th className="pb-3 pr-3 font-medium">#</th>
              <th className="pb-3 pr-4 font-medium">Market</th>
              <th className="pb-3 pr-4 text-right font-medium">Qty</th>
              <th className="pb-3 pr-4 text-right font-medium">Spent</th>
              <th className="pb-3 text-right font-medium">P&L</th>
            </tr>
          </thead>
          <tbody>
            {trades.length === 0 ? (
              <tr>
                <td className="py-6 pr-4 text-sm text-gray-500" colSpan={5}>
                  {empty}
                </td>
              </tr>
            ) : (
              trades.map((trade) => {
                const open = openTradeId === trade.id;
                return (
                  <Fragment key={trade.id}>
                    <tr
                      className="cursor-pointer border-b border-gray-100 last:border-0 hover:bg-gray-50"
                      onClick={() => setOpenTradeId(open ? null : trade.id)}
                      onKeyDown={(event) => {
                        if (event.key === "Enter" || event.key === " ") {
                          event.preventDefault();
                          setOpenTradeId(open ? null : trade.id);
                        }
                      }}
                      tabIndex={0}
                      aria-expanded={open}
                    >
                      <td className="py-3 pr-3 tabular-nums text-gray-500">
                        {trade.close_number != null ? trade.close_number : "—"}
                      </td>
                      <td className="py-3 pr-4">
                        <p className="font-medium text-gray-900">{trade.title || trade.market}</p>
                        <p className="text-xs text-gray-500">
                          {trade.outcome}
                          {trade.closed_at ? ` · ${when(trade.closed_at)}` : ""}
                        </p>
                      </td>
                      <td className="py-3 pr-4 text-right tabular-nums">
                        {(trade.quantity || 0).toFixed(2)}
                      </td>
                      <td className="py-3 pr-4 text-right tabular-nums font-medium">
                        {money(trade.entry_cost)}
                      </td>
                      <td className={`py-3 text-right tabular-nums font-medium ${pnlClass(trade.pnl)}`}>
                        {signedMoney(trade.pnl)}
                        {corrected(trade) && (
                          <span className="block text-xs font-normal text-gray-500">bot had {signedMoney(trade.recorded_pnl)}</span>
                        )}
                      </td>
                    </tr>
                    {open && (
                      <tr className="border-b border-gray-100 last:border-0 bg-gray-50">
                        <td colSpan={5} className="px-1 py-3">
                          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                            <TradeFact
                              label="Close #"
                              value={trade.close_number != null ? String(trade.close_number) : "—"}
                            />
                            <TradeFact label="Spent" value={money(trade.entry_cost)} />
                            <TradeFact label="Contracts" value={(trade.quantity || 0).toFixed(2)} />
                            <TradeFact label="Entry" value={money(trade.entry_price, 4)} />
                            <TradeFact label="Exit" value={money(trade.exit_price, 4)} />
                            <TradeFact label="Payout" value={money(trade.exit_value)} />
                            <TradeFact
                              label={trade.pnl_source === "polymarket" ? "P&L (Polymarket)" : "P&L"}
                              value={<span className={pnlClass(trade.pnl)}>{signedMoney(trade.pnl)}</span>}
                            />
                            {trade.pnl_source === "polymarket" && (
                              <TradeFact label="Bot recorded" value={signedMoney(trade.recorded_pnl)} />
                            )}
                            {trade.fees != null && trade.fees > 0 && <TradeFact label="Fees" value={money(trade.fees)} />}
                            <TradeFact label="Opened" value={when(trade.opened_at)} />
                            <TradeFact label="Closed" value={when(trade.closed_at)} />
                          </div>
                          {(trade.slug || trade.side) && (
                            <p className="mt-3 text-xs text-gray-500">
                              {trade.side ? `${trade.side} · ` : ""}
                              {trade.slug || ""}
                            </p>
                          )}
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </CollapsibleCard>
  );
}

function TradeFact({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div>
      <p className="text-xs text-gray-500">{label}</p>
      <p className="mt-0.5 text-sm font-medium text-gray-900">{value}</p>
    </div>
  );
}
