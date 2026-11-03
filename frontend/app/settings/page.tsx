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

export default function SettingsPage() {
  const [liveSettings, setLiveSettings] = useState<StrategySettings | null>(null);
  const [paperSettings, setPaperSettings] = useState({
    fixed_stake_usd: 5.0,
    max_open_exposure_usd: 50.0,
    max_price_difference_cents: 5.0,
    max_signal_age_seconds: 180,
  });

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [showFutureUpgrades, setShowFutureUpgrades] = useState(false);
  const [copySideState, setCopySideState] = useState("single");
  const [activeTab, setActiveTab] = useState<"live" | "paper">("live");
  const [traders, setTraders] = useState<TrackedTrader[]>([]);
  const [traderWallet, setTraderWallet] = useState("");
  const [addingTrader, setAddingTrader] = useState(false);
  const [removingTrader, setRemovingTrader] = useState<string | null>(null);

  useEffect(() => {
    const fetchSettings = async () => {
      try {
        const data = await getStrategySettings().catch(() => null);
        if (data) setLiveSettings(data);

        const saved = localStorage.getItem("paperSettings");
        if (saved) setPaperSettings(JSON.parse(saved));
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

  const handleLiveChange = (key: keyof StrategySettings, value: any) => {
    if (liveSettings) {
      setLiveSettings({ ...liveSettings, [key]: value });
    }
  };

  const handlePaperChange = (key: string, value: any) => {
    setPaperSettings({ ...paperSettings, [key]: value });
  };

  const handleSaveLive = async () => {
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
      setSuccess("Live trading settings saved");
      setTimeout(() => setSuccess(null), 3000);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save settings");
    } finally {
      setSaving(false);
    }
  };

  const handleSavePaper = async () => {
    setSaving(true);
    setError(null);
    setSuccess(null);

    try {
      localStorage.setItem("paperSettings", JSON.stringify(paperSettings));
      setSuccess("Paper trading settings saved");
      setTimeout(() => setSuccess(null), 3000);
    } catch (err) {
      setError("Failed to save settings");
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <p className="text-gray-500">Loading...</p>
      </div>
    );
  }

  if (!liveSettings) {
    return (
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <p className="text-gray-500">Failed to load settings</p>
      </div>
    );
  }

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      <h1 className="text-3xl font-bold text-gray-900 mb-8">Settings</h1>

      {error && (
        <div className="mb-6 bg-red-50 p-4 rounded-lg border border-red-200">
          <p className="text-red-800 font-medium">{error}</p>
        </div>
      )}

      {success && (
        <div className="mb-6 bg-green-50 p-4 rounded-lg border border-green-200">
          <p className="text-green-800 font-medium">{success}</p>
        </div>
      )}

      {/* Tabs */}
      <div className="mb-8 border-b border-gray-300">
        <div className="flex gap-8">
          <button
            onClick={() => setActiveTab("live")}
            className={`pb-3 px-1 font-bold text-lg border-b-3 transition-colors ${
              activeTab === "live"
                ? "border-blue-600 text-blue-600"
                : "border-transparent text-gray-600 hover:text-gray-900"
            }`}
          >
            💰 Live Trading
          </button>
          <button
            onClick={() => setActiveTab("paper")}
            className={`pb-3 px-1 font-bold text-lg border-b-3 transition-colors ${
              activeTab === "paper"
                ? "border-yellow-600 text-yellow-600"
                : "border-transparent text-gray-600 hover:text-gray-900"
            }`}
          >
            🎓 Paper Trading
          </button>
        </div>
      </div>

      {/* LIVE TRADING TAB */}
      {activeTab === "live" && (
        <>
          <div className="bg-white rounded-lg shadow p-6 mb-8">
            <h2 className="text-xl font-bold text-gray-900 mb-6">Trading Parameters</h2>
            <p className="text-sm text-gray-600 mb-6">
              These parameters control your live trading on Polymarket US when connected.
            </p>

            <div className="overflow-x-auto mb-6">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b-2 border-gray-300 bg-gray-50">
                    <th className="text-left py-3 px-4 font-bold text-gray-900">Configuration</th>
                    <th className="text-left py-3 px-4 font-bold text-gray-900">Value</th>
                    <th className="text-left py-3 px-4 font-bold text-gray-900">Default</th>
                  </tr>
                </thead>
                <tbody>
                  <tr className="border-b border-gray-100 hover:bg-blue-50">
                    <td className="py-3 px-4 font-medium text-gray-900">Fixed maximum stake per trade</td>
                    <td className="py-3 px-4">
                      <input
                        type="number"
                        step="0.01"
                        min="0.01"
                        max="100"
                        value={liveSettings.fixed_stake_usd}
                        onChange={(e) => handleLiveChange("fixed_stake_usd", parseFloat(e.target.value))}
                        className="w-24 px-2 py-1 border border-gray-300 rounded text-gray-900"
                      />
                    </td>
                    <td className="py-3 px-4 font-medium text-gray-900">$3</td>
                  </tr>
                  <tr className="border-b border-gray-100 hover:bg-blue-50">
                    <td className="py-3 px-4 font-medium text-gray-900">Max open exposure</td>
                    <td className="py-3 px-4">
                      <input
                        type="number"
                        step="1"
                        min="1"
                        max="1000"
                        value={liveSettings.max_open_exposure_usd}
                        onChange={(e) => handleLiveChange("max_open_exposure_usd", parseFloat(e.target.value))}
                        className="w-24 px-2 py-1 border border-gray-300 rounded text-gray-900"
                      />
                    </td>
                    <td className="py-3 px-4 font-medium text-gray-900">$15</td>
                  </tr>
                  <tr className="border-b border-gray-100 hover:bg-blue-50">
                    <td className="py-3 px-4 font-medium text-gray-900">Max price difference</td>
                    <td className="py-3 px-4">
                      <input
                        type="number"
                        step="0.1"
                        min="0"
                        max="10"
                        value={liveSettings.max_price_difference_cents}
                        onChange={(e) => handleLiveChange("max_price_difference_cents", parseFloat(e.target.value))}
                        className="w-24 px-2 py-1 border border-gray-300 rounded text-gray-900"
                      />
                    </td>
                    <td className="py-3 px-4 font-medium text-gray-900">2¢</td>
                  </tr>
                  <tr className="border-b border-gray-100 hover:bg-blue-50">
                    <td className="py-3 px-4 font-medium text-gray-900">Max signal age</td>
                    <td className="py-3 px-4">
                      <input
                        type="number"
                        step="1"
                        min="15"
                        max="600"
                        value={liveSettings.max_signal_age_seconds}
                        onChange={(e) => handleLiveChange("max_signal_age_seconds", parseInt(e.target.value))}
                        className="w-24 px-2 py-1 border border-gray-300 rounded text-gray-900"
                      />
                    </td>
                    <td className="py-3 px-4 font-medium text-gray-900">120s</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <button
              onClick={handleSaveLive}
              disabled={saving}
              className="px-6 py-2 bg-blue-600 text-white font-semibold rounded-md hover:bg-blue-700 disabled:bg-gray-400"
            >
              {saving ? "Saving..." : "Save Live Settings"}
            </button>
          </div>

          {/* Copy & Monitoring */}
          <div className="bg-white rounded-lg shadow p-6 mb-8">
            <h2 className="text-xl font-bold text-gray-900 mb-6">Copy & Monitoring</h2>

            <div className="space-y-6">
              <div className="p-4 bg-blue-50 rounded border border-blue-200">
                <label className="flex items-center">
                  <input
                    type="checkbox"
                    checked={liveSettings.price_recovery_monitoring_enabled}
                    onChange={(e) => handleLiveChange("price_recovery_monitoring_enabled", e.target.checked)}
                    className="rounded"
                  />
                  <span className="ml-3">
                    <p className="font-bold text-gray-900">Price Recovery Monitoring</p>
                    <p className="text-sm text-gray-700">Monitor for price improvements if initially too expensive</p>
                  </span>
                </label>
                <div className="mt-4 ml-7 p-3 bg-white rounded border border-blue-100">
                  <p className="text-xs font-bold text-gray-700 mb-2">Price Recovery Deadline</p>
                  <div className="flex items-center gap-3">
                    <input
                      type="range"
                      min="15"
                      max="600"
                      step="5"
                      value={liveSettings.max_signal_age_seconds}
                      onChange={(e) => handleLiveChange("max_signal_age_seconds", parseInt(e.target.value))}
                      className="flex-1"
                    />
                    <span className="text-sm font-bold text-gray-900 w-12">
                      {liveSettings.max_signal_age_seconds}s
                    </span>
                  </div>
                  <p className="text-xs text-gray-600 mt-2">Deadline from source trade timestamp (15–600 seconds)</p>
                </div>
              </div>

              <div className="p-4 bg-blue-50 rounded border border-blue-200">
                <label className="flex items-center">
                  <input
                    type="checkbox"
                    checked={liveSettings.copy_source_exits}
                    onChange={(e) => handleLiveChange("copy_source_exits", e.target.checked)}
                    className="rounded"
                  />
                  <span className="ml-3">
                    <p className="font-bold text-gray-900">Copy Source Exits</p>
                    <p className="text-sm text-gray-700">Close positions when source trader exits</p>
                  </span>
                </label>
              </div>

              <div className="p-4 bg-gray-50 rounded border border-gray-200">
                <p className="font-bold text-gray-900 mb-3">Copy Mode</p>
                <div className="space-y-2">
                  <label className="flex items-center">
                    <input
                      type="radio"
                      name="copyMode"
                      value="single"
                      checked={copySideState === "single"}
                      onChange={(e) => setCopySideState(e.target.value)}
                      className="rounded"
                    />
                    <span className="ml-2 text-sm text-gray-900 font-medium">Single Trader Mode (only one tracked trader generates signals)</span>
                  </label>
                  <label className="flex items-center">
                    <input
                      type="radio"
                      name="copyMode"
                      value="multiple"
                      checked={copySideState === "multiple"}
                      onChange={(e) => setCopySideState(e.target.value)}
                      className="rounded"
                    />
                    <span className="ml-2 text-sm text-gray-900 font-medium">Multiple Trader Mode (all tracked traders share exposure cap)</span>
                  </label>
                </div>
              </div>
            </div>
          </div>

          {/* Tracked Traders */}
          <div className="bg-white rounded-lg shadow p-6 mb-8 border border-gray-200">
            <h2 className="text-xl font-bold text-gray-900 mb-6">Tracked Traders</h2>
            <p className="text-sm text-gray-600 mb-6">
              Add Polymarket traders to copy their trades. Enter their wallet address or Polymarket profile URL.
            </p>
            <div className="mb-6">
              <label className="block text-sm font-bold text-gray-900 mb-2">
                Add Trader Wallet
              </label>
              <input
                type="text"
                value={traderWallet}
                onChange={(e) => setTraderWallet(e.target.value)}
                placeholder="0x..."
                className="w-full px-3 py-2 border border-gray-300 rounded-md text-gray-900 mb-3"
              />
              <button
                type="button"
                onClick={handleAddTrader}
                disabled={addingTrader}
                className="px-4 py-2 bg-blue-600 text-white font-semibold rounded-md hover:bg-blue-700 disabled:opacity-50"
              >
                {addingTrader ? "Adding..." : "+ Add Trader"}
              </button>
            </div>
            <div className="border-t border-gray-200 pt-4">
              {traders.length === 0 ? (
                <p className="text-gray-900 text-sm font-medium">No traders added yet.</p>
              ) : (
                <ul className="space-y-3">
                  {traders.map((trader) => (
                    <li key={trader.wallet} className="text-sm text-gray-900 flex items-center justify-between gap-3">
                      <p className="font-mono text-xs break-all">{trader.wallet}</p>
                      <button
                        type="button"
                        onClick={() => handleRemoveTrader(trader.wallet)}
                        disabled={removingTrader === trader.wallet}
                        aria-label={`Remove ${trader.wallet}`}
                        title="Remove wallet"
                        className="shrink-0 w-7 h-7 rounded-full text-gray-500 hover:bg-red-100 hover:text-red-700 disabled:opacity-50 font-bold"
                      >
                        {removingTrader === trader.wallet ? "…" : "✕"}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          {/* Connect Polymarket US */}
          <div className="bg-blue-50 rounded-lg shadow p-6 mb-8 border border-blue-200">
            <h2 className="text-xl font-bold text-blue-900 mb-4">💳 Connect Your Polymarket US Account</h2>
            <p className="text-blue-900 mb-4 font-medium">
              To start live trading with real money, connect your Polymarket US account and authorize this app.
            </p>
            <button className="px-6 py-2 bg-blue-600 text-white font-semibold rounded-md hover:bg-blue-700">
              Set Up Polymarket US Connection
            </button>
            <p className="text-xs text-blue-800 mt-3">
              This requires your Polymarket account and will ask for signing authorization. Your private keys stay secure.
            </p>
          </div>
        </>
      )}

      {/* PAPER TRADING TAB */}
      {activeTab === "paper" && (
        <>
          <div className="bg-white rounded-lg shadow p-6 mb-8">
            <h2 className="text-xl font-bold text-gray-900 mb-6">Testing Parameters</h2>
            <p className="text-sm text-gray-600 mb-6">
              These parameters control your paper trading sandbox. Use more aggressive settings to test your bot's behavior.
            </p>

            <div className="overflow-x-auto mb-6">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b-2 border-gray-300 bg-gray-50">
                    <th className="text-left py-3 px-4 font-bold text-gray-900">Configuration</th>
                    <th className="text-left py-3 px-4 font-bold text-gray-900">Value</th>
                    <th className="text-left py-3 px-4 font-bold text-gray-900">Suggested</th>
                  </tr>
                </thead>
                <tbody>
                  <tr className="border-b border-gray-100 hover:bg-yellow-50">
                    <td className="py-3 px-4 font-medium text-gray-900">Fixed maximum stake per trade</td>
                    <td className="py-3 px-4">
                      <input
                        type="number"
                        step="0.01"
                        min="0.01"
                        max="100"
                        value={paperSettings.fixed_stake_usd}
                        onChange={(e) => handlePaperChange("fixed_stake_usd", parseFloat(e.target.value))}
                        className="w-24 px-2 py-1 border border-gray-300 rounded text-gray-900"
                      />
                    </td>
                    <td className="py-3 px-4 font-medium text-gray-900">$5</td>
                  </tr>
                  <tr className="border-b border-gray-100 hover:bg-yellow-50">
                    <td className="py-3 px-4 font-medium text-gray-900">Max open exposure</td>
                    <td className="py-3 px-4">
                      <input
                        type="number"
                        step="1"
                        min="1"
                        max="1000"
                        value={paperSettings.max_open_exposure_usd}
                        onChange={(e) => handlePaperChange("max_open_exposure_usd", parseFloat(e.target.value))}
                        className="w-24 px-2 py-1 border border-gray-300 rounded text-gray-900"
                      />
                    </td>
                    <td className="py-3 px-4 font-medium text-gray-900">$50</td>
                  </tr>
                  <tr className="border-b border-gray-100 hover:bg-yellow-50">
                    <td className="py-3 px-4 font-medium text-gray-900">Max price difference</td>
                    <td className="py-3 px-4">
                      <input
                        type="number"
                        step="0.1"
                        min="0"
                        max="10"
                        value={paperSettings.max_price_difference_cents}
                        onChange={(e) => handlePaperChange("max_price_difference_cents", parseFloat(e.target.value))}
                        className="w-24 px-2 py-1 border border-gray-300 rounded text-gray-900"
                      />
                    </td>
                    <td className="py-3 px-4 font-medium text-gray-900">5¢</td>
                  </tr>
                  <tr className="border-b border-gray-100 hover:bg-yellow-50">
                    <td className="py-3 px-4 font-medium text-gray-900">Max signal age</td>
                    <td className="py-3 px-4">
                      <input
                        type="number"
                        step="1"
                        min="15"
                        max="600"
                        value={paperSettings.max_signal_age_seconds}
                        onChange={(e) => handlePaperChange("max_signal_age_seconds", parseInt(e.target.value))}
                        className="w-24 px-2 py-1 border border-gray-300 rounded text-gray-900"
                      />
                    </td>
                    <td className="py-3 px-4 font-medium text-gray-900">180s</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <button
              onClick={handleSavePaper}
              disabled={saving}
              className="px-6 py-2 bg-yellow-600 text-white font-semibold rounded-md hover:bg-yellow-700 disabled:bg-gray-400"
            >
              {saving ? "Saving..." : "Save Paper Settings"}
            </button>
          </div>

          {/* Tracked Traders for Paper Trading */}
          <div className="bg-white rounded-lg shadow p-6 mb-8 border border-gray-200">
            <h2 className="text-xl font-bold text-gray-900 mb-6">Test Traders (Paper Trading Only)</h2>
            <p className="text-sm text-gray-600 mb-6">
              Add different traders to copy in your paper trading sandbox. This is separate from your live traders.
            </p>
            <div className="mb-6">
              <label className="block text-sm font-bold text-gray-900 mb-2">
                Add Test Trader Wallet
              </label>
              <input
                type="text"
                placeholder="0x... or https://polymarket.com/user/..."
                className="w-full px-3 py-2 border border-gray-300 rounded-md text-gray-900 mb-3"
              />
              <button className="px-4 py-2 bg-yellow-600 text-white font-semibold rounded-md hover:bg-yellow-700">
                + Add Test Trader
              </button>
            </div>
            <div className="border-t border-gray-200 pt-4">
              <p className="text-gray-900 text-sm font-medium">No test traders added yet.</p>
            </div>
          </div>

          <div className="bg-yellow-50 rounded-lg shadow p-6 border border-yellow-200">
            <h2 className="text-lg font-bold text-yellow-900 mb-3">💡 Paper Trading Tips</h2>
            <ul className="text-sm text-yellow-800 space-y-2">
              <li>✓ Add <strong>different traders</strong> here to test copying new sources</li>
              <li>✓ Use <strong>higher stakes</strong> to test position sizing faster</li>
              <li>✓ Use <strong>higher price tolerance</strong> to catch more trades</li>
              <li>✓ Use <strong>longer signal age</strong> to be more permissive</li>
              <li>✓ Monitor the Paper Trading dashboard to see how your bot performs</li>
              <li>✓ Once confident, move traders to Live Trading settings</li>
            </ul>
          </div>
        </>
      )}

      {/* Future Upgrades (shared) */}
      <div className="bg-white rounded-lg shadow p-6 border border-gray-200 mt-8">
        <button
          onClick={() => setShowFutureUpgrades(!showFutureUpgrades)}
          className="w-full text-left flex items-center justify-between hover:bg-gray-50 p-2 -m-2 rounded"
        >
          <h2 className="text-xl font-bold text-gray-900">Future Upgrades</h2>
          <span className={`text-2xl text-gray-700 transition-transform ${showFutureUpgrades ? "rotate-180" : ""}`}>▼</span>
        </button>

        {showFutureUpgrades && (
          <div className="mt-4 border-t border-gray-200 pt-4">
            <ul className="space-y-2 text-sm text-gray-800">
              <li className="flex items-center gap-2"><span className="text-blue-600">✓</span> Redis in-memory event queuing & price caching</li>
              <li className="flex items-center gap-2"><span className="text-blue-600">✓</span> Faster streaming feeds (WebSocket support)</li>
              <li className="flex items-center gap-2"><span className="text-blue-600">✓</span> Per-trader performance analytics & ROI tracking</li>
              <li className="flex items-center gap-2"><span className="text-blue-600">✓</span> Better verified international/US market mapping</li>
              <li className="flex items-center gap-2"><span className="text-blue-600">✓</span> Multiple execution workers for higher throughput</li>
              <li className="flex items-center gap-2"><span className="text-blue-600">✓</span> Support for more markets & exchanges</li>
              <li className="flex items-center gap-2"><span className="text-blue-600">✓</span> Cloud deployment (Railway, AWS, GCP)</li>
              <li className="flex items-center gap-2"><span className="text-blue-600">✓</span> GitHub integration & CI/CD pipelines</li>
            </ul>
          </div>
        )}
      </div>
    </div>
  );
}
