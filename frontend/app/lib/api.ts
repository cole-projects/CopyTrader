const API_BASE =
  process.env.NEXT_PUBLIC_API_URL ??
  (process.env.NODE_ENV === "production" ? "" : "http://localhost:8000");

export interface Position {
  id: string;
  market: string;
  title?: string | null;
  slug?: string | null;
  outcome: string;
  side: string;
  quantity: number;
  entry_price: number;
  entry_cost: number;
  current_price: number;
  current_value: number;
  unrealized_pnl: number;
  opened_at: string;
}

export interface ClosedPosition {
  id: string;
  market: string;
  title?: string | null;
  slug?: string | null;
  outcome: string;
  side: string;
  quantity: number;
  entry_price: number;
  entry_cost: number;
  exit_price: number;
  exit_value: number;
  /** Polymarket's figure once the hourly check confirms the lot, else the bot's. */
  pnl: number;
  pnl_percent: number;
  /** What the bot recorded, kept for comparison. */
  recorded_pnl?: number | null;
  pnl_source?: PnlSource;
  fees?: number;
  is_live?: boolean;
  close_number?: number | null;
  opened_at: string | null;
  closed_at: string | null;
}

/** Where a realized P&L figure comes from: Polymarket's records, the bot's own, or both. */
export type PnlSource = "polymarket" | "bot" | "mixed";

export interface PortfolioSummary {
  open_positions: number;
  closed_positions: number;
  total_trades_executed: number;
  total_cost_open: number;
  total_value_open?: number;
  unrealized_pnl: number;
  unrealized_pnl_percent?: number;
  realized_pnl: number;
  total_pnl: number;
  realized_fees?: number;
  realized_source?: PnlSource;
  realized_confirmed_lots?: number;
  recorded_realized_pnl?: number;
  reconciled_at?: string | null;
  winning_trades?: number;
  win_rate_pct?: number | null;
  pending_orders?: number;
  max_open_exposure_usd?: number;
  paper_automation_paused?: boolean;
}

export interface Exposure {
  total_exposure: number;
  positions_value: number;
  position_count: number;
  reserved_in_orders: number;
  pending_order_count: number;
  max_allowed: number;
  remaining_capacity: number;
  utilization_percent: number;
}

export interface StrategySettings {
  fixed_stake_usd: number;
  max_open_exposure_usd: number;
  max_price_difference_cents: number;
  max_signal_age_seconds: number;
  paper_fixed_stake_usd?: number;
  paper_max_open_exposure_usd?: number;
  paper_max_price_difference_cents?: number;
  paper_max_signal_age_seconds?: number;
  sizing_mode?: string;
  kelly_fraction?: number;
  kelly_bankroll_usd?: number;
  kelly_probability_source?: string;
  kelly_edge?: number;
  kelly_one_bet_per_game?: boolean;
  paper_sizing_mode?: string;
  paper_kelly_fraction?: number;
  paper_kelly_bankroll_usd?: number;
  paper_kelly_probability_source?: string;
  paper_kelly_edge?: number;
  paper_kelly_one_bet_per_game?: boolean;
  backtest_fixed_stake_usd?: number;
  backtest_max_open_exposure_usd?: number;
  backtest_max_price_difference_cents?: number;
  backtest_max_signal_age_seconds?: number;
  backtest_sizing_mode?: string;
  backtest_kelly_fraction?: number;
  backtest_kelly_bankroll_usd?: number;
  backtest_kelly_probability_source?: string;
  backtest_kelly_edge?: number;
  backtest_kelly_one_bet_per_game?: boolean;
  min_entry_price_cents?: number;
  paper_min_entry_price_cents?: number;
  backtest_min_entry_price_cents?: number;
  paper_mode: boolean;
  live_trading_enabled: boolean;
  automation_paused: boolean;
  paper_automation_paused?: boolean;
  price_recovery_monitoring_enabled?: boolean;
  copy_source_exits?: boolean;
  /** Paper book: sell when the paper wallet sells (true) or hold every paper copy to settlement. */
  paper_copy_source_exits?: boolean;
}

export interface RiskDecision {
  id: string;
  status: string;
  reason_code: string | null;
  outcome: string;
  source_price: number;
  max_executable_price: number | null;
  checked_at: string | null;
  diagnostic_log: string | null;
}

