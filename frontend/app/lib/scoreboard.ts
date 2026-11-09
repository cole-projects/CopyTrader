/** First closed trade of the current strategy: Jets +9.5, Nov 8, 2026, 4:10 PM Eastern. */
const SCOREBOARD_START_MS = Date.parse("2026-11-08T21:10:00Z");

export function inScoreboard(iso: string | null | undefined) {
  if (!iso) return false;
  const trimmed = iso.trim();
  const normalized =
    /[zZ]$/.test(trimmed) || /[+-]\d{2}:\d{2}$/.test(trimmed) ? trimmed : `${trimmed}Z`;
  const time = new Date(normalized).getTime();
  return !Number.isNaN(time) && time >= SCOREBOARD_START_MS;
}
