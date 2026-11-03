"use client";

import { useEffect, useState } from "react";
import {
  addTrackedTrader,
  removeTrackedTrader,
  getStrategySettings,
  getTrackedTraders,
  updateStrategySettings,
  StrategySettings,
  TrackedTrader,
} from "@/lib/api";
import { Banner, Button, Card, Empty, Field, Page } from "../components/ui";

function shortWallet(wallet: string) {
  return wallet.length > 14 ? `${wallet.slice(0, 6)}…${wallet.slice(-4)}` : wallet;
}

const inputClass =
  "w-28 rounded-lg border border-gray-300 px-3 py-1.5 text-sm text-gray-900 outline-none focus:border-gray-900";

export default function SettingsPage() {
  const [liveSettings, setLiveSettings] = useState<StrategySettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [traders, setTraders] = useState<TrackedTrader[]>([]);
  const [traderWallet, setTraderWallet] = useState("");
  const [addingTrader, setAddingTrader] = useState(false);
  const [removingTrader, setRemovingTrader] = useState<string | null>(null);

  useEffect(() => {
    const fetchSettings = async () => {
      try {
        const data = await getStrategySettings().catch(() => null);
        if (data) setLiveSettings(data);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load settings");
      } finally {
        setLoading(false);
      }
    };

    fetchSettings();
    getTrackedTraders()
      .then(setTraders)
      .catch(() => setTraders([]));
  }, []);

  const handleAddTrader = async () => {
    const wallet = traderWallet.trim();
    if (!/^0x[a-fA-F0-9]{40}$/.test(wallet)) {
      setError("Enter a public wallet address that starts with 0x.");
      return;
    }
    setAddingTrader(true);
    setError(null);
    try {
      const message = await addTrackedTrader(wallet);
      setTraders(await getTrackedTraders());
      setTraderWallet("");
      setSuccess(message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add trader");
    } finally {
      setAddingTrader(false);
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
    if (liveSettings) setLiveSettings({ ...liveSettings, [key]: value });
  };

  const handleSave = async () => {
    if (!liveSettings) return;
    setSaving(true);
    setError(null);
    setSuccess(null);
    try {
      await updateStrategySettings({
        fixed_stake_usd: liveSettings.fixed_stake_usd,
        max_open_exposure_usd: liveSettings.max_open_exposure_usd,
        max_price_difference_cents: liveSettings.max_price_difference_cents,
        max_signal_age_seconds: liveSettings.max_signal_age_seconds,
        price_recovery_monitoring_enabled: liveSettings.price_recovery_monitoring_enabled,
        copy_source_exits: liveSettings.copy_source_exits,
      });
      setSuccess("Settings saved");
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

  if (!liveSettings) {
    return (
      <Page title="Settings">
        <Banner tone="bad">Could not load settings.</Banner>
      </Page>
    );
  }

  return (
    <Page title="Settings" subtitle="Wallets to watch and how much to copy">
      {error && <Banner tone="bad">{error}</Banner>}
      {success && <Banner tone="ok">{success}</Banner>}

      <Card title="Tracked wallets" description="The worker copies new NBA and NFL trades from these addresses.">
        <div className="flex flex-col gap-3 sm:flex-row">
          <input
            type="text"
            value={traderWallet}
            onChange={(e) => setTraderWallet(e.target.value)}
            placeholder="0x…"
            className="w-full rounded-lg border border-gray-300 px-3 py-2 font-mono text-sm text-gray-900 outline-none focus:border-gray-900"
          />
          <Button onClick={handleAddTrader} disabled={addingTrader} className="sm:w-auto">
            {addingTrader ? "Adding…" : "Add wallet"}
          </Button>
        </div>
        <div className="mt-5 border-t border-gray-100 pt-4">
          {traders.length === 0 ? (
            <Empty>No wallets yet.</Empty>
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

      <Card title="Copy size" description="These limits apply to every copy, paper or live.">
        <div className="divide-y divide-gray-100">
          <Field label="Stake per trade" hint="Dollars spent on each copy">
            <input
              type="number"
              step="0.01"
              min="0.01"
              max="100"
              value={liveSettings.fixed_stake_usd}
              onChange={(e) => handleChange("fixed_stake_usd", parseFloat(e.target.value))}
              className={inputClass}
            />
          </Field>
          <Field label="Max open exposure" hint="Cap across all open copies">
            <input
              type="number"
              step="1"
              min="1"
              max="1000"
              value={liveSettings.max_open_exposure_usd}
              onChange={(e) => handleChange("max_open_exposure_usd", parseFloat(e.target.value))}
              className={inputClass}
            />
          </Field>
          <Field label="Max price difference" hint="Skip if the US price has moved more than this, in cents">
            <input
              type="number"
              step="0.1"
              min="0"
              max="10"
              value={liveSettings.max_price_difference_cents}
              onChange={(e) => handleChange("max_price_difference_cents", parseFloat(e.target.value))}
              className={inputClass}
            />
          </Field>
          <Field label="Max signal age" hint="Ignore a source trade older than this, in seconds">
            <input
              type="number"
              step="1"
              min="15"
              max="600"
              value={liveSettings.max_signal_age_seconds}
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
              checked={liveSettings.copy_source_exits}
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
              checked={liveSettings.price_recovery_monitoring_enabled}
              onChange={(e) => handleChange("price_recovery_monitoring_enabled", e.target.checked)}
              className="mt-1"
            />
            <span>
              <span className="block text-sm font-medium text-gray-900">Keep watching price</span>
              <span className="text-sm text-gray-500">
                If the first quote is too far away, keep checking until the signal expires.
              </span>
            </span>
          </label>
        </div>
        <div className="mt-6">
          <Button onClick={handleSave} disabled={saving}>
            {saving ? "Saving…" : "Save settings"}
          </Button>
        </div>
      </Card>
    </Page>
  );
}