// Positions API
export async function getOpenPositions(): Promise<Position[]> {
  const res = await fetch(`${API_BASE}/api/positions/open`, {
    cache: "no-store",
  });
  if (!res.ok) throw new Error("Failed to fetch positions");
  const data = await res.json();
  return data.positions || [];
}

export async function getClosedPositions(): Promise<ClosedPosition[]> {
  const res = await fetch(`${API_BASE}/api/positions/history`, {
    cache: "no-store",
  });
  if (!res.ok) throw new Error("Failed to fetch history");
  const data = await res.json();
  return data.closed_positions || [];
}

export async function getPortfolioSummary(): Promise<PortfolioSummary> {
  const res = await fetch(`${API_BASE}/api/positions/summary/portfolio`, {
    cache: "no-store",
  });
  if (!res.ok) throw new Error("Failed to fetch portfolio");
  const data = await res.json();
  return data.summary;
}

export async function closePosition(
  positionId: string,
  currentPrice?: number
): Promise<{ pnl: number; pnl_percent: number; exit_price?: number }> {
  const query =
    currentPrice != null && Number.isFinite(currentPrice)
      ? `?${new URLSearchParams({ current_price: String(currentPrice) })}`
      : "";
  const res = await fetch(`${API_BASE}/api/positions/${positionId}/close${query}`, {
    method: "POST",
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.message || "Failed to close position");
  if (data.status !== "ok") throw new Error(data.message || "Position is still open");
  return data.result;
}

// Diagnostics API
export async function getExposure(): Promise<Exposure> {
  const res = await fetch(`${API_BASE}/api/diagnostics/exposure`, {
    cache: "no-store",
  });
  if (!res.ok) throw new Error("Failed to fetch exposure");
  const data = await res.json();
  return data;
}

export interface TrackedTrader {
  wallet: string;
  nickname: string | null;
  is_active: boolean;
  /** Off = hold this wallet's copies to the end of the game when he sells. */
  copy_sells?: boolean;
  last_seen: string | null;
  nba_win_rate?: number | null;
  nfl_win_rate?: number | null;
}

export async function getTrackedTraders(): Promise<TrackedTrader[]> {
  const res = await fetch(`${API_BASE}/api/source/traders`, { cache: "no-store" });
  if (!res.ok) throw new Error("Failed to load tracked traders");
  const data = await res.json();
  return data.traders || [];
}

export async function setTraderCopySells(walletAddress: string, enabled: boolean): Promise<string> {
  const res = await fetch(
    `${API_BASE}/api/source/traders/${encodeURIComponent(walletAddress)}/copy-sells?enabled=${enabled}`,
    { method: "POST" }
  );
  const data = await res.json();
  if (!res.ok || data.status === "error") {
    throw new Error(data.message || "Failed to save");
  }
  return data.message || "Saved";
}

export async function removeTrackedTrader(walletAddress: string): Promise<string> {
  const res = await fetch(
    `${API_BASE}/api/source/traders/${encodeURIComponent(walletAddress)}/remove`,
    { method: "POST" }
  );
  const data = await res.json();
  if (!res.ok || data.status === "error") {
    throw new Error(data.message || "Failed to remove wallet");
  }
  return data.message || "Wallet removed";
}

export async function addTrackedTrader(
  walletAddress: string,
  nbaWinRate?: number,
  nflWinRate?: number
): Promise<string> {
  const query = new URLSearchParams({ wallet_address: walletAddress.trim() });
  if (nbaWinRate != null) query.set("nba_win_rate", String(nbaWinRate));
  if (nflWinRate != null) query.set("nfl_win_rate", String(nflWinRate));
  const res = await fetch(`${API_BASE}/api/source/traders/add?${query}`, { method: "POST" });
  const data = await res.json();
  if (!res.ok || data.status === "error") {
    throw new Error(data.message || "Failed to add trader");
  }
  return data.message || "Trader added";
}

export async function setLiveCopyWallet(walletAddress: string): Promise<string> {
  const query = new URLSearchParams({ wallet_address: walletAddress.trim() });
  const res = await fetch(`${API_BASE}/api/source/traders/set?${query}`, { method: "POST" });
  const data = await res.json();
  if (!res.ok || data.status === "error") {
    throw new Error(data.message || data.detail || "Failed to set live wallet");
  }
  return data.message || "Live copy wallet updated";
}

export interface PaperBacktestTrade {
  title: string;
  outcome: string;
  side: string;
  price: number;
  entry_price?: number | null;
  exit_price?: number | null;
  current_price?: number | null;
  at: string | null;
  qty: number | null;
  spent: number | null;
  pnl: number | null;
  status: string;
  skip_reason: string | null;
}

export interface PaperBacktestResult {
  wallet: string;
  trades_seen: number;
  candidates?: number;
  unique_trades?: number;
  copied: number;
  closed: number;
  skipped: number;
  skip_reasons: Record<string, number>;
  open_positions: number;
  paper_balance: number;
  realized_pnl: number;
  unrealized_pnl?: number;
  total_pnl?: number;
  stake_usd: number;
  sizing_mode?: string;
  kelly_fraction?: number;
  kelly_bankroll_usd?: number;
  max_exposure_usd?: number;
  max_price_difference_cents?: number;
  max_signal_age_seconds?: number;
  min_entry_price_cents?: number;
  using_live_rules?: boolean;
  using_backtest_rules?: boolean;
  sports_only?: boolean;
  scan?: {
    pages?: number;
    parsed?: number;
    sports_trades?: number;
    closed_unique?: number;
  };
  empty_reason?: string | null;
  trade_log?: PaperBacktestTrade[];
  recent_trades: PaperBacktestTrade[];
}

function apiError(data: { detail?: unknown; message?: string }, fallback: string) {
  if (typeof data.detail === "string") return data.detail;
  return data.message || fallback;
}

export async function setPaperCopyWallet(
  walletAddress: string,
  nbaWinRate?: number,
  nflWinRate?: number
): Promise<string> {
  const query = new URLSearchParams({ wallet: walletAddress.trim() });
  if (nbaWinRate != null) query.set("nba_win_rate", String(nbaWinRate));
  if (nflWinRate != null) query.set("nfl_win_rate", String(nflWinRate));
  const res = await fetch(`${API_BASE}/api/paper/source?${query}`, { method: "POST" });
  const data = await res.json();
  if (!res.ok || data.status === "error") {
    throw new Error(apiError(data, "Failed to set paper wallet"));
  }
  return data.wallet || walletAddress;
}

export async function removePaperCopyWallet(): Promise<string> {
  const res = await fetch(`${API_BASE}/api/paper/source`, { method: "DELETE" });
  const data = await res.json();
  if (!res.ok || data.status === "error") {
    throw new Error(apiError(data, "Failed to remove paper wallet"));
  }
  return data.message || "Paper wallet removed";
}

export async function runPaperBacktest(
  walletAddress: string,
  limit = 50
): Promise<PaperBacktestResult> {
  const query = new URLSearchParams({
    wallet: walletAddress.trim(),
    limit: String(limit),
  });
  const res = await fetch(`${API_BASE}/api/paper/backtest?${query}`, { method: "POST" });
  const data = await res.json();
  if (!res.ok || data.status === "error") {
    throw new Error(apiError(data, "Failed to backtest wallet"));
  }
  return data;
}

export async function getPaperClosedPositions(): Promise<ClosedPosition[]> {
  const res = await fetch(`${API_BASE}/api/paper/history`, { cache: "no-store" });
  if (!res.ok) throw new Error("Failed to fetch paper history");
  const data = await res.json();
  return data.closed_positions || [];
}

export async function getStrategySettings(): Promise<StrategySettings> {
  const res = await fetch(`${API_BASE}/api/diagnostics/strategy-settings`, {
    cache: "no-store",
  });
  if (!res.ok) throw new Error("Failed to fetch settings");
  const data = await res.json();
  return data.settings;
}

export async function updateStrategySettings(
  settings: Partial<StrategySettings>
): Promise<void> {
  const res = await fetch(`${API_BASE}/api/diagnostics/strategy-settings`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(settings),
  });
  if (!res.ok) throw new Error("Failed to update settings");
}

