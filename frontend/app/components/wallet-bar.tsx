"use client";

import { useState } from "react";
import { Button, Card } from "./ui";

const WALLET_RE = /^0x[a-fA-F0-9]{40}$/;

export function WalletBar({
  title,
  description,
  current,
  actionLabel,
  busyLabel,
  secondaryLabel,
  secondaryBusyLabel,
  resetLabel,
  onSubmit,
  onSecondary,
  onReset,
}: {
  title: string;
  description: string;
  current?: string | null;
  actionLabel?: string;
  busyLabel?: string;
  secondaryLabel?: string;
  secondaryBusyLabel?: string;
  resetLabel?: string;
  onSubmit?: (wallet: string) => Promise<void>;
  onSecondary?: (wallet: string) => Promise<void>;
  onReset?: () => Promise<void>;
}) {
  const [wallet, setWallet] = useState("");
  const [busy, setBusy] = useState<"set" | "secondary" | "reset" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const resolved = () => {
    const value = wallet.trim() || (current || "").trim();
    if (!WALLET_RE.test(value)) {
      setError("Enter a public wallet address that starts with 0x.");
      return null;
    }
    return value;
  };

  const run = async (kind: "set" | "secondary") => {
    const value = resolved();
    if (!value) return;
    setBusy(kind);
    setError(null);
    try {
      if (kind === "secondary" && onSecondary) await onSecondary(value);
      else if (onSubmit) await onSubmit(value);
      setWallet("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save wallet");
    } finally {
      setBusy(null);
    }
  };

  return (
    <Card title={title} description={description}>
      {onSubmit ? (
        current ? (
          <p className="mb-3 break-all font-mono text-sm text-gray-800">{current}</p>
        ) : (
          <p className="mb-3 text-sm text-gray-500">No wallet set.</p>
        )
      ) : current ? (
        <p className="mb-3 text-sm text-gray-500">
          Leave blank to use the monitored wallet{" "}
          <span className="break-all font-mono text-gray-800">{current}</span>
        </p>
      ) : (
        <p className="mb-3 text-sm text-gray-500">Enter a wallet to replay. Monitoring wallets are set in Settings.</p>
      )}
      <div className="flex flex-col gap-3 sm:flex-row">
        <input
          type="text"
          value={wallet}
          onChange={(event) => setWallet(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              event.preventDefault();
              void run(onSubmit ? "set" : "secondary");
            }
          }}
          placeholder="0x…"
          className="w-full rounded-lg border border-gray-300 px-3 py-2 font-mono text-sm text-gray-900 outline-none focus:border-gray-900"
        />
        {onSubmit && (
          <Button onClick={() => void run("set")} disabled={busy !== null} className="sm:w-auto">
            {busy === "set" ? busyLabel : actionLabel}
          </Button>
        )}
        {onSecondary && secondaryLabel && (
          <Button
            variant={onSubmit ? "secondary" : "primary"}
            onClick={() => void run("secondary")}
            disabled={busy !== null}
            className="sm:w-auto"
          >
            {busy === "secondary" ? secondaryBusyLabel || "Working…" : secondaryLabel}
          </Button>
        )}
        {onReset && resetLabel && (
          <Button
            variant="ghost"
            onClick={async () => {
              setBusy("reset");
              setError(null);
              try {
                await onReset();
              } catch (err) {
                setError(err instanceof Error ? err.message : "Could not reset backtest");
              } finally {
                setBusy(null);
              }
            }}
            disabled={busy !== null}
            className="sm:w-auto"
          >
            {busy === "reset" ? "Clearing…" : resetLabel}
          </Button>
        )}
      </div>
      {error && <p className="mt-2 text-sm text-red-600">{error}</p>}
    </Card>
  );
}
