"use client";

export default function ModeBadge({ live = false }: { live?: boolean }) {
  return (
    <span
      className={`rounded-full px-2.5 py-1 text-xs font-medium ${
        live ? "bg-red-50 text-red-700" : "bg-gray-100 text-gray-600"
      }`}
    >
      {live ? "Live" : "Paper"}
    </span>
  );
}
