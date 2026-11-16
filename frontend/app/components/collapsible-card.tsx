"use client";

import { useId, useState, type ReactNode } from "react";

/**
 * Card with a clickable header that collapses / expands its body.
 * Same look as `Card` in ./ui.
 */
export function CollapsibleCard({
  title,
  description,
  count,
  defaultOpen = true,
  children,
}: {
  title: string;
  description?: string;
  count?: number;
  defaultOpen?: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const bodyId = useId();

  const toggle = () => setOpen((prev) => !prev);

  return (
    <section className="mb-6 rounded-xl border border-gray-200 bg-white p-5 sm:p-6">
      <button
        type="button"
        onClick={toggle}
        aria-expanded={open}
        aria-controls={bodyId}
        className="-m-2 flex w-[calc(100%+1rem)] cursor-pointer items-start justify-between gap-3 rounded-lg p-2 text-left hover:bg-gray-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-gray-400"
      >
        <div>
          <h2 className="flex items-center gap-2 text-base font-semibold text-gray-900">
            {title}
            {count != null && (
              <span className="rounded-full bg-gray-100 px-2 py-0.5 text-xs font-medium tabular-nums text-gray-600">
                {count}
              </span>
            )}
          </h2>
          {description && open && <p className="mt-1 text-sm text-gray-500">{description}</p>}
        </div>
        <svg
          aria-hidden="true"
          viewBox="0 0 20 20"
          fill="currentColor"
          className={`mt-0.5 h-5 w-5 shrink-0 text-gray-400 transition-transform duration-200 ${open ? "rotate-180" : ""}`}
        >
          <path
            fillRule="evenodd"
            d="M5.23 7.21a.75.75 0 0 1 1.06.02L10 11.06l3.71-3.83a.75.75 0 1 1 1.08 1.04l-4.25 4.39a.75.75 0 0 1-1.08 0L5.21 8.27a.75.75 0 0 1 .02-1.06Z"
            clipRule="evenodd"
          />
        </svg>
      </button>
      <div id={bodyId} hidden={!open} className="mt-5">
        {children}
      </div>
    </section>
  );
}