export interface LiveLatencySummary {
  median_ms: number | null;
  mean_ms: number | null;
  p95_ms: number | null;
  sample_count: number;
}

export interface LiveLatencyStats {
  paper_mode: boolean;
  live_trading_enabled: boolean;
  live_full_fill: LiveLatencySummary;
  live_first_fill: LiveLatencySummary;
  avg_source_to_fill_cents: number | null;
  /** His trade -> your live fill, for the current trader. */
  copy_times?: CopyTimes;
  message: string;
}

export interface CopyTimes {
  his_trade_to_fill: LiveLatencySummary;
  stages: (LiveLatencySummary & { key: string; label: string })[];
  recent: {
    id: string;
    market: string | null;
    outcome: string | null;
    his_trade_at: string | null;
    seen_ms: number | null;
    order_ms: number | null;
    fill_ms: number | null;
    total_ms: number | null;
    his_price: number | null;
    your_price: number | null;
    cents_worse: number | null;
  }[];
  /** Earlier traders' median for comparison (e.g. before the real-time stream). */
  previous: (LiveLatencySummary & { name: string })[];
}

export async function getLiveLatencyStats(): Promise<LiveLatencyStats> {
  const res = await fetch(`${API_BASE}/api/latency/stats`, {
    cache: "no-store",
  });
  if (!res.ok) throw new Error("Failed to fetch live latency stats");
  return res.json();
}

