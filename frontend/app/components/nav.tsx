"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

export default function Nav() {
  const pathname = usePathname();

  const isActive = (path: string) =>
    pathname === path || pathname.startsWith(path + "/");

  return (
    <nav className="bg-white shadow-sm border-b border-gray-200">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex justify-between items-center h-16">
          <div className="flex items-center gap-8">
            <h1 className="text-2xl font-bold text-gray-900">CopyTrader</h1>
            <div className="hidden sm:flex gap-4">
              <Link
                href="/account"
                className={`px-3 py-2 rounded-md text-sm font-medium ${
                  isActive("/account")
                    ? "bg-blue-100 text-blue-900"
                    : "text-gray-600 hover:text-gray-900 hover:bg-gray-100"
                }`}
              >
                Account
              </Link>
              <Link
                href="/paper-account"
                className={`px-3 py-2 rounded-md text-sm font-medium ${
                  isActive("/paper-account")
                    ? "bg-blue-100 text-blue-900"
                    : "text-gray-600 hover:text-gray-900 hover:bg-gray-100"
                }`}
              >
                Paper Account
              </Link>
              <Link
                href="/settings"
                className={`px-3 py-2 rounded-md text-sm font-medium ${
                  isActive("/settings")
                    ? "bg-blue-100 text-blue-900"
                    : "text-gray-600 hover:text-gray-900 hover:bg-gray-100"
                }`}
              >
                Settings
              </Link>
              <Link
                href="/latency"
                className={`px-3 py-2 rounded-md text-sm font-medium ${
                  isActive("/latency")
                    ? "bg-blue-100 text-blue-900"
                    : "text-gray-600 hover:text-gray-900 hover:bg-gray-100"
                }`}
              >
                Latency Lab
              </Link>
            </div>
          </div>
        </div>
      </div>
    </nav>
  );
}
