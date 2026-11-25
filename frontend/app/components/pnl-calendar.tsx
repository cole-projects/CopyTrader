"use client";

import { useEffect, useMemo, useState } from "react";
import type { ClosedPosition, Position } from "@/lib/api";
import { Card, parseUtc, pnlClass, signedMoney } from "./ui";

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

const DAY_NOTES: Record<string, string> = {
  "2026-11-08": "New Kelly model",
  "2026-11-21": "Live: skip under 30¢",
  "2026-11-24": "Live: $3 trades",
};

function localDayKey(date: Date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function dayKey(iso: string | null | undefined) {
  if (!iso) return null;
  const date = parseUtc(iso);
  if (Number.isNaN(date.getTime())) return null;
  return localDayKey(date);
}

function monthLabel(year: number, month: number) {
  return new Date(year, month, 1).toLocaleString(undefined, { month: "long", year: "numeric" });
}

export function PnlCalendar({
  trades,
  openPositions = [],
}: {
  trades: ClosedPosition[];
  openPositions?: Position[];
}) {
  const [cursor, setCursor] = useState<{ year: number; month: number } | null>(null);

  useEffect(() => {
    const today = new Date();
    setCursor({ year: today.getFullYear(), month: today.getMonth() });
  }, []);

  const byDay = useMemo(() => {
    const totals = new Map<string, number>();
    for (const trade of trades) {
      const key = dayKey(trade.opened_at);
      if (!key) continue;
      totals.set(key, (totals.get(key) || 0) + (trade.pnl || 0));
    }
    for (const position of openPositions) {
      const key = dayKey(position.opened_at);
      if (!key) continue;
      totals.set(key, (totals.get(key) || 0) + (position.unrealized_pnl || 0));
    }
    return totals;
  }, [trades, openPositions]);

  if (!cursor) {
    return (
      <Card
        title="P&L by day"
        description="Each lot counts on the day it opened. Open lots use the live mark, so that day's total moves until they close."
      >
        <p className="text-sm text-gray-500">Loading…</p>
      </Card>
    );
  }

  const todayKey = localDayKey(new Date());
  const first = new Date(cursor.year, cursor.month, 1);
  const daysInMonth = new Date(cursor.year, cursor.month + 1, 0).getDate();
  const cells: Array<number | null> = [
    ...Array.from({ length: first.getDay() }, () => null),
    ...Array.from({ length: daysInMonth }, (_, index) => index + 1),
  ];
  while (cells.length % 7 !== 0) cells.push(null);

  return (
    <Card
      title="P&L by day"
      description="Each lot counts on the day it opened. Open lots use the live mark, so that day's total moves until they close."
    >
      <div className="mb-3 flex items-center justify-between">
        <button
          type="button"
          onClick={() =>
            setCursor((current) =>
              current == null
                ? current
                : current.month === 0
                  ? { year: current.year - 1, month: 11 }
                  : { year: current.year, month: current.month - 1 }
            )
          }
          className="rounded-md px-2 py-1 text-sm text-gray-600 hover:bg-gray-100"
          aria-label="Previous month"
        >
          ‹
        </button>
        <p className="text-sm font-medium text-gray-900">{monthLabel(cursor.year, cursor.month)}</p>
        <button
          type="button"
          onClick={() =>
            setCursor((current) =>
              current == null
                ? current
                : current.month === 11
                  ? { year: current.year + 1, month: 0 }
                  : { year: current.year, month: current.month + 1 }
            )
          }
          className="rounded-md px-2 py-1 text-sm text-gray-600 hover:bg-gray-100"
          aria-label="Next month"
        >
          ›
        </button>
      </div>
      <div className="grid grid-cols-7 gap-px overflow-hidden rounded-lg border border-gray-200 bg-gray-200">
        {WEEKDAYS.map((day) => (
          <div key={day} className="bg-gray-50 px-1 py-2 text-center text-[11px] font-medium text-gray-500">
            {day}
          </div>
        ))}
        {cells.map((day, index) => {
          if (day == null) {
            return <div key={`empty-${index}`} className="min-h-[5.25rem] bg-white" />;
          }
          const key = `${cursor.year}-${String(cursor.month + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
          const pnl = byDay.get(key);
          const note = DAY_NOTES[key];
          const isToday = key === todayKey;
          return (
            <div
              key={key}
              className={`min-h-[5.25rem] bg-white px-1.5 py-1.5 ${isToday ? "ring-1 ring-inset ring-gray-900" : ""}`}
            >
              <p className="text-xs text-gray-500">{day}</p>
              {pnl != null ? (
                <p className={`mt-1 text-xs font-semibold tabular-nums leading-tight ${pnlClass(pnl)}`}>
                  {signedMoney(pnl)}
                </p>
              ) : null}
              {note ? (
                <p className="mt-1 text-[10px] leading-tight text-gray-500">{note}</p>
              ) : null}
            </div>
          );
        })}
      </div>
    </Card>
  );
}
