"use client";

export default function ModeBadge() {
  return (
    <div className="flex items-center gap-2">
      <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full text-sm font-semibold bg-yellow-100 text-yellow-900">
        <span className="w-2 h-2 bg-yellow-500 rounded-full"></span>
        PAPER MODE
      </span>
    </div>
  );
}
