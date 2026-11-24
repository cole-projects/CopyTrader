"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { getBalance } from "@/lib/api";

const links = [
  { href: "/account", label: "Account" },
  { href: "/live", label: "Live" },
  { href: "/performance", label: "Performance" },
  { href: "/sports", label: "NBA vs NFL" },
  { href: "/traders", label: "Traders" },
  { href: "/paper-account", label: "Paper" },
  { href: "/settings", label: "Settings" },
  { href: "/latency", label: "Latency Lab" },
];

export default function Nav() {
  const pathname = usePathname();
  const [live, setLive] = useState<boolean | null>(null);

  useEffect(() => {
    getBalance()
      .then((data) => setLive(Boolean(data.live_trading)))
      .catch(() => setLive(null));
  }, []);

  return (
    <nav className="border-b border-gray-200 bg-white">
      <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
        <div className="flex flex-wrap items-center gap-6">
          <Link href="/account" className="text-sm font-semibold tracking-tight text-gray-900">
            CopyTrader
          </Link>
          <div className="flex flex-wrap gap-1">
            {links.map((link) => {
              const active = pathname === link.href || pathname.startsWith(`${link.href}/`);
              return (
                <Link
                  key={link.href}
                  href={link.href}
                  className={`rounded-lg px-2.5 py-1.5 text-sm ${
                    active ? "bg-gray-900 text-white" : "text-gray-600 hover:bg-gray-100 hover:text-gray-900"
                  }`}
                >
                  {link.label}
                </Link>
              );
            })}
          </div>
        </div>
        {live != null && (
          <span
            className={`rounded-full px-2.5 py-1 text-xs font-medium ${
              live ? "bg-red-50 text-red-700" : "bg-gray-100 text-gray-600"
            }`}
          >
            {live ? "Live" : "Paper"}
          </span>
        )}
      </div>
    </nav>
  );
}
