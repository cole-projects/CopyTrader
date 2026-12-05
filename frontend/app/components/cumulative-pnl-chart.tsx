"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import type { Sport } from "../lib/api";
import { signedMoney } from "./ui";

/** Categorical slots 1 and 2 of the validated default palette (dataviz skill): NBA blue, NFL orange. */
export const SPORT_COLORS: Record<Sport, string> = { nba: "#2a78d6", nfl: "#eb6834" };
export const SPORT_LABEL: Record<Sport, string> = { nba: "NBA", nfl: "NFL" };
const SPORTS: Sport[] = ["nba", "nfl"];

const H = 260;
const PAD = { top: 16, right: 64, bottom: 28, left: 52 };

function niceStep(range: number) {
  const raw = range / 4;
  const power = 10 ** Math.floor(Math.log10(raw || 1));
  const n = raw / power;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * power;
}

function shortDate(iso: string) {
  const [, m, d] = iso.split("-").map(Number);
  return `${m}/${d}`;
}

/** Running total of each sport's daily P&L, one point per day. */
export function CumulativePnlChart({
  daily,
}: {
  daily: ({ date: string; running?: Record<Sport, number> } & Record<Sport, number>)[];
}) {
  const wrap = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState<number | null>(null);
  const [W, setW] = useState(760); // drawn at the real width so text stays 11px on phones

  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const observer = new ResizeObserver(([entry]) => setW(Math.max(300, Math.round(entry.contentRect.width))));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const points = useMemo(() => {
    const totals: Record<Sport, number> = { nba: 0, nfl: 0 };
    return daily.map((day) => {
      // The API's running total is summed before rounding; fall back to adding the rounded days.
      for (const sport of SPORTS) totals[sport] = day.running?.[sport] ?? Math.round((totals[sport] + day[sport]) * 100) / 100;
      return { date: day.date, nba: totals.nba, nfl: totals.nfl, dayNba: day.nba, dayNfl: day.nfl };
    });
  }, [daily]);

  if (points.length === 0) return <p className="text-sm text-gray-500">No closed trades yet.</p>;

  const values = points.flatMap((p) => [p.nba, p.nfl, 0]);
  const step = niceStep(Math.max(...values) - Math.min(...values) || 10);
  const lo = Math.floor(Math.min(...values) / step) * step;
  const hi = Math.ceil(Math.max(...values) / step) * step;
  const ticks: number[] = [];
  for (let v = lo; v <= hi + step / 2; v += step) ticks.push(Math.round(v * 100) / 100);

  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + (points.length === 1 ? plotW / 2 : (i / (points.length - 1)) * plotW);
  const y = (v: number) => PAD.top + ((hi - v) / (hi - lo || 1)) * plotH;
  const path = (sport: Sport) => points.map((p, i) => `${i ? "L" : "M"} ${x(i)} ${y(p[sport])}`).join(" ");
  const labelEvery = Math.max(1, Math.ceil(points.length / Math.max(2, Math.floor(plotW / 70))));

  // End labels: keep them apart if the two lines finish close together.
  const last = points[points.length - 1];
  let endY = { nba: y(last.nba), nfl: y(last.nfl) };
  if (Math.abs(endY.nba - endY.nfl) < 14) {
    const mid = (endY.nba + endY.nfl) / 2;
    const up: Sport = last.nba >= last.nfl ? "nba" : "nfl";
    endY = up === "nba" ? { nba: mid - 7, nfl: mid + 7 } : { nba: mid + 7, nfl: mid - 7 };
  }

  const onMove = (event: React.PointerEvent) => {
    const box = wrap.current?.getBoundingClientRect();
    if (!box) return;
    const px = ((event.clientX - box.left) / box.width) * W;
    const i = Math.round(((px - PAD.left) / plotW) * (points.length - 1));
    setHover(Math.min(points.length - 1, Math.max(0, i)));
  };

  const active = hover == null ? null : points[hover];

  return (
    <div>
      <div className="mb-3 flex flex-wrap gap-4 text-sm text-gray-700" aria-hidden="true">
        {SPORTS.map((sport) => (
          <span key={sport} className="inline-flex items-center gap-2">
            <span className="inline-block h-0.5 w-4 rounded" style={{ background: SPORT_COLORS[sport] }} />
            {SPORT_LABEL[sport]}
          </span>
        ))}
      </div>
      <div ref={wrap} className="relative" onPointerMove={onMove} onPointerLeave={() => setHover(null)}>
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full touch-none" role="img"
          aria-label={`Cumulative P&L since the strategy start: NBA ${signedMoney(last.nba)}, NFL ${signedMoney(last.nfl)}`}>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={PAD.left} x2={W - PAD.right} y1={y(t)} y2={y(t)} stroke={t === 0 ? "#9ca3af" : "#eef0f2"} strokeWidth="1" />
              <text x={PAD.left - 8} y={y(t) + 4} fontSize="11" fill="#6b7280" textAnchor="end">
                {t < 0 ? `-$${Math.abs(t)}` : `$${t}`}
              </text>
            </g>
          ))}
          {points.map((p, i) =>
            i % labelEvery === 0 || i === points.length - 1 ? (
              <text key={p.date} x={x(i)} y={H - 8} fontSize="11" fill="#6b7280" textAnchor="middle">
                {shortDate(p.date)}
              </text>
            ) : null,
          )}
          {active && hover != null && (
            <line x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={PAD.top + plotH} stroke="#d1d5db" strokeWidth="1" />
          )}
          {SPORTS.map((sport) => (
            <path key={sport} d={path(sport)} fill="none" stroke={SPORT_COLORS[sport]} strokeWidth="2"
              strokeLinejoin="round" strokeLinecap="round" />
          ))}
          {SPORTS.map((sport) => (
            <text key={sport} x={W - PAD.right + 8} y={endY[sport] + 4} fontSize="11" fill="#374151">
              {SPORT_LABEL[sport]} {signedMoney(last[sport], 0)}
            </text>
          ))}
          {active && hover != null &&
            SPORTS.map((sport) => (
              <circle key={sport} cx={x(hover)} cy={y(active[sport])} r="4.5" fill={SPORT_COLORS[sport]}
                stroke="#ffffff" strokeWidth="2" />
            ))}
        </svg>
        {active && hover != null && (
          <div
            className="pointer-events-none absolute top-2 rounded-lg border border-gray-200 bg-white px-3 py-2 text-xs shadow-sm"
            style={x(hover) > W / 2 ? { right: `${100 - (x(hover) / W) * 100 + 2}%` } : { left: `${(x(hover) / W) * 100 + 2}%` }}
          >
            <p className="font-medium text-gray-900">{shortDate(active.date)}</p>
            {SPORTS.map((sport) => (
              <p key={sport} className="mt-1 flex items-center gap-2 tabular-nums text-gray-700">
                <span className="inline-block h-2 w-2 rounded-full" style={{ background: SPORT_COLORS[sport] }} />
                {SPORT_LABEL[sport]} {signedMoney(active[sport])}
                <span className="text-gray-500">({signedMoney(sport === "nba" ? active.dayNba : active.dayNfl)} that day)</span>
              </p>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
