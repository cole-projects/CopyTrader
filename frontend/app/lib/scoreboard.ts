/**
 * Start of the current strategy: ropetard went live Dec 4, 2026, 5:38 PM Eastern.
 * Same as SCOREBOARD_START in backend/app/services/clear_history.py. BreakTheBank's live results
 * (Nov 8 – Dec 4) are kept under "Previous traders" on Account.
 */
const SCOREBOARD_START_MS = Date.parse("2026-12-04T22:38:00Z");

export function inScoreboard(iso: string | null | undefined) {
  if (!iso) return false;
  const trimmed = iso.trim();
  const normalized =
    /[zZ]$/.test(trimmed) || /[+-]\d{2}:\d{2}$/.test(trimmed) ? trimmed : `${trimmed}Z`;
  const time = new Date(normalized).getTime();
  return !Number.isNaN(time) && time >= SCOREBOARD_START_MS;
}
