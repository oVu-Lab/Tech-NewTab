export const pad = (n: number, w = 2) => String(Math.trunc(n)).padStart(w, "0");

/** "UTC+01:00" for the visitor's current offset */
export function offsetLabel(d: Date): string {
  const m = -d.getTimezoneOffset();
  const a = Math.abs(m);
  return `UTC${m < 0 ? "\u2212" : "+"}${pad(a / 60)}:${pad(a % 60)}`;
}

/** milliseconds -> HH:MM:SS (non-negative) */
export function hms(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${pad(s / 3600)}:${pad((s % 3600) / 60)}:${pad(s % 60)}`;
}

export const startOfDay = (d: Date, add = 0) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + add);

/** 0..1 through the visitor's local day (DST-safe: uses real midnight to midnight) */
export function dayFrac(d: Date): number {
  const s = startOfDay(d).getTime();
  const e = startOfDay(d, 1).getTime();
  return (d.getTime() - s) / (e - s);
}

export const isLeap = (y: number) => (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0;

export function dayOfYear(d: Date): number {
  return Math.round((Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) - Date.UTC(d.getFullYear(), 0, 1)) / 864e5) + 1;
}

/** ISO 8601 week-date parts (week starts Monday) */
export function isoWeek(d: Date): { year: number; week: number; weekday: number } {
  const t = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
  const dayNum = (t.getUTCDay() + 6) % 7; // Mon = 0
  t.setUTCDate(t.getUTCDate() - dayNum + 3); // Thursday of this ISO week
  const year = t.getUTCFullYear();
  const jan4 = new Date(Date.UTC(year, 0, 4));
  const week = 1 + Math.round(((t.getTime() - jan4.getTime()) / 864e5 - 3 + ((jan4.getUTCDay() + 6) % 7)) / 7);
  return { year, week, weekday: dayNum + 1 };
}

/** 0..1 through the ISO week (Monday 00:00 -> next Monday 00:00, local) */
export function weekFrac(d: Date): number {
  const dow = (d.getDay() + 6) % 7;
  const s = startOfDay(d, -dow).getTime();
  const e = startOfDay(d, -dow + 7).getTime();
  return (d.getTime() - s) / (e - s);
}

export function greeting(h: number): string {
  if (h >= 5 && h < 12) return "GOOD MORNING";
  if (h >= 12 && h < 17) return "GOOD AFTERNOON";
  if (h >= 17 && h < 22) return "GOOD EVENING";
  return "GOOD NIGHT";
}

export const dateKey = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

/* Moon phase (v17, selected-date readout): days since the known new moon
   2000-01-06 18:14 UTC, synodic month 29.530588853 days. The reference
   instant is the selected date at 12:00 UTC, so the phase is a property
   of the DATE and is identical in every timezone. Phase naming is
   accurate to ~±1 day (verified: 2000-01-06 -> New Moon 0%,
   2024-04-08 eclipse -> New Moon 0%, 2024-10-17 -> Full Moon 100%,
   Dec 2026 full moon Dec 23 19:28 CST -> Full Moon 99% at Dec 23 noon);
   illumination is the standard (1 - cos(2π·age/synodic)) / 2. */
const SYNODIC = 29.530588853;
const NEW_MOON_EPOCH = Date.UTC(2000, 0, 6, 18, 14, 0);
const PHASES: [number, string][] = [
  [1.84, "New Moon"],
  [5.53, "Waxing Crescent"],
  [9.22, "First Quarter"],
  [12.91, "Waxing Gibbous"],
  [16.61, "Full Moon"],
  [20.3, "Waning Gibbous"],
  [23.99, "Last Quarter"],
  [27.68, "Waning Crescent"],
  [29.54, "New Moon"],
];
export function moonPhase(d: Date): { name: string; illum: number; age: number } {
  const t = Date.UTC(d.getFullYear(), d.getMonth(), d.getDate(), 12, 0, 0);
  const age = ((((t - NEW_MOON_EPOCH) / 864e5) % SYNODIC) + SYNODIC) % SYNODIC;
  const name = PHASES.find(([b]) => age < b)![1];
  const illum = Math.round(((1 - Math.cos((2 * Math.PI * age) / SYNODIC)) / 2) * 100);
  return { name, illum, age };
}
