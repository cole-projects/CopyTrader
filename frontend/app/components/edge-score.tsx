import type { EdgeNumbers } from "../lib/api";

/**
 * Trader score: cents per share gained vs the final price before the game, after the Polymarket US
 * fee. Above 0 means copying beats the fee. Same numbers and verdict on Account, Sports and Traders.
 */

export const LIVE_TRIAL_BETS = 100; // go-live rule: 100+ bets and the whole 90% range above 0
const MIN_BETS_FOR_VERDICT = 10;
const SCALE_CENTS = 3; // the bar runs from −3¢ to +3¢

type Tone = "good" | "bad" | "warn" | "none";

export function cents(value: number | null | undefined, digits = 2) {
  if (value == null) return "—";
  const sign = value > 0 ? "+" : value < 0 ? "−" : "";
  return `${sign}${Math.abs(value).toFixed(digits)}¢`;
}

export function verdict(edge: EdgeNumbers | null | undefined): { label: string; tone: Tone; icon: string } {
  if (!edge || edge.after_fee_cents == null || edge.bets < MIN_BETS_FOR_VERDICT) {
    return { label: "Not enough bets yet", tone: "none", icon: "…" };
  }
  if (edge.low_cents != null && edge.low_cents > 0) {
    return edge.bets >= LIVE_TRIAL_BETS
      ? { label: "Beats the fee", tone: "good", icon: "✓" }
      : { label: "Beats the fee so far", tone: "good", icon: "✓" };
  }
  if (edge.high_cents != null && edge.high_cents < 0) {
    return { label: "Loses to the fee", tone: "bad", icon: "✕" };
  }
  return edge.after_fee_cents > 0
    ? { label: "Ahead of the fee, not proven yet", tone: "warn", icon: "~" }
    : { label: "Behind the fee, not proven yet", tone: "warn", icon: "~" };
}

const PILL: Record<Tone, string> = {
  good: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  bad: "bg-red-50 text-red-800 ring-red-200",
  warn: "bg-amber-50 text-amber-800 ring-amber-200",
  none: "bg-gray-50 text-gray-600 ring-gray-200",
};
const DOT: Record<Tone, string> = { good: "#059669", bad: "#dc2626", warn: "#d97706", none: "#9ca3af" };