export async function getRiskDecisions(): Promise<RiskDecision[]> {
  const res = await fetch(`${API_BASE}/api/diagnostics/risk-decisions`, {
    cache: "no-store",
  });
  if (!res.ok) throw new Error("Failed to fetch risk decisions");
  const data = await res.json();
  return data.decisions || [];
}

export async function getSkippedSignals(): Promise<{
  total_skipped: number;
  by_reason: Record<string, number>;
}> {
  const res = await fetch(`${API_BASE}/api/diagnostics/risk-decisions/skipped`, {
    cache: "no-store",
  });
  if (!res.ok) throw new Error("Failed to fetch skipped signals");
  const data = await res.json();
  return data;
}

// Account Actions
export async function closeAllPositions(): Promise<{
  message: string;
  closed: number;
  total_attempted?: number;
  results: { market: string; status: string; error?: string }[];
}> {
  const res = await fetch(`${API_BASE}/api/account/close-all`, {
    method: "POST",
  });
  if (!res.ok) throw new Error("Failed to close all positions");
  const data = await res.json();
  return data;
}

export async function pauseAutomation(): Promise<void> {
  const res = await fetch(`${API_BASE}/api/account/pause-automation`, {
    method: "POST",
  });
  if (!res.ok) throw new Error("Failed to pause automation");
}

export async function resumeAutomation(): Promise<void> {
  const res = await fetch(`${API_BASE}/api/account/resume-automation`, {
    method: "POST",
  });
  if (!res.ok) throw new Error("Failed to resume automation");
}

export async function emergencyStop(): Promise<void> {
  const res = await fetch(`${API_BASE}/api/account/emergency-stop`, {
    method: "POST",
  });
  if (!res.ok) throw new Error("Failed to trigger emergency stop");
}

export async function getBalance(): Promise<{
  balance: number | null;
  available_funds: number | null;
  mode: string;
  connected: boolean;
  keys_configured: boolean;
  live_trading: boolean;
  connection_error: string | null;
}> {
  const res = await fetch(`${API_BASE}/api/account/balance`, {
    cache: "no-store",
  });
  if (!res.ok) throw new Error("Failed to fetch balance");
  const data = await res.json();
  return data;
}

export async function getPendingOrders(): Promise<{
  count: number;
  pending_orders: any[];
}> {
  const res = await fetch(`${API_BASE}/api/account/pending-orders`, {
    cache: "no-store",
  });
  if (!res.ok) throw new Error("Failed to fetch pending orders");
  const data = await res.json();
  return data;
}

// Paper Trading API
export async function getPaperPositions(): Promise<Position[]> {
  const res = await fetch(`${API_BASE}/api/paper/positions`, {
    cache: "no-store",
  });
  if (!res.ok) throw new Error("Failed to fetch paper positions");
  const data = await res.json();
  return data.positions || [];
}

export async function getPaperPortfolioSummary(): Promise<PortfolioSummary> {
  const res = await fetch(`${API_BASE}/api/paper/portfolio-summary`, {
    cache: "no-store",
  });
  if (!res.ok) throw new Error("Failed to fetch paper portfolio");
  const data = await res.json();
  return data;
}

