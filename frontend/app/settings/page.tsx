"use client";

import { useEffect, useState } from "react";
import {
  addTrackedTrader,
  removeTrackedTrader,
  setTraderCopySells,
  getStrategySettings,
  getTrackedTraders,
  getPaperBalance,
  updateStrategySettings,
  setPaperCopyWallet,
  removePaperCopyWallet,
  StrategySettings,
  TrackedTrader,
} from "@/lib/api";
import { Banner, Button, Card, Empty, Field, Page } from "../components/ui";

function shortWallet(wallet: string) {
  return wallet.length > 14 ? `${wallet.slice(0, 6)}…${wallet.slice(-4)}` : wallet;
}

const WALLET_RE = /^0x[a-fA-F0-9]{40}$/;
const BREAK_THE_BANK = "0xf0318c32136c2db7fec88b84869aee6a1106c80c";
const BTB_NBA_WIN_RATE = 42.1;
const BTB_NFL_WIN_RATE = 53.4;
const WIN_RATES_KEY = "copytrader.traderSportsWinRates";

type SportsWinRates = { nba: number; nfl: number };

function loadTraderWinRates(): Record<string, SportsWinRates> {
  try {
    const raw = window.localStorage.getItem(WIN_RATES_KEY);
    return raw ? (JSON.parse(raw) as Record<string, SportsWinRates>) : {};
  } catch {
    return {};
  }
}

function storeTraderWinRates(wallet: string, rates: SportsWinRates) {
  const all = loadTraderWinRates();
  all[wallet.toLowerCase()] = rates;
  window.localStorage.setItem(WIN_RATES_KEY, JSON.stringify(all));
}

function parseWinRate(raw: string): number | null {
  const text = raw.trim();
  if (!text) return null;
  const value = Number(text);
  if (!Number.isFinite(value) || value < 0 || value > 100) return null;
  return value;
}

function winRateError(nba: number | null, nfl: number | null): string | null {
  const missing = [nba == null ? "NBA" : null, nfl == null ? "NFL" : null].filter(Boolean);
  if (missing.length === 2) {
    return "Enter NBA and NFL sports win rates before saving this wallet.";
  }
  if (missing.length === 1) {
    return `Enter the ${missing[0]} sports win rate before saving this wallet.`;
  }
  return null;
}

function isBreakTheBank(wallet: string): boolean {
  return wallet.trim().toLowerCase() === BREAK_THE_BANK;
}

function resolveWallet(raw: string): string {
  const value = raw.trim();
  return value || BREAK_THE_BANK;
}

function ratesForWallet(wallet: string, nbaRaw: string, nflRaw: string): { nba: number; nfl: number } | string {
  let nba = parseWinRate(nbaRaw);
  let nfl = parseWinRate(nflRaw);
  if (isBreakTheBank(wallet)) {
    if (nba == null) nba = BTB_NBA_WIN_RATE;
    if (nfl == null) nfl = BTB_NFL_WIN_RATE;
  }
  const missing = winRateError(nba, nfl);
  if (missing) return missing;
  return { nba: nba as number, nfl: nfl as number };
}

const inputClass =
  "w-28 rounded-lg border border-gray-300 px-3 py-1.5 text-sm text-gray-900 outline-none focus:border-gray-900";

const walletInputClass =
  "w-full rounded-lg border border-gray-300 px-3 py-2 font-mono text-sm text-gray-900 outline-none focus:border-gray-900";

