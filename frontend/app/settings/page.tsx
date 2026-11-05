"use client";

import { useEffect, useState } from "react";
import {
  addTrackedTrader,
  removeTrackedTrader,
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
  const [paperWallet, setPaperWallet] = useState("");
  const [paperSource, setPaperSource] = useState<string | null>(null);
  const [addingTrader, setAddingTrader] = useState(false);
  const [savingPaperWallet, setSavingPaperWallet] = useState(false);
  const [removingPaperWallet, setRemovingPaperWallet] = useState(false);
  const [removingTrader, setRemovingTrader] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<"live" | "paper">("live");

  const switchTab = (tab: "live" | "paper") => {
    setActiveTab(tab);
    const url = new URL(window.location.href);
    url.searchParams.set("tab", tab);
    window.history.replaceState({}, "", url);
  };

  useEffect(() => {
    const tab = new URLSearchParams(window.location.search).get("tab");
    if (tab === "paper" || tab === "live") setActiveTab(tab);

    const load = async () => {
      try {
        const [data, tracked, paper] = await Promise.all([
          getStrategySettings().catch(() => null),
          getTrackedTraders().catch(() => []),
          getPaperBalance().catch(() => null),
        ]);
        if (data) setSettings(data);
        setTraders(tracked);
        const source = paper?.test_wallet && WALLET_RE.test(paper.test_wallet) ? paper.test_wallet : null;
        setPaperSource(source);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load settings");
      } finally {
        setLoading(false);
      }
    };

    void load();
  }, []);

  const handleAddLiveWallet = async () => {
    const wallet = liveWallet.trim();
    if (!WALLET_RE.test(wallet)) {
      setError("Enter a public wallet address that starts with 0x.");
      return;
    }
    setAddingTrader(true);
    setError(null);
    try {
      const message = await addTrackedTrader(wallet);
      setTraders(await getTrackedTraders());
      setLiveWallet("");
      setSuccess(message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add trader");
    } finally {
      setAddingTrader(false);
    }
  };

  const handleSetPaperWallet = async () => {
    const wallet = paperWallet.trim();
    if (!WALLET_RE.test(wallet)) {
      setError("Enter a public wallet address that starts with 0x.");
      return;
    }
    setSavingPaperWallet(true);
    setError(null);
    try {
      const saved = await setPaperCopyWallet(wallet);
      setPaperSource(saved);
      setPaperWallet("");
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

  const handleChange = (key: keyof StrategySettings, value: number | boolean) => {
    if (settings) setSettings({ ...settings, [key]: value });
  };

  const handleSaveLive = async () => {
    if (!settings) return;
    setSaving(true);
    setError(null);
    setSuccess(null);
    try {
      await updateStrategySettings({
        fixed_stake_usd: settings.fixed_stake_usd,
        max_open_exposure_usd: settings.max_open_exposure_usd,
        max_price_difference_cents: settings.max_price_difference_cents,
        max_signal_age_seconds: settings.max_signal_age_seconds,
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
      await updateStrategySettings({
        paper_fixed_stake_usd: settings.paper_fixed_stake_usd ?? 5,
        paper_max_open_exposure_usd: settings.paper_max_open_exposure_usd ?? 50,
        paper_max_price_difference_cents: settings.paper_max_price_difference_cents ?? 5,
        paper_max_signal_age_seconds: settings.paper_max_signal_age_seconds ?? 180,
      });
      setSuccess("Paper settings saved");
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
    <Page title="Settings" subtitle="Wallets to watch, plus separate live and paper limits">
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
      </div>

      {activeTab === "live" && (
        <>
          <Card
            title="Tracked wallets"
            description="Live copies follow these public addresses. Saving a wallet does not place an order."
          >
            <div className="flex flex-col gap-3 sm:flex-row">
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
                placeholder="0x…"
                className={walletInputClass}
              />
              <Button onClick={handleAddLiveWallet} disabled={addingTrader} className="sm:w-auto">
                {addingTrader ? "Adding…" : "Add live wallet"}
              </Button>
            </div>
            <div className="mt-5 border-t border-gray-100 pt-4">
              {traders.length === 0 ? (
                <Empty>No live wallets yet.</Empty>
              ) : (
                <ul className="space-y-2">
                  {traders.map((trader) => (
                    <li
                      key={trader.wallet}
                      className="flex items-center justify-between gap-3 rounded-lg bg-gray-50 px-3 py-2"
                    >
                      <p className="truncate font-mono text-sm text-gray-800" title={trader.wallet}>
                        {shortWallet(trader.wallet)}
                      </p>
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
                  ))}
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
              <Field label="Max open exposure" hint="Cap across all open live copies">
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
                  <span className="text-sm text-gray-500">Close a copied position when that wallet sells it.</span>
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
            description="Paper monitoring follows this public address. Saving a wallet does not place an order."
          >
            <div className="flex flex-col gap-3 sm:flex-row">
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
                placeholder="0x…"
                className={walletInputClass}
              />
              <Button onClick={handleSetPaperWallet} disabled={savingPaperWallet} className="sm:w-auto">
                {savingPaperWallet ? "Adding…" : "Add paper wallet"}
              </Button>
            </div>
            <div className="mt-5 border-t border-gray-100 pt-4">
              {!paperSource ? (
                <Empty>No paper wallets yet.</Empty>
              ) : (
                <ul className="space-y-2">
                  <li className="flex items-center justify-between gap-3 rounded-lg bg-gray-50 px-3 py-2">
                    <p className="truncate font-mono text-sm text-gray-800" title={paperSource}>
                      {shortWallet(paperSource)}
                    </p>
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
            description="Used only while live trading is off. Does not spend real money."
          >
            <div className="divide-y divide-gray-100">
              <Field label="Stake per trade" hint="Simulated dollars on each paper copy">
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  max="100"
                  value={settings.paper_fixed_stake_usd ?? 5}
                  onChange={(e) => handleChange("paper_fixed_stake_usd", parseFloat(e.target.value))}
                  className={inputClass}
                />
              </Field>
              <Field label="Max open exposure" hint="Cap across open paper copies">
                <input
                  type="number"
                  step="1"
                  min="1"
                  max="1000"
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
            <div className="mt-6">
              <Button onClick={handleSavePaper} disabled={saving}>
                {saving ? "Saving…" : "Save paper settings"}
              </Button>
            </div>
          </Card>
        </>
      )}
    </Page>
  );
}