export async function getPaperBalance(): Promise<{
  current_balance: number;
  initial_balance: number;
  available_funds: number;
  test_wallet: string;
  mode: string;
  nba_win_rate?: number | null;
  nfl_win_rate?: number | null;
}> {
  const res = await fetch(`${API_BASE}/api/paper/balance`, {
    cache: "no-store",
  });
  if (!res.ok) throw new Error("Failed to fetch paper balance");
  const data = await res.json();
  return data;
}

export async function setupPaperAccount(
  wallet: string,
  initialBalance: number
): Promise<void> {
  const res = await fetch(
    `${API_BASE}/api/paper/account/setup?wallet=${encodeURIComponent(wallet)}&initial_balance=${initialBalance}`,
    {
      method: "POST",
    }
  );
  if (!res.ok) throw new Error("Failed to setup paper account");
}

export async function openPaperPosition(
  market: string,
  outcome: string,
  side: string,
  quantity: number,
  entryPrice: number
): Promise<{ position_id: string }> {
  const res = await fetch(`${API_BASE}/api/paper/position/open`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      market,
      outcome,
      side,
      quantity,
      entry_price: entryPrice,
    }),
  });
  if (!res.ok) throw new Error("Failed to open paper position");
  const data = await res.json();
  return data;
}

export async function closePaperPosition(
  positionId: string,
  exitPrice?: number
): Promise<{ pnl: number; exit_price?: number }> {
  const query =
    exitPrice != null && Number.isFinite(exitPrice)
      ? `?${new URLSearchParams({ exit_price: String(exitPrice) })}`
      : "";
  const res = await fetch(`${API_BASE}/api/paper/position/${positionId}/close${query}`, {
    method: "POST",
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.message || "Failed to close paper position");
  if (data.status !== "ok") throw new Error(data.message || "Failed to close paper position");
  return data;
}

export async function closeAllPaperPositions(): Promise<{
  closed: number;
  total_pnl: number;
}> {
  const res = await fetch(`${API_BASE}/api/paper/close-all`, {
    method: "POST",
  });
  if (!res.ok) throw new Error("Failed to close all paper positions");
  const data = await res.json();
  return data;
}

export async function resetPaperAccount(): Promise<void> {
  const res = await fetch(`${API_BASE}/api/paper/reset`, {
    method: "POST",
  });
  if (!res.ok) throw new Error("Failed to reset paper account");
}

export async function pausePaperMonitoring(): Promise<void> {
  const res = await fetch(`${API_BASE}/api/paper/pause`, { method: "POST" });
  if (!res.ok) throw new Error("Failed to pause paper monitoring");
}

export async function resumePaperMonitoring(): Promise<void> {
  const res = await fetch(`${API_BASE}/api/paper/resume`, { method: "POST" });
  if (!res.ok) throw new Error("Failed to resume paper monitoring");
}

export async function paperEmergencyStop(): Promise<void> {
  const res = await fetch(`${API_BASE}/api/paper/emergency-stop`, { method: "POST" });
  if (!res.ok) throw new Error("Failed to stop paper copies");
}

export interface ClvBet {
  market: string;
  outcome: string;
  entry: number;
  his_entry?: number | null;
  close: number;
  clv_cents: number;
  game_start: string | null;
}

/** Cents per share vs the closing line, before and after the Polymarket US fee (services/edge.py). */
export interface EdgeNumbers {
  bets: number;
  games: number;
  before_fee_cents: number | null;
  after_fee_cents: number | null;
  fee_cents?: number | null;
  low_cents: number | null;
  high_cents: number | null;
  beat_close_pct?: number | null;
}

export interface ClvMeter extends EdgeNumbers {
  avg_clv_cents: number | null;
  confident: boolean;
  skipped: Record<string, number>;
  recent: ClvBet[];
  window_days?: number;
  error?: string;
}

export interface SlippageBet {
  market: string;
  opened_at: string | null;
  our_price: number;
  his_price: number;
  cents_worse: number;
  stake: number;
  our_pnl: number;
  recorded_pnl?: number;
  pnl_source?: PnlSource;
  pnl_at_his_price: number;
  delay_cost: number;
  our_roi_pct: number;
  his_roi_pct: number;
}

export interface SlippageReport {
  bets: number;
  staked: number;
  our_pnl: number;
  pnl_at_his_price: number;
  delay_cost: number;
  our_roi_pct: number | null;
  his_roi_pct: number | null;
  avg_cents_worse: number | null;
  worse_price_pct: number | null;
  recent: SlippageBet[];
}

export interface TraderReport {
  generated_at: string;
  /** Start of the current strategy (scoreboard). */
  since?: string;
  traders: (ClvMeter & { wallet: string; nickname: string | null })[];
  /** Paper-test traders scored on every bet they placed in the window, at their own prices. */
  candidates?: (ClvMeter & { wallet: string; nickname: string | null })[];
  us: ClvMeter;
  /** Live copies of each earlier strategy, scored over its own window. */
  previous?: { name: string; start: string; end: string; us: ClvMeter }[];
  slippage: SlippageReport;
}

export interface TraderReportResponse {
  report: TraderReport | null;
  refreshing: boolean;
  error: string | null;
}

/** Live results of an earlier strategy, kept after the scoreboard reset. */
export interface PreviousStrategy {
  name: string;
  start: string;
  end: string;
  trades: number;
  closed: number;
  still_open: number;
  winning_trades: number;
  win_rate_pct: number | null;
  realized_pnl: number;
  staked: number;
  /** Live only; paper P&L already includes the simulated fee. */
  fees?: number;
  realized_source?: PnlSource;
  recorded_realized_pnl?: number;
}

export async function getPreviousStrategies(): Promise<PreviousStrategy[]> {
  const res = await fetch(`${API_BASE}/api/positions/summary/previous`, { cache: "no-store" });
  if (!res.ok) throw new Error("Failed to load previous strategies");
  return (await res.json()).strategies ?? [];
}

export async function getPaperPrevious(): Promise<PreviousStrategy[]> {
  const res = await fetch(`${API_BASE}/api/paper/previous`, { cache: "no-store" });
  if (!res.ok) throw new Error("Failed to load previous paper results");
  return (await res.json()).strategies ?? [];
}

export async function getTraderReport(): Promise<TraderReportResponse> {
  const res = await fetch(`${API_BASE}/api/report`, { cache: "no-store" });
  if (!res.ok) throw new Error("Failed to load trader report");
  return res.json();
}

export async function refreshTraderReport(): Promise<TraderReportResponse> {
  const res = await fetch(`${API_BASE}/api/report/refresh`, { method: "POST" });
  if (!res.ok) throw new Error("Failed to refresh trader report");
  return res.json();
}

export type Sport = "nba" | "nfl";

export interface SportTotals {
  bets: number;
  wins: number;
  win_rate_pct: number | null;
  pnl: number;
  staked: number;
  roi_pct: number | null;
  fees?: number;
  /** What the bot recorded for the same lots. */
  recorded_pnl?: number;
  confirmed_lots?: number;
}

export interface SportBlock extends SportTotals {
  avg_entry_cents: number | null;
  open_positions: number;
  open_cost: number;
  by_type: Record<"moneyline" | "spread", SportTotals>;
  by_price: (SportTotals & { label: string })[];
}

export interface SportScore extends EdgeNumbers {
  avg_clv_cents: number | null;
  confident: boolean;
}

export interface SportsReport {
  sports: Record<Sport, SportBlock>;
  daily: ({ date: string; running?: Record<Sport, number> } & Record<Sport, number>)[];
  pnl_source?: {
    realized_source: PnlSource;
    confirmed_lots: number;
    closed_lots: number;
    recorded_pnl: number;
    reconciled_at: string | null;
  };
  his_score: { wallet: string; nickname: string | null; by_sport: Record<Sport, SportScore> | null }[];
  your_score: Record<Sport, SportScore> | null;
  delay: Record<Sport, SlippageReport> | null;
  scores_updated_at: string | null;
  refreshing: boolean;
}

export async function getSportsReport(): Promise<SportsReport> {
  const res = await fetch(`${API_BASE}/api/report/sports`, { cache: "no-store" });
  if (!res.ok) throw new Error("Failed to load the sports report");
  return res.json();
}

// ---- Live ops (all numbers come from /api/live/*) ------------------------------------------
export interface LiveLot {
  id: string;
  market: string;
  sport: Sport | null;
  type: "moneyline" | "spread";
  opened_at: string | null;
  closed_at: string | null;
  entry_price: number | null;
  cost: number;
  entry_fee: number | null;
  status: string;
  pnl: number | null;
  recorded_pnl: number | null;
  confirmed: boolean;
}

export interface LiveOverview {
  trader: { name: string; wallet: string }[];
  mode: "live" | "paper";
  mode_label: string;
  paused: boolean;
  sizing_mode: string | null;
  sizing_label: string;
  stake_usd: number | null;
  exposure_usd: number;
  max_exposure_usd: number | null;
  price_tolerance_cents: number | null;
  max_signal_age_seconds: number | null;
  min_entry_price_cents: number | null;
  copy_source_exits: boolean | null;
  price_recovery: boolean | null;
  recent_executions: LiveLot[];
  recent_failures: { at: string | null; market: string | null; reason: string | null; source_price: number | null; us_quote: number | null }[];
  decision_log_ready: boolean;
}

export interface Spread3 { n: number; median: number | null; p95: number | null; p99: number | null; max: number | null }

export interface ExecutionAnalytics {
  since: string;
  days: number;
  fills: number;
  latency: { key: string; label: string; meaning: string; seconds: Spread3 }[];
  slippage_cents: Spread3 & { mean: number | null; same_or_better_pct: number | null };
  decisions: {
    ready: boolean;
    since: string | null;
    signals?: number;
    buys?: number;
    sells?: number;
    nba_nfl_buys?: number;
    by_decision?: Record<string, number>;
    fill_rate_pct?: number | null;
    orders_sent?: number;
    skip_reasons?: { reason: string; count: number }[];
    nba_nfl_skip_reasons?: { reason: string; count: number }[];
    recent?: {
      at: string | null; market: string | null; sport: string | null; type: string | null; side: string | null;
      his_price: number | null; us_quote: number | null; fill_price: number | null; stake: number | null;
      exposure: number | null; decision: string; reason: string | null; detected_after_s: number | null;
    }[];
  };
}

export interface PerfTotals { bets: number; wins: number; pnl: number; staked: number; roi_pct: number | null; fees: number }
export interface PerfSplit { all: PerfTotals; by_sport: Record<Sport, PerfTotals>; by_type: Record<string, PerfTotals> }

export interface Performance {
  since: string;
  reconciled_at: string | null;
  confirmed_lots: number;
  closed_lots: number;
  recorded: PerfSplit;
  corrected: PerfSplit;
  corrections: { market: string; issues: string[]; recorded: number; exchange: number; difference: number }[];
  realized_pnl: number;
  unrealized_pnl: number;
  open_lots: number;
  open_cost: number;
  simulated: (PerfTotals & { label: string; since: string | null }) | null;
  reconcile: { running: boolean; error: string | null };
}

export interface ComparedTrader {
  name: string;
  wallet: string;
  benchmark: boolean;
  started_at: string | null;
  days: number;
  signals: number;
  new_entries: number;
  paper_fills: number;
  copy_rate_pct: number | null;
  skip_reasons: { reason: string; count: number }[];
  closed: PerfTotals;
  by_sport: Record<Sport, PerfTotals>;
  by_type: Record<"moneyline" | "spread", PerfTotals>;
  exits: Record<string, number>;
  open: number;
  open_exposure: number;
  max_drawdown: number;
  slippage_cents: { median: number | null; mean: number | null };
  roi_90_low: number | null;
  roi_90_high: number | null;
  enough_data: boolean;
  active?: boolean;
  duplicate_lots_ignored?: number;
  sold_first?: number;
  follow_sells?: { bets: number; pnl: number; hold_pnl: number };
  edge?: EdgeNumbers;
  detection_seconds?: { median: number | null; count: number };
}

async function getJson<T>(path: string, what: string): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to load ${what}`);
  return res.json();
}

export const getLiveOverview = () => getJson<LiveOverview>("/api/live/overview", "live trading");
export const getExecutionAnalytics = (days = 14) =>
  getJson<ExecutionAnalytics>(`/api/live/execution?days=${days}`, "execution analytics");
export const getPerformance = () => getJson<Performance>("/api/live/performance", "performance");
export const getTraderComparison = () =>
  getJson<{ ready: boolean; label?: string; traders: ComparedTrader[]; archived?: ComparedTrader[] }>(
    "/api/live/comparison",
    "trader comparison",
  );

export async function runReconcile(): Promise<{ started: boolean }> {
  const res = await fetch(`${API_BASE}/api/live/reconcile`, { method: "POST" });
  if (!res.ok) throw new Error("Could not start the check");
  return res.json();
}