export function VerdictPill({ edge, small = false }: { edge: EdgeNumbers | null | undefined; small?: boolean }) {
  const v = verdict(edge);
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full font-medium ring-1 ring-inset ${PILL[v.tone]} ${
        small ? "px-2 py-0.5 text-xs" : "px-2.5 py-1 text-sm"
      }`}
    >
      <span aria-hidden="true">{v.icon}</span>
      {v.label}
    </span>
  );
}

function pos(value: number) {
  const clamped = Math.max(-SCALE_CENTS, Math.min(SCALE_CENTS, value));
  return ((clamped + SCALE_CENTS) / (2 * SCALE_CENTS)) * 100; // % across the track
}

/** Break-even in the middle, the trader's after-fee edge as a dot, the 90% range as a band behind it. */
export function EdgeBar({ edge }: { edge: EdgeNumbers }) {
  const after = edge.after_fee_cents;
  const tone = verdict(edge).tone;
  const hasRange = edge.low_cents != null && edge.high_cents != null;
  const lo = hasRange ? pos(edge.low_cents!) : 0;
  const hi = hasRange ? pos(edge.high_cents!) : 0;
  return (
    <div role="img" aria-label={`After fee ${cents(after)} per share`}>
      <div className="flex justify-between text-[11px] text-gray-400">
        <span>loses</span>
        <span>wins</span>
      </div>
      <div className="relative mx-1.5 my-1.5 h-4">
        <div className="absolute inset-x-0 top-1/2 h-0.5 -translate-y-1/2 rounded-full bg-gray-200" />
        <div className="absolute left-1/2 top-0 h-4 w-px -translate-x-1/2 bg-gray-500" />
        {hasRange && (
          <div
            className="absolute top-1/2 h-2 -translate-y-1/2 rounded-full"
            style={{ left: `${lo}%`, width: `${Math.max(hi - lo, 1.5)}%`, background: DOT[tone], opacity: 0.3 }}
            title={`90% range ${cents(edge.low_cents)} to ${cents(edge.high_cents)}`}
          />
        )}
        {after != null && (
          <div
            className="absolute top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-white"
            style={{ left: `${pos(after)}%`, background: DOT[tone] }}
            title={`${cents(after)} per share after fee`}
          />
        )}
      </div>
      <div className="flex justify-between text-[11px] tabular-nums text-gray-500">
        <span>{`−${SCALE_CENTS}¢`}</span>
        <span>break-even</span>
        <span>{`+${SCALE_CENTS}¢`}</span>
      </div>
    </div>
  );
}

export function EdgeCard({
  title,
  subtitle,
  edge,
  error,
  footnote,
  ribbon,
}: {
  title: string;
  subtitle?: string;
  edge: EdgeNumbers | null | undefined;
  error?: string;
  /** One extra line at the bottom, e.g. the paper result for a candidate. */
  footnote?: string;
  /** Gold corner ribbon, e.g. "Live" on your real-money card. */
  ribbon?: string;
}) {
  const bets = edge?.bets ?? 0;
  return (
    <div className={`relative flex flex-col overflow-hidden rounded-xl border p-5 ${ribbon ? "border-amber-300" : "border-gray-200"}`}>
      {ribbon && (
        <div
          aria-label={ribbon}
          className="pointer-events-none absolute right-[-38px] top-[14px] w-[132px] rotate-45 bg-gradient-to-r from-amber-300 via-yellow-400 to-amber-500 py-1 text-center text-[10px] font-bold uppercase tracking-[0.18em] text-amber-950 shadow-sm"
        >
          {ribbon}
        </div>
      )}
      <div className={`flex items-start justify-between gap-3 ${ribbon ? "pr-12" : ""}`}>
        <div className="min-w-0">
          <p className="truncate text-sm font-medium text-gray-900">{title}</p>
          {subtitle && <p className="text-xs text-gray-500">{subtitle}</p>}
        </div>
        <p className="shrink-0 text-xs text-gray-500">
          {bets} {bets === 1 ? "bet" : "bets"}
          {bets > 0 && bets < LIVE_TRIAL_BETS ? " · early" : ""}
        </p>
      </div>
      {error ? (
        <p className="mt-3 text-sm text-red-600">{error}</p>
      ) : !edge || edge.after_fee_cents == null ? (
        <div className="mt-3">
          <VerdictPill edge={edge} />
          <p className="mt-2 text-xs text-gray-500">No finished bets yet. The score appears once their games start.</p>
        </div>
      ) : (
        <>
          <p
            className={`mt-3 text-3xl font-semibold tabular-nums tracking-tight ${
              verdict(edge).tone === "none" ? "text-gray-400" : "text-gray-900"
            }`}
          >
            {cents(edge?.after_fee_cents)}
          </p>
          <p className="text-xs text-gray-500">per share after fees</p>
          <div className="mt-3">
            <VerdictPill edge={edge} />
          </div>
          <div className="mt-4">
            <EdgeBar edge={edge} />
          </div>
          <p className="mt-2 text-xs text-gray-500">
            {edge.low_cents != null
              ? `90% range ${cents(edge.low_cents)} to ${cents(edge.high_cents)}`
              : "Range shows after 5 games"}
          </p>
          {edge.before_fee_cents != null && (
            <p className="mt-1 text-xs text-gray-500">
              Before fee {cents(edge.before_fee_cents)} · fee {cents(-(edge.fee_cents ?? 0))}
              {edge.beat_close_pct != null ? ` · beat the close ${edge.beat_close_pct}%` : ""}
            </p>
          )}
        </>
      )}
      {footnote && <p className="mt-3 border-t border-gray-100 pt-3 text-xs text-gray-500">{footnote}</p>}
    </div>
  );
}

/** One-line version for tables. */
export function EdgeInline({ edge }: { edge: EdgeNumbers | null | undefined }) {
  if (!edge || edge.bets === 0 || edge.after_fee_cents == null) return <span className="text-gray-500">—</span>;
  return (
    <span className="inline-flex flex-col items-start gap-1">
      <span className="tabular-nums">
        <span className="font-medium text-gray-900">{cents(edge.after_fee_cents)}</span>
        <span className="text-gray-500"> after fee · {edge.bets} {edge.bets === 1 ? "bet" : "bets"}</span>
      </span>
      <VerdictPill edge={edge} small />
    </span>
  );
}
