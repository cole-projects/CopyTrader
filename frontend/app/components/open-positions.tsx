"use client";

import { useState } from "react";
import type { Position } from "@/lib/api";
import { Button, Empty, money, signedMoney, pnlClass } from "./ui";
import { CollapsibleCard } from "./collapsible-card";

export function OpenPositionsCard({
  positions,
  description,
  empty,
  mode,
  onClose,
}: {
  positions: Position[];
  description: string;
  empty: string;
  mode: "live" | "paper";
  onClose: (position: Position) => Promise<void>;
}) {
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [closingId, setClosingId] = useState<string | null>(null);

  const sameMarketCount = (position: Position) => {
    const key = position.slug || position.market;
    return positions.filter((row) => (row.slug || row.market) === key).length;
  };

  const handleConfirm = async (position: Position) => {
    setClosingId(position.id);
    try {
      await onClose(position);
      setConfirmId(null);
    } finally {
      setClosingId(null);
    }
  };

  return (
    <CollapsibleCard
      title="Open positions"
      description={description}
      count={positions.length}
    >
      {positions.length === 0 ? (
        <Empty>{empty}</Empty>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-gray-100 text-left text-gray-500">
                <th className="pb-3 pr-4 font-medium">Market</th>
                <th className="pb-3 pr-4 font-medium">Side</th>
                <th className="pb-3 pr-4 text-right font-medium">Qty</th>
                <th className="pb-3 pr-4 text-right font-medium">Spent</th>
                <th className="pb-3 pr-4 text-right font-medium">Entry</th>
                <th className="pb-3 pr-4 text-right font-medium">Current</th>
                <th className="pb-3 pr-4 text-right font-medium">P&L</th>
                <th className="pb-3 text-right font-medium"> </th>
              </tr>
            </thead>
            <tbody>
              {positions.map((pos) => {
                const confirming = confirmId === pos.id;
                const closing = closingId === pos.id;
                const siblings = mode === "live" ? sameMarketCount(pos) : 1;
                return (
                  <tr key={pos.id} className="border-b border-gray-100 last:border-0">
                    <td className="py-3 pr-4">
                      <p className="font-medium text-gray-900">{pos.title || pos.market}</p>
                      <p className="text-xs text-gray-500">{pos.outcome}</p>
                      {confirming && siblings > 1 && (
                        <p className="mt-1 text-xs text-amber-800">
                          Polymarket sells this whole market, so {siblings} lots will close.
                        </p>
                      )}
                    </td>
                    <td className="py-3 pr-4 text-gray-700">{pos.side}</td>
                    <td className="py-3 pr-4 text-right tabular-nums">{pos.quantity.toFixed(2)}</td>
                    <td className="py-3 pr-4 text-right tabular-nums">{money(pos.entry_cost)}</td>
                    <td className="py-3 pr-4 text-right tabular-nums">{money(pos.entry_price, 4)}</td>
                    <td className="py-3 pr-4 text-right tabular-nums">
                      {money(pos.current_price || pos.entry_price, 4)}
                    </td>
                    <td className={`py-3 pr-4 text-right tabular-nums font-medium ${pnlClass(pos.unrealized_pnl)}`}>
                      {signedMoney(pos.unrealized_pnl)}
                    </td>
                    <td className="py-3 text-right">
                      {confirming ? (
                        <div className="flex justify-end gap-2">
                          <Button
                            variant="danger"
                            disabled={closing}
                            onClick={() => void handleConfirm(pos)}
                          >
                            {closing ? "Closing…" : "Confirm"}
                          </Button>
                          <Button
                            variant="ghost"
                            disabled={closing}
                            onClick={() => setConfirmId(null)}
                          >
                            Cancel
                          </Button>
                        </div>
                      ) : (
                        <Button
                          variant="secondary"
                          disabled={closingId != null}
                          onClick={() => setConfirmId(pos.id)}
                        >
                          Close
                        </Button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </CollapsibleCard>
  );
}