export default function SettingsPage() {
  const [settings, setSettings] = useState<StrategySettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [traders, setTraders] = useState<TrackedTrader[]>([]);
  const [liveWallet, setLiveWallet] = useState("");
  const [liveNbaWinRate, setLiveNbaWinRate] = useState(String(BTB_NBA_WIN_RATE));
  const [liveNflWinRate, setLiveNflWinRate] = useState(String(BTB_NFL_WIN_RATE));
  const [paperWallet, setPaperWallet] = useState("");
  const [paperNbaWinRate, setPaperNbaWinRate] = useState(String(BTB_NBA_WIN_RATE));
  const [paperNflWinRate, setPaperNflWinRate] = useState(String(BTB_NFL_WIN_RATE));
  const [traderWinRates, setTraderWinRates] = useState<Record<string, SportsWinRates>>({});
  const [paperSource, setPaperSource] = useState<string | null>(null);
  const [addingTrader, setAddingTrader] = useState(false);
  const [savingPaperWallet, setSavingPaperWallet] = useState(false);
  const [removingPaperWallet, setRemovingPaperWallet] = useState(false);
  const [removingTrader, setRemovingTrader] = useState<string | null>(null);
  const [savingSells, setSavingSells] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<"live" | "paper" | "backtest">("live");

  const switchTab = (tab: "live" | "paper" | "backtest") => {
    setActiveTab(tab);
    const url = new URL(window.location.href);
    url.searchParams.set("tab", tab);
    window.history.replaceState({}, "", url);
  };

  useEffect(() => {
    const tab = new URLSearchParams(window.location.search).get("tab");
    if (tab === "paper" || tab === "live" || tab === "backtest") setActiveTab(tab);
    setTraderWinRates(loadTraderWinRates());

    const load = async () => {
      try {
        const [data, tracked, paper] = await Promise.all([
          getStrategySettings().catch(() => null),
          getTrackedTraders().catch(() => []),
          getPaperBalance().catch(() => null),
        ]);
        if (data) {
          const book = data.max_open_exposure_usd ?? data.kelly_bankroll_usd ?? 15;
          setSettings({
            ...data,
            max_open_exposure_usd: book,
            kelly_bankroll_usd: book,
          });
        }
        setTraders(tracked);
        for (const trader of tracked) {
          if (trader.nba_win_rate != null && trader.nfl_win_rate != null) {
            storeTraderWinRates(trader.wallet, { nba: trader.nba_win_rate, nfl: trader.nfl_win_rate });
          }
        }
        const source = paper?.test_wallet && WALLET_RE.test(paper.test_wallet) ? paper.test_wallet : null;
        setPaperSource(source);
        if (source && paper?.nba_win_rate != null && paper?.nfl_win_rate != null) {
          storeTraderWinRates(source, { nba: paper.nba_win_rate, nfl: paper.nfl_win_rate });
        }
        setTraderWinRates(loadTraderWinRates());
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load settings");
      } finally {
        setLoading(false);
      }
    };

    void load();
  }, []);

  const handleAddLiveWallet = async () => {
    const wallet = resolveWallet(liveWallet);
    if (!WALLET_RE.test(wallet)) {
      setError("Enter a public wallet address that starts with 0x.");
      return;
    }
    const rates = ratesForWallet(wallet, liveNbaWinRate, liveNflWinRate);
    if (typeof rates === "string") {
      setError(rates);
      return;
    }
    setAddingTrader(true);
    setError(null);
    try {
      const message = await addTrackedTrader(wallet, rates.nba, rates.nfl);
      storeTraderWinRates(wallet, rates);
      setTraderWinRates(loadTraderWinRates());
      setTraders(await getTrackedTraders());
      setLiveWallet("");
      setLiveNbaWinRate(String(BTB_NBA_WIN_RATE));
      setLiveNflWinRate(String(BTB_NFL_WIN_RATE));
      setSuccess(message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add trader");
    } finally {
      setAddingTrader(false);
    }
  };

  const handleSetPaperWallet = async () => {
    const wallet = resolveWallet(paperWallet);
    if (!WALLET_RE.test(wallet)) {
      setError("Enter a public wallet address that starts with 0x.");
      return;
    }
    const rates = ratesForWallet(wallet, paperNbaWinRate, paperNflWinRate);
    if (typeof rates === "string") {
      setError(rates);
      return;
    }
    setSavingPaperWallet(true);
    setError(null);
    try {
      const saved = await setPaperCopyWallet(wallet, rates.nba, rates.nfl);
      storeTraderWinRates(wallet, rates);
      setTraderWinRates(loadTraderWinRates());
      setPaperSource(saved);
      setPaperWallet("");
      setPaperNbaWinRate(String(BTB_NBA_WIN_RATE));
      setPaperNflWinRate(String(BTB_NFL_WIN_RATE));
      setSuccess("Paper wallet added");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to set paper wallet");
    } finally {
      setSavingPaperWallet(false);
    }
  };

  const handleRemovePaperWallet = async () => {
    if (!paperSource) return;
    if (
      !window.confirm(
        `Stop watching ${paperSource}?\n\nAny paper positions already copied from this wallet stay open.`
      )
    ) {
      return;
    }
    setRemovingPaperWallet(true);
    setError(null);
    try {
      const message = await removePaperCopyWallet();
      setPaperSource(null);
      setSuccess(message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove paper wallet");
    } finally {
      setRemovingPaperWallet(false);
    }
  };

  const handlePaperCopySells = async (enabled: boolean) => {
    if (!settings) return;
    setSavingSells("paper");
    setError(null);
    setSuccess(null);
    try {
      await updateStrategySettings({ paper_copy_source_exits: enabled });
      setSettings({ ...settings, paper_copy_source_exits: enabled });
      setSuccess(enabled ? "Paper copies will sell when he sells" : "Paper copies held to the end of the game when he sells");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save");
    } finally {
      setSavingSells(null);
    }
  };

  const handleCopySells = async (wallet: string, enabled: boolean) => {
    setSavingSells(wallet);
    setError(null);
    setSuccess(null);
    try {
      const message = await setTraderCopySells(wallet, enabled);
      setTraders((list) => list.map((t) => (t.wallet === wallet ? { ...t, copy_sells: enabled } : t)));
      setSuccess(message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save");
    } finally {
      setSavingSells(null);
    }
  };

  const handleRemoveTrader = async (wallet: string) => {
    if (!window.confirm(`Stop watching ${wallet}?\n\nAny positions already copied from this wallet stay open.`)) {
      return;
    }
    setRemovingTrader(wallet);
    setError(null);
    try {
      const message = await removeTrackedTrader(wallet);
      setTraders(await getTrackedTraders());
      setSuccess(message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove wallet");
    } finally {
      setRemovingTrader(null);
    }
  };

  const handleChange = (key: keyof StrategySettings, value: number | boolean | string) => {
    if (!settings) return;
    if (key === "max_open_exposure_usd" || key === "kelly_bankroll_usd") {
      setSettings({
        ...settings,
        max_open_exposure_usd: value as number,
        kelly_bankroll_usd: value as number,
      });
      return;
    }
    setSettings({ ...settings, [key]: value });
  };

  const handleSaveLive = async () => {
    if (!settings) return;
    setSaving(true);
    setError(null);
    setSuccess(null);
    try {
      const book = settings.max_open_exposure_usd ?? settings.kelly_bankroll_usd ?? 15;
      await updateStrategySettings({
        fixed_stake_usd: settings.fixed_stake_usd,
        max_open_exposure_usd: book,
        max_price_difference_cents: settings.max_price_difference_cents,
        max_signal_age_seconds: settings.max_signal_age_seconds,
        min_entry_price_cents: settings.min_entry_price_cents ?? 0,
        sizing_mode: settings.sizing_mode ?? "kelly",
        kelly_fraction: settings.kelly_fraction ?? 0.25,
        kelly_bankroll_usd: book,
        kelly_probability_source: settings.kelly_probability_source ?? "manual",
        kelly_edge: settings.kelly_edge ?? 0.3,
        kelly_one_bet_per_game: settings.kelly_one_bet_per_game ?? true,
        price_recovery_monitoring_enabled: settings.price_recovery_monitoring_enabled,
        copy_source_exits: settings.copy_source_exits,
      });
      setSuccess("Live settings saved");
      setTimeout(() => setSuccess(null), 3000);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save settings");
    } finally {
      setSaving(false);
    }
  };

  const handleSavePaper = async () => {
    if (!settings) return;
    setSaving(true);
    setError(null);
    setSuccess(null);
    try {
      const paperBook = settings.paper_kelly_bankroll_usd ?? settings.paper_max_open_exposure_usd ?? 50;
      await updateStrategySettings({
        paper_fixed_stake_usd: settings.paper_fixed_stake_usd ?? 5,
        paper_max_open_exposure_usd: settings.paper_max_open_exposure_usd ?? 50,
        paper_max_price_difference_cents: settings.paper_max_price_difference_cents ?? 5,
        paper_max_signal_age_seconds: settings.paper_max_signal_age_seconds ?? 180,
        paper_min_entry_price_cents: settings.paper_min_entry_price_cents ?? 0,
        paper_sizing_mode: settings.paper_sizing_mode ?? "kelly",
        paper_kelly_fraction: settings.paper_kelly_fraction ?? 0.25,
        paper_kelly_bankroll_usd: paperBook,
        paper_kelly_probability_source: settings.paper_kelly_probability_source ?? "manual",
        paper_kelly_edge: settings.paper_kelly_edge ?? 0.3,
        paper_kelly_one_bet_per_game: settings.paper_kelly_one_bet_per_game ?? true,
      });
      setSuccess("Paper settings saved");
      setTimeout(() => setSuccess(null), 3000);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save settings");
    } finally {
      setSaving(false);
    }
  };

  const handleSaveBacktest = async () => {
    if (!settings) return;
    setSaving(true);
    setError(null);
    setSuccess(null);
    try {
      await updateStrategySettings({
        backtest_fixed_stake_usd: settings.backtest_fixed_stake_usd ?? 5,
        backtest_max_open_exposure_usd: settings.backtest_max_open_exposure_usd ?? 50,
        backtest_max_price_difference_cents: settings.backtest_max_price_difference_cents ?? 5,
        backtest_max_signal_age_seconds: settings.backtest_max_signal_age_seconds ?? 180,
        backtest_min_entry_price_cents: settings.backtest_min_entry_price_cents ?? 0,
        backtest_sizing_mode: settings.backtest_sizing_mode ?? "kelly",
        backtest_kelly_fraction: settings.backtest_kelly_fraction ?? 0.25,
        backtest_kelly_bankroll_usd: settings.backtest_kelly_bankroll_usd ?? 50,
        backtest_kelly_probability_source: settings.backtest_kelly_probability_source ?? "manual",
        backtest_kelly_edge: settings.backtest_kelly_edge ?? 0.3,
        backtest_kelly_one_bet_per_game: settings.backtest_kelly_one_bet_per_game ?? true,
      });
      setSuccess("Backtest settings saved");
      setTimeout(() => setSuccess(null), 3000);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save settings");
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <Page title="Settings">
        <p className="text-sm text-gray-500">Loading…</p>
      </Page>
    );
  }

  if (!settings) {
    return (
      <Page title="Settings">
        <Banner tone="bad">Could not load settings.</Banner>
      </Page>
    );
  }

  return (
    <Page title="Settings" subtitle="Wallets to watch, plus separate live, paper, and backtest limits">
      {error && <Banner tone="bad">{error}</Banner>}
      {success && <Banner tone="ok">{success}</Banner>}

      <div className="mb-6 flex gap-1 rounded-lg bg-gray-100 p-1 w-fit">
        <button
          type="button"
          onClick={() => switchTab("live")}
          className={`rounded-md px-3 py-1.5 text-sm font-medium ${
            activeTab === "live" ? "bg-white text-gray-900 shadow-sm" : "text-gray-600 hover:text-gray-900"
          }`}
        >
          Live trading
        </button>
        <button
          type="button"
          onClick={() => switchTab("paper")}
          className={`rounded-md px-3 py-1.5 text-sm font-medium ${
            activeTab === "paper" ? "bg-white text-gray-900 shadow-sm" : "text-gray-600 hover:text-gray-900"
          }`}
        >
          Paper trading
        </button>
        <button
          type="button"
          onClick={() => switchTab("backtest")}
          className={`rounded-md px-3 py-1.5 text-sm font-medium ${
            activeTab === "backtest" ? "bg-white text-gray-900 shadow-sm" : "text-gray-600 hover:text-gray-900"
          }`}
        >
          Backtest
        </button>
      </div>

      {activeTab === "live" && (
        <>
          <Card
            title="Tracked wallets"
            description="Live copies follow these public addresses. Leave the wallet blank to use Break the Bank. NBA and NFL percentages save on the server and seed that wallet's adaptive rates; Break the Bank keeps 42.1 / 53.4. Any other wallet still needs both rates."
          >
            <div className="flex flex-col gap-3">
              <input
                type="text"
                value={liveWallet}
                onChange={(e) => setLiveWallet(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    void handleAddLiveWallet();
                  }
                }}
                placeholder="Leave blank for Break the Bank"
                className={walletInputClass}
              />
              <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
                <label className="flex flex-col gap-1">
                  <span className="text-xs font-medium text-gray-600">NBA win rate %</span>
                  <input
                    type="number"
                    min="0"
                    max="100"
                    step="0.1"
                    value={liveNbaWinRate}
                    onChange={(e) => setLiveNbaWinRate(e.target.value)}
                    placeholder="42.1"
                    aria-label="NBA sports win rate percent"
                    className={inputClass}
                  />
                </label>
                <label className="flex flex-col gap-1">
                  <span className="text-xs font-medium text-gray-600">NFL win rate %</span>
                  <input
                    type="number"
                    min="0"
                    max="100"
                    step="0.1"
                    value={liveNflWinRate}
                    onChange={(e) => setLiveNflWinRate(e.target.value)}
                    placeholder="53.4"
                    aria-label="NFL sports win rate percent"
                    className={inputClass}
                  />
                </label>
                <Button onClick={handleAddLiveWallet} disabled={addingTrader} className="sm:w-auto">
                  {addingTrader ? "Adding…" : "Add live wallet"}
                </Button>
              </div>
            </div>
            <div className="mt-5 border-t border-gray-100 pt-4">
              {traders.length === 0 ? (
                <Empty>No live wallets yet.</Empty>
              ) : (
                <ul className="space-y-2">
                  {traders.map((trader) => {
                    const rates = traderWinRates[trader.wallet.toLowerCase()];
                    const nba = trader.nba_win_rate ?? rates?.nba;
                    const nfl = trader.nfl_win_rate ?? rates?.nfl;
                    return (
                    <li
                      key={trader.wallet}
                      className="flex items-center justify-between gap-3 rounded-lg bg-gray-50 px-3 py-2"
                    >
                      <div className="min-w-0">
                        <p className="truncate font-mono text-sm text-gray-800" title={trader.wallet}>
                          {shortWallet(trader.wallet)}
                        </p>
                        <p className="text-xs text-gray-500">
                          {nba != null && nfl != null
                            ? `NBA ${nba}% · NFL ${nfl}%`
                            : "NBA and NFL win rates not seeded yet"}
                        </p>
                        <label className="mt-1.5 flex items-center gap-2 text-xs text-gray-700">
                          <input
                            type="checkbox"
                            checked={trader.copy_sells !== false}
                            disabled={savingSells === trader.wallet}
                            onChange={(e) => void handleCopySells(trader.wallet, e.target.checked)}
                          />
                          <span>
                            Copy his sells
                            <span className="text-gray-500">
                              {trader.copy_sells !== false
                                ? " · sells when he sells"
                                : " · off: holds every copy to the end of the game"}
                            </span>
                          </span>
                        </label>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleRemoveTrader(trader.wallet)}
                        disabled={removingTrader === trader.wallet}
                        aria-label={`Remove ${trader.wallet}`}
                        className="rounded-md px-2 py-1 text-sm text-gray-500 hover:bg-white hover:text-red-600 disabled:opacity-50"
                      >
                        {removingTrader === trader.wallet ? "…" : "Remove"}
                      </button>
                    </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </Card>

          <Card title="Live copy size" description="Used when live trading is on. This is real money.">
            <div className="divide-y divide-gray-100">
              <Field label="Stake per trade" hint="Dollars spent on each live copy">
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  max="100"
                  value={settings.fixed_stake_usd}
                  onChange={(e) => handleChange("fixed_stake_usd", parseFloat(e.target.value))}
                  className={inputClass}
                />
              </Field>
              <Field label="Max open exposure" hint="Cap across all open live copies. Kelly bankroll stays the same number.">
                <input
                  type="number"
                  step="1"
                  min="1"
                  max="1000"
                  value={settings.max_open_exposure_usd}
                  onChange={(e) => handleChange("max_open_exposure_usd", parseFloat(e.target.value))}
                  className={inputClass}
                />
              </Field>
              <Field label="Max price difference" hint="US ask can be this many cents above his fill. If it is worse, keep watching until max signal age.">
                <input
                  type="number"
                  step="0.1"
                  min="0"
                  max="10"
                  value={settings.max_price_difference_cents}
                  onChange={(e) => handleChange("max_price_difference_cents", parseFloat(e.target.value))}
                  className={inputClass}
                />
              </Field>
              <Field label="Skip bets under (¢)" hint="Don't copy his buys priced below this. 0 = off. His longshots under 30¢ lost money in the backtest.">
                <input
                  type="number"
                  step="1"
                  min="0"
                  max="95"
                  value={settings.min_entry_price_cents ?? 0}
                  onChange={(e) => handleChange("min_entry_price_cents", parseFloat(e.target.value) || 0)}
                  className={inputClass}
                />
              </Field>
              <Field label="Max signal age" hint="Seconds from his buy for the US price to come back within the difference. Then skip.">
                <input
                  type="number"
                  step="1"
                  min="15"
                  max="600"
                  value={settings.max_signal_age_seconds}
                  onChange={(e) => handleChange("max_signal_age_seconds", parseInt(e.target.value, 10))}
                  className={inputClass}
                />
              </Field>
            </div>
          </Card>

          <Card
            title="Kelly size"
            description="On by default. Each live copy spends a quarter-Kelly fraction of the bankroll at his fill, using the adaptive NBA/NFL rate. Kelly bankroll stays equal to max open exposure. If Kelly size is under the US minimum, skip; do not bump to $3."
          >
            <div className="divide-y divide-gray-100">
              <label className="flex items-start gap-3 py-3">
                <input
                  type="checkbox"
                  checked={(settings.sizing_mode ?? "kelly") === "kelly"}
                  onChange={(e) => handleChange("sizing_mode", e.target.checked ? "kelly" : "fixed")}
                  className="mt-1"
                />
                <span>
                  <span className="block text-sm font-medium text-gray-900">Use fractional Kelly</span>
                  <span className="text-sm text-gray-500">
                    On by default. Off uses the flat stake per trade.
                  </span>
                </span>
              </label>
              <Field label="Kelly bankroll" hint="Dollars Kelly sizes against. Stays equal to max open exposure.">
                <input
                  type="number"
                  step="1"
                  min="1"
                  max="1000"
                  value={settings.kelly_bankroll_usd ?? 15}
                  onChange={(e) => handleChange("kelly_bankroll_usd", parseFloat(e.target.value))}
                  className={inputClass}
                />
              </Field>
              <Field label="Kelly fraction" hint="1 is full Kelly. 0.25 is quarter Kelly.">
                <input
                  type="number"
                  step="0.05"
                  min="0.05"
                  max="1"
                  value={settings.kelly_fraction ?? 0.25}
                  onChange={(e) => handleChange("kelly_fraction", parseFloat(e.target.value))}
                  className={inputClass}
                />
              </Field>
              <Field label="Probability source" hint="Manual uses that wallet's seeded NBA or NFL rate. His fill plus edge adds that edge to the price.">
                <select
                  value={settings.kelly_probability_source ?? "manual"}
                  onChange={(e) => handleChange("kelly_probability_source", e.target.value)}
                  className={`${inputClass} w-auto min-w-[12rem]`}
                >
                  <option value="manual">Manual probability</option>
                  <option value="market_plus_edge">His fill plus edge</option>
                </select>
              </Field>
              {(settings.kelly_probability_source ?? "manual") === "market_plus_edge" ? (
                <Field label="Edge over his fill" hint="Added to his fill to get p. 0.30 at a 40¢ fill is 70%.">
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    max="0.5"
                    value={settings.kelly_edge ?? 0.3}
                    onChange={(e) => handleChange("kelly_edge", parseFloat(e.target.value))}
                    className={inputClass}
                  />
                </Field>
              ) : null}
              <label className="flex items-start gap-3 py-3">
                <input
                  type="checkbox"
                  checked={settings.kelly_one_bet_per_game ?? true}
                  onChange={(e) => handleChange("kelly_one_bet_per_game", e.target.checked)}
                  className="mt-1"
                />
                <span>
                  <span className="block text-sm font-medium text-gray-900">One Kelly bet per game</span>
                  <span className="text-sm text-gray-500">
                    Moneyline and spreads on the same NBA or NFL game share one stake. Extra fills are skipped.
                  </span>
                </span>
              </label>
            </div>
          </Card>

          <Card title="When to copy">
            <div className="space-y-4">
              <label className="flex items-start gap-3">
                <input
                  type="checkbox"
                  checked={settings.copy_source_exits}
                  onChange={(e) => handleChange("copy_source_exits", e.target.checked)}
                  className="mt-1"
                />
                <span>
                  <span className="block text-sm font-medium text-gray-900">Copy source exits</span>
                  <span className="text-sm text-gray-500">
                    Close a copied position when that wallet sells it. Master switch: each live wallet above also has its own
                    &ldquo;Copy his sells&rdquo; setting, and both must be on for his sells to be copied.
                  </span>
                </span>
              </label>
              <label className="flex items-start gap-3">
                <input
                  type="checkbox"
                  checked={settings.price_recovery_monitoring_enabled}
                  onChange={(e) => handleChange("price_recovery_monitoring_enabled", e.target.checked)}
                  className="mt-1"
                />
                <span>
                  <span className="block text-sm font-medium text-gray-900">Keep watching price</span>
                  <span className="text-sm text-gray-500">
                    If the first US quote is more than the price difference above his fill, keep checking until max signal age. Copy when it comes back; skip if it never does.
                  </span>
                </span>
              </label>
            </div>
            <div className="mt-6">
              <Button onClick={handleSaveLive} disabled={saving}>
                {saving ? "Saving…" : "Save live settings"}
              </Button>
            </div>
          </Card>
        </>
      )}

      {activeTab === "paper" && (
        <>
          <Card
            title="Tracked wallets"
            description="Paper monitoring follows this public address. Leave the wallet blank to use Break the Bank. NBA and NFL percentages save on the server and seed that wallet's adaptive rates; Break the Bank keeps 42.1 / 53.4. Any other wallet still needs both rates."
          >
            <div className="flex flex-col gap-3">
              <input
                type="text"
                value={paperWallet}
                onChange={(e) => setPaperWallet(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    void handleSetPaperWallet();
                  }
                }}
                placeholder="Leave blank for Break the Bank"
                className={walletInputClass}
              />
              <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
                <label className="flex flex-col gap-1">
                  <span className="text-xs font-medium text-gray-600">NBA win rate %</span>
                  <input
                    type="number"
                    min="0"
                    max="100"
                    step="0.1"
                    value={paperNbaWinRate}
                    onChange={(e) => setPaperNbaWinRate(e.target.value)}
                    placeholder="42.1"
                    aria-label="Paper NBA sports win rate percent"
                    className={inputClass}
                  />
                </label>
                <label className="flex flex-col gap-1">
                  <span className="text-xs font-medium text-gray-600">NFL win rate %</span>
                  <input
                    type="number"
                    min="0"
                    max="100"
                    step="0.1"
                    value={paperNflWinRate}
                    onChange={(e) => setPaperNflWinRate(e.target.value)}
                    placeholder="53.4"
                    aria-label="Paper NFL sports win rate percent"
                    className={inputClass}
                  />
                </label>
                <Button onClick={handleSetPaperWallet} disabled={savingPaperWallet} className="sm:w-auto">
                  {savingPaperWallet ? "Adding…" : "Add paper wallet"}
                </Button>
              </div>
            </div>
            <div className="mt-5 border-t border-gray-100 pt-4">
              {!paperSource ? (
                <Empty>No paper wallets yet.</Empty>
              ) : (
                <ul className="space-y-2">
                  <li className="flex items-center justify-between gap-3 rounded-lg bg-gray-50 px-3 py-2">
                    <div className="min-w-0">
                      <p className="truncate font-mono text-sm text-gray-800" title={paperSource}>
                        {shortWallet(paperSource)}
                      </p>
                      <p className="text-xs text-gray-500">
                        {traderWinRates[paperSource.toLowerCase()]
                          ? `NBA ${traderWinRates[paperSource.toLowerCase()].nba}% · NFL ${traderWinRates[paperSource.toLowerCase()].nfl}%`
                          : "NBA and NFL win rates not seeded yet"}
                      </p>
                      {settings && (
                        <label className="mt-1.5 flex items-center gap-2 text-xs text-gray-700">
                          <input
                            type="checkbox"
                            checked={settings.paper_copy_source_exits !== false}
                            disabled={savingSells === "paper"}
                            onChange={(e) => void handlePaperCopySells(e.target.checked)}
                          />
                          <span>
                            Copy his sells
                            <span className="text-gray-500">
                              {settings.paper_copy_source_exits !== false
                                ? " · sells when he sells"
                                : " · off: holds every copy to the end of the game"}
                            </span>
                          </span>
                        </label>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleRemovePaperWallet()}
                      disabled={removingPaperWallet}
                      aria-label={`Remove ${paperSource}`}
                      className="rounded-md px-2 py-1 text-sm text-gray-500 hover:bg-white hover:text-red-600 disabled:opacity-50"
                    >
                      {removingPaperWallet ? "…" : "Remove"}
                    </button>
                  </li>
                </ul>
              )}
            </div>
          </Card>

          <Card
            title="Paper copy size"
            description="Simulated copies. Does not spend real money. The flat stake is used only when paper Kelly is off."
          >
            <div className="divide-y divide-gray-100">
              <Field label="Stake per trade" hint="Simulated dollars on each paper copy when Kelly is off">
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  max="100000"
                  value={settings.paper_fixed_stake_usd ?? 5}
                  onChange={(e) => handleChange("paper_fixed_stake_usd", parseFloat(e.target.value))}
                  className={inputClass}
                />
              </Field>
              <Field label="Max open exposure" hint="Cap across open paper copies. Separate from the paper Kelly bankroll.">
                <input
                  type="number"
                  step="1"
                  min="1"
                  max="100000"
                  value={settings.paper_max_open_exposure_usd ?? 50}
                  onChange={(e) => handleChange("paper_max_open_exposure_usd", parseFloat(e.target.value))}
                  className={inputClass}
                />
              </Field>
              <Field label="Max price difference" hint="US ask can be this many cents above his fill. If it is worse, keep watching until max signal age.">
                <input
                  type="number"
                  step="0.1"
                  min="0"
                  max="10"
                  value={settings.paper_max_price_difference_cents ?? 5}
                  onChange={(e) => handleChange("paper_max_price_difference_cents", parseFloat(e.target.value))}
                  className={inputClass}
                />
              </Field>
              <Field label="Skip bets under (¢)" hint="Don't copy his buys priced below this. 0 = off. His longshots under 30¢ lost money in the backtest.">
                <input
                  type="number"
                  step="1"
                  min="0"
                  max="95"
                  value={settings.paper_min_entry_price_cents ?? 0}
                  onChange={(e) => handleChange("paper_min_entry_price_cents", parseFloat(e.target.value) || 0)}
                  className={inputClass}
                />
              </Field>
              <Field label="Max signal age" hint="Seconds from his buy for the US price to come back within the difference. Then skip.">
                <input
                  type="number"
                  step="1"
                  min="15"
                  max="600"
                  value={settings.paper_max_signal_age_seconds ?? 180}
                  onChange={(e) => handleChange("paper_max_signal_age_seconds", parseInt(e.target.value, 10))}
                  className={inputClass}
                />
              </Field>
            </div>
          </Card>

          <Card
            title="Paper Kelly size"
            description="On by default, same formula as live. Each paper copy spends a fraction of the paper bankroll at the US ask, using that wallet's adaptive NBA/NFL rate. Bankroll and max open exposure stay separate, so you can test a larger book than live. A paper stake under a dollar still opens; nothing is bumped up to the flat stake."
          >
            <div className="divide-y divide-gray-100">
              <label className="flex items-start gap-3 py-3">
                <input
                  type="checkbox"
                  checked={(settings.paper_sizing_mode ?? "kelly") === "kelly"}
                  onChange={(e) => handleChange("paper_sizing_mode", e.target.checked ? "kelly" : "fixed")}
                  className="mt-1"
                />
                <span>
                  <span className="block text-sm font-medium text-gray-900">Use fractional Kelly</span>
                  <span className="text-sm text-gray-500">
                    On by default. Off uses the flat paper stake.
                  </span>
                </span>
              </label>
              <Field label="Kelly bankroll" hint="Dollars paper Kelly sizes against. Independent of live, and independent of max open exposure.">
                <input
                  type="number"
                  step="1"
                  min="1"
                  max="100000"
                  value={settings.paper_kelly_bankroll_usd ?? 50}
                  onChange={(e) => handleChange("paper_kelly_bankroll_usd", parseFloat(e.target.value))}
                  className={inputClass}
                />
              </Field>
              <Field label="Kelly fraction" hint="1 is full Kelly. 0.25 is quarter Kelly.">
                <input
                  type="number"
                  step="0.05"
                  min="0.05"
                  max="1"
                  value={settings.paper_kelly_fraction ?? 0.25}
                  onChange={(e) => handleChange("paper_kelly_fraction", parseFloat(e.target.value))}
                  className={inputClass}
                />
              </Field>
              <Field label="Probability source" hint="Manual uses that wallet's seeded NBA or NFL rate. His fill plus edge adds that edge to the price.">
                <select
                  value={settings.paper_kelly_probability_source ?? "manual"}
                  onChange={(e) => handleChange("paper_kelly_probability_source", e.target.value)}
                  className={`${inputClass} w-auto min-w-[12rem]`}
                >
                  <option value="manual">Manual probability</option>
                  <option value="market_plus_edge">His fill plus edge</option>
                </select>
              </Field>
              {(settings.paper_kelly_probability_source ?? "manual") === "market_plus_edge" ? (
                <Field label="Edge over his fill" hint="Added to his fill to get p. 0.30 at a 40¢ fill is 70%.">
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    max="0.5"
                    value={settings.paper_kelly_edge ?? 0.3}
                    onChange={(e) => handleChange("paper_kelly_edge", parseFloat(e.target.value))}
                    className={inputClass}
                  />
                </Field>
              ) : null}
              <label className="flex items-start gap-3 py-3">
                <input
                  type="checkbox"
                  checked={settings.paper_kelly_one_bet_per_game ?? true}
                  onChange={(e) => handleChange("paper_kelly_one_bet_per_game", e.target.checked)}
                  className="mt-1"
                />
                <span>
                  <span className="block text-sm font-medium text-gray-900">One Kelly bet per game</span>
                  <span className="text-sm text-gray-500">
                    Moneyline and spreads on the same NBA or NFL game share one paper stake. Extra fills are skipped.
                  </span>
                </span>
              </label>
            </div>
            <div className="mt-6">
              <Button onClick={handleSavePaper} disabled={saving}>
                {saving ? "Saving…" : "Save paper settings"}
              </Button>
            </div>
          </Card>
        </>
      )}

      {activeTab === "backtest" && (
        <>
          <Card
            title="Backtest copy size"
            description="Only the Paper page replay uses these knobs. Saving them does not change live or paper copies that are running."
          >
            <div className="divide-y divide-gray-100">
              <Field label="Stake per trade" hint="Simulated dollars on each replayed copy when backtest Kelly is off">
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  max="100000"
                  value={settings.backtest_fixed_stake_usd ?? 5}
                  onChange={(e) => handleChange("backtest_fixed_stake_usd", parseFloat(e.target.value))}
                  className={inputClass}
                />
              </Field>
              <Field label="Max open exposure" hint="Cap across overlapping replayed copies. Separate from live and paper.">
                <input
                  type="number"
                  step="1"
                  min="1"
                  max="100000"
                  value={settings.backtest_max_open_exposure_usd ?? 50}
                  onChange={(e) => handleChange("backtest_max_open_exposure_usd", parseFloat(e.target.value))}
                  className={inputClass}
                />
              </Field>
              <Field label="Max price difference" hint="US ask can be this many cents above his fill. If it is worse, wait until max signal age.">
                <input
                  type="number"
                  step="0.1"
                  min="0"
                  max="10"
                  value={settings.backtest_max_price_difference_cents ?? 5}
                  onChange={(e) => handleChange("backtest_max_price_difference_cents", parseFloat(e.target.value))}
                  className={inputClass}
                />
              </Field>
              <Field label="Skip bets under (¢)" hint="Don't copy his buys priced below this. 0 = off. His longshots under 30¢ lost money in the backtest.">
                <input
                  type="number"
                  step="1"
                  min="0"
                  max="95"
                  value={settings.backtest_min_entry_price_cents ?? 0}
                  onChange={(e) => handleChange("backtest_min_entry_price_cents", parseFloat(e.target.value) || 0)}
                  className={inputClass}
                />
              </Field>
              <Field label="Max signal age" hint="Seconds from his buy for the US price to come back within the difference. Then skip.">
                <input
                  type="number"
                  step="1"
                  min="15"
                  max="600"
                  value={settings.backtest_max_signal_age_seconds ?? 180}
                  onChange={(e) => handleChange("backtest_max_signal_age_seconds", parseInt(e.target.value, 10))}
                  className={inputClass}
                />
              </Field>
            </div>
          </Card>

          <Card
            title="Backtest Kelly size"
            description="On by default. Each replayed copy spends a fraction of the backtest bankroll at the US ask in the window, using that wallet's adaptive NBA/NFL rate. Independent of live $70 and of paper."
          >
            <div className="divide-y divide-gray-100">
              <label className="flex items-start gap-3 py-3">
                <input
                  type="checkbox"
                  checked={(settings.backtest_sizing_mode ?? "kelly") === "kelly"}
                  onChange={(e) => handleChange("backtest_sizing_mode", e.target.checked ? "kelly" : "fixed")}
                  className="mt-1"
                />
                <span>
                  <span className="block text-sm font-medium text-gray-900">Use fractional Kelly</span>
                  <span className="text-sm text-gray-500">
                    On by default. Off uses the flat backtest stake.
                  </span>
                </span>
              </label>
              <Field label="Kelly bankroll" hint="Dollars backtest Kelly sizes against. Independent of live and paper, and of max open exposure.">
                <input
                  type="number"
                  step="1"
                  min="1"
                  max="100000"
                  value={settings.backtest_kelly_bankroll_usd ?? 50}
                  onChange={(e) => handleChange("backtest_kelly_bankroll_usd", parseFloat(e.target.value))}
                  className={inputClass}
                />
              </Field>
              <Field label="Kelly fraction" hint="1 is full Kelly. 0.25 is quarter Kelly.">
                <input
                  type="number"
                  step="0.05"
                  min="0.05"
                  max="1"
                  value={settings.backtest_kelly_fraction ?? 0.25}
                  onChange={(e) => handleChange("backtest_kelly_fraction", parseFloat(e.target.value))}
                  className={inputClass}
                />
              </Field>
              <Field label="Probability source" hint="Manual uses that wallet's seeded NBA or NFL rate. His fill plus edge adds that edge to the price.">
                <select
                  value={settings.backtest_kelly_probability_source ?? "manual"}
                  onChange={(e) => handleChange("backtest_kelly_probability_source", e.target.value)}
                  className={`${inputClass} w-auto min-w-[12rem]`}
                >
                  <option value="manual">Manual probability</option>
                  <option value="market_plus_edge">His fill plus edge</option>
                </select>
              </Field>
              {(settings.backtest_kelly_probability_source ?? "manual") === "market_plus_edge" ? (
                <Field label="Edge over his fill" hint="Added to his fill to get p. 0.30 at a 40¢ fill is 70%.">
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    max="0.5"
                    value={settings.backtest_kelly_edge ?? 0.3}
                    onChange={(e) => handleChange("backtest_kelly_edge", parseFloat(e.target.value))}
                    className={inputClass}
                  />
                </Field>
              ) : null}
              <label className="flex items-start gap-3 py-3">
                <input
                  type="checkbox"
                  checked={settings.backtest_kelly_one_bet_per_game ?? true}
                  onChange={(e) => handleChange("backtest_kelly_one_bet_per_game", e.target.checked)}
                  className="mt-1"
                />
                <span>
                  <span className="block text-sm font-medium text-gray-900">One Kelly bet per game</span>
                  <span className="text-sm text-gray-500">
                    Moneyline and spreads on the same NBA or NFL game share one backtest stake. Extra fills are skipped.
                  </span>
                </span>
              </label>
            </div>
            <div className="mt-6">
              <Button onClick={handleSaveBacktest} disabled={saving}>
                {saving ? "Saving…" : "Save backtest settings"}
              </Button>
            </div>
          </Card>
        </>
      )}
    </Page>
  );
}
